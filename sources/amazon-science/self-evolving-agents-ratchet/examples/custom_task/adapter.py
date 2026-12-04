# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SuiteAdapter for the CSV/JSON billing-zip extraction example.

Plugs into Ratchet via skillevo.adapters.register, so once this module
is loaded the training loop can target it with --suite csv_extract.

The adapter does three things the loop needs:
  1. load tasks from tasks.json into train + eval splits;
  2. drive Engine.run on each task, run the LLM-generated extractor
     against the expected value, and write Capsule rows so the
     Critic / Synthesizer have evidence to learn from;
  3. declare its own CLI surface via pack_cli_kwargs (here empty —
     keeping the example minimal).

For brevity, grading exec()s untrusted code in-process. Don't ship
this pattern to production: use a subprocess + timeout, Docker, or a
language-level sandbox. See evaluator/datasets/mbpp.py::evaluate_code
for the production pattern.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from skillevo.adapters import BenchResult, register
from skillevo.capsule.store import CapsuleStore
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.engine.engine import Engine, TaskResult

# Reuse the MBPP+ helpers — extracting Python from a fenced reply is
# task-shape-agnostic, and a customer building their own adapter would
# inline equivalents of these (or import them as we do).
from skillevo.evaluator.datasets.mbpp import _extract_code, _selection_metadata


TASKS_PATH = Path(__file__).resolve().parent / "tasks.json"
SUITE_NAME = "csv_extract"


# --------------------------------------------------------------------- task

def _load_tasks_json() -> list[dict]:
    raw = json.loads(TASKS_PATH.read_text())
    if not isinstance(raw, list):
        raise ValueError(f"{TASKS_PATH}: expected a JSON list")
    return raw


def _to_engine_task(task: dict) -> dict:
    """Convert one entry in tasks.json into the dict Engine.run expects.

    The fields are:
      id           — unique within the run (used as the capsule key)
      description  — natural-language prompt the Solver renders
      tags         — free-form labels; the Solver dispatches to the
                     code-gen template when the suite isn't 'swebench'
      triggers     — keywords the retrieval-only ablation matches against
      inputs       — anything else the agent should see; we expose the
                     record under inputs.record so the prompt can show it
    """
    return {
        "id": task["id"],
        "description": (
            f"{task['description']}\n\n"
            f"Implement a single function `extract(record: dict) -> str`. "
            f"It must return a string. The function will be called with the record below.\n\n"
            f"Record:\n{json.dumps(task['record'], indent=2)}"
        ),
        "tags": [SUITE_NAME, "python_code"],
        "triggers": [SUITE_NAME, "python_code", "extract", "record"],
        "inputs": {"record": task["record"]},
    }


# ------------------------------------------------------------------- grader

def _grade_code(code: str, record: dict, expected: str) -> tuple[bool, str]:
    """Exec the agent's code in-process, call extract(record), compare.

    NOT A SAFE SANDBOX — see file docstring.

    Returns (passed, error_message). On any exception, returns
    (False, short_error) so the Critic has something concrete to read.
    """
    if not code.strip():
        return False, "agent produced empty code"
    namespace: dict[str, Any] = {}
    try:
        compiled = compile(code, "<extract>", "exec")
        exec(compiled, namespace)  # noqa: S102 — example only
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"
    except Exception as exc:  # noqa: BLE001
        return False, f"top-level raised: {type(exc).__name__}: {exc}"

    fn = namespace.get("extract")
    if not callable(fn):
        return False, "no callable named `extract` was defined"

    try:
        actual = fn(record)
    except Exception as exc:  # noqa: BLE001
        return False, f"extract(record) raised: {type(exc).__name__}: {exc}"

    if not isinstance(actual, str):
        return False, f"extract returned {type(actual).__name__}, expected str"
    if actual != expected:
        return False, f"got {actual!r}, expected {expected!r}"
    return True, ""


# ------------------------------------------------------------------ adapter

class CsvExtractAdapter:
    """SuiteAdapter for the CSV/JSON billing-zip extraction tasks."""

    name = SUITE_NAME

    def load(
        self,
        n_train: int,
        n_eval: int,
        seed: int,
        *,
        train_ids: list[str] | None = None,
        eval_ids: list[str] | None = None,
        **_ignored,
    ) -> tuple[list[dict], list[dict]]:
        all_tasks = _load_tasks_json()

        # --subset path: a checked-in subset JSON pins exact ids.
        # Honour it verbatim, ignoring n_train/n_eval/seed.
        if train_ids is not None and eval_ids is not None:
            by_id = {t["id"]: t for t in all_tasks}
            missing = [
                tid for tid in (*train_ids, *eval_ids) if tid not in by_id
            ]
            if missing:
                raise ValueError(f"subset references unknown ids: {missing[:5]}")
            return (
                [by_id[t] for t in train_ids],
                [by_id[t] for t in eval_ids],
            )

        rng = random.Random(seed)
        shuffled = list(all_tasks)
        rng.shuffle(shuffled)
        n_train = min(n_train, max(1, len(shuffled) - 1))
        train = shuffled[:n_train]
        eval_ = shuffled[n_train : n_train + max(1, n_eval)]
        if not eval_:
            raise ValueError(
                f"not enough tasks: {len(shuffled)} total, "
                f"need n_train ({n_train}) + n_eval ({n_eval})"
            )
        return train, eval_

    def run(
        self,
        engine: Engine,
        capsules: CapsuleStore,
        tasks: list[dict],
        **_ignored,
    ) -> BenchResult:
        # Same record-keeping invariant as MBPPRunner: we want exactly
        # one authoritative pass/fail capsule per task, written by us.
        # Silence the engine's per-attempt SUCCESS capsule.
        engine.record_capsules = False

        resolved = 0
        for task in tasks:
            engine_task = _to_engine_task(task)
            task_result: TaskResult | None = None
            code = ""
            try:
                task_result = engine.run(engine_task)
                code = _extract_code(task_result)
            except Exception as exc:  # noqa: BLE001 — applier boundary
                err = f"agent raised: {type(exc).__name__}: {exc}"
                _record(capsules, task, code, task_result, passed=False, error=err)
                continue

            passed, err = _grade_code(code, task["record"], task["expected"])
            if passed:
                resolved += 1
            _record(capsules, task, code, task_result, passed=passed, error=err)

        total = len(tasks)
        return BenchResult(
            total=total,
            resolved=resolved,
            pass_at_1=resolved / total if total else 0.0,
        )

    def pack_cli_kwargs(self, args) -> dict:
        # This adapter takes no extra CLI flags beyond the loop's
        # built-in ones (--rounds, --seed, --subset, …). If yours
        # needs flags (a DB connection string, a custom timeout),
        # forward them here.
        return {}


# ---------------------------------------------------------------- internal

def _record(
    capsules: CapsuleStore,
    task: dict,
    code: str,
    task_result: TaskResult | None,
    *,
    passed: bool,
    error: str,
) -> None:
    skill_id, skill_ver = _selection_metadata(task_result)
    capsules.record(
        skill_id=skill_id,
        skill_version=skill_ver,
        task_id=f"{SUITE_NAME}-{task['id']}",
        context={"tags": [SUITE_NAME], "triggers": [SUITE_NAME]},
        inputs={"record": task["record"], "expected": task["expected"]},
        result=ExecutionResult(
            outcome=Outcome.SUCCESS if passed else Outcome.FAIL,
            output={"code": code, "code_chars": len(code)},
            error=error or None,
            execution_time_ms=0.0,
            validation_passed=passed,
        ),
        metadata={"dataset": "examples/custom_task/tasks.json"},
    )


# ------------------------------------------------------------------ register

# Module-level side-effect: the moment Python imports this file, the
# adapter shows up under skillevo.adapters.ADAPTERS["csv_extract"]
# and run_skill_loop.py accepts --suite csv_extract.
register(SUITE_NAME, CsvExtractAdapter)
