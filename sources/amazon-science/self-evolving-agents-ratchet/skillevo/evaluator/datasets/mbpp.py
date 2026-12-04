# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MBPP+ integration.

MBPP+ (``evalplus/mbppplus``) ships 378 short Python problems in a
single ``test`` split. Each row's ``test`` field is a full Python
grading script (imports + helpers + asserts), not a list of bare
asserts — so we keep the block whole and run it verbatim.

What this module does:
  * ``load_mbpp_dataset`` — HuggingFace load of the 378-task test
    split, normalised to a single ``MBPPTask`` shape.
  * ``select_tasks`` — deterministic shuffle + slice.
  * ``evaluate_code`` — runs the candidate in a sandboxed subprocess
    against the task's grading block; a fresh process + wall-clock
    timeout gives us the same pass/fail signal the public
    leaderboard reports, without Docker.
  * ``MBPPRunner`` — drives ``Engine.run`` (or a user-supplied
    ``agent_applier``), evaluates, writes one capsule per task so
    the aggregator / curator treat MBPP+ capsules identically to
    SWE-Bench ones.

The module is **import-safe without the ``datasets`` extra** — heavy
imports happen inside the loader.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from skillevo.capsule.store import CapsuleStore
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.engine.engine import Engine, TaskResult
from skillevo.observability.logger import get_logger

logger = get_logger("evaluator.mbpp")


DEFAULT_DATASET_NAME = "evalplus/mbppplus"


@dataclass
class MBPPTask:
    task_id: str  # keep as string (mbpp+ ids are int-like)
    prompt: str
    test_list: list[str] = field(default_factory=list)
    test_setup_code: str = ""
    reference_code: str = ""  # gold (reference only)
    challenge_test_list: list[str] = field(default_factory=list)
    source_file: str = ""

    def to_agent_task(self) -> dict:
        """Convert to the dict shape that ``Engine.run`` expects.

        We pass the prompt + at most one example assert (Austin et al.
        2021 convention) so the agent knows the target function
        signature. The full ``test_list`` stays with the runner for
        grading only — leaking it into ``inputs`` lets skills trivially
        memoise the answers (a 2026-04-28 run built a lookup table
        keyed on the asserts and scored 0.99 without solving anything).
        ``test_setup_code`` is shared with the agent because it runs
        during grading and the agent's code has to be compatible.
        """
        example_assert = _first_assert_line(self.test_list)
        return {
            "id": f"mbpp-{self.task_id}",
            "description": self.prompt[:2000],
            "tags": ["mbpp"],
            "triggers": ["mbpp", "python_code"],
            "inputs": {
                "task_id": self.task_id,
                "prompt": self.prompt,
                "example_assert": example_assert,
                "setup": self.test_setup_code,
            },
        }


# --------------------------------------------------------------- dataset load


def load_mbpp_dataset(
    dataset_name: str = DEFAULT_DATASET_NAME,
) -> list[MBPPTask]:
    """Load the 378-task MBPP+ test split from HuggingFace.

    We only use the canonical ``evalplus/mbppplus`` test split — no
    other flavours. Pass a different ``dataset_name`` only if you're
    pointing at a local mirror of the same schema.
    """
    try:
        from datasets import load_dataset  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "`datasets` not installed; pip install 'skillevo[mbpp]'"
        ) from exc

    # Load HF_TOKEN from .env so the HF Hub stops emitting the
    # "unauthenticated requests" warning + applies the higher rate limit.
    from skillevo.core.env import load_dotenv
    load_dotenv()
    ds = load_dataset(dataset_name, split="test")
    tasks: list[MBPPTask] = []
    seen_ids: set[str] = set()
    for row in ds:
        t = _normalize_row(row)
        if t.task_id in seen_ids:
            continue
        seen_ids.add(t.task_id)
        tasks.append(t)
    return tasks


def _normalize_row(row: dict) -> MBPPTask:
    task_id = str(
        row.get("task_id") if row.get("task_id") is not None else row.get("id", "")
    )
    prompt = row.get("text") or row.get("prompt") or ""
    reference = row.get("code") or row.get("canonical_solution") or ""
    setup = row.get("test_setup_code", "") or ""
    challenge = _coerce_list(row.get("challenge_test_list"))
    source = row.get("source_file", "") or ""

    # evalplus/mbppplus stores the full grading script in `test` —
    # imports, helper defs (is_floats, assertion), input fixtures,
    # AND the asserts. It is NOT a list of independent asserts; the
    # asserts reference the helpers defined above them. Splitting it
    # drops the helpers and corrupts multi-line asserts, causing
    # widespread IndentationError. Keep the block whole:
    # a one-element test_list that roundtrips verbatim into
    # tests.py via "\n".join(tests).
    raw_tests = row.get("test") or row.get("assertion") or ""
    if isinstance(raw_tests, str) and raw_tests.strip():
        tests = [raw_tests]
    else:
        tests = _coerce_list(raw_tests)

    return MBPPTask(
        task_id=task_id,
        prompt=prompt,
        test_list=tests,
        test_setup_code=setup,
        reference_code=reference,
        challenge_test_list=challenge,
        source_file=source,
    )


def _coerce_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return [value] if value.strip() else []
        return [str(v) for v in parsed] if isinstance(parsed, list) else []
    return []


def select_tasks(
    tasks: list[MBPPTask], n: int = 50, seed: int = 42
) -> list[MBPPTask]:
    """Deterministic shuffle + slice. MBPP+ has no stratification."""
    import random

    if n <= 0 or n >= len(tasks):
        return list(tasks)
    rng = random.Random(seed)
    return rng.sample(tasks, n)


# ------------------------------------------------------------------ evaluate


def evaluate_code(
    task: MBPPTask,
    candidate_code: str,
    *,
    timeout: int = 10,
    use_challenge_tests: bool = False,
) -> dict:
    """Execute ``candidate_code`` + the task's tests in a fresh subprocess.

    Returns ``{"task_id", "passed", "error", "n_tests"}``. A fresh
    ``python -c`` process plus a wall-clock timeout means:
      * sys.settrace / signal / stdlib-global pollution cannot leak
        between tasks
      * infinite loops die at ``timeout`` seconds

    Security: the candidate is arbitrary code and so are the assertions
    — run this under whatever isolation your deployment requires.
    """
    tests = list(task.test_list)
    if use_challenge_tests and task.challenge_test_list:
        tests.extend(task.challenge_test_list)

    if not candidate_code.strip():
        return {
            "task_id": task.task_id,
            "passed": False,
            "error": "empty candidate code",
            "n_tests": len(tests),
        }
    if not tests:
        return {
            "task_id": task.task_id,
            "passed": False,
            "error": "no tests available for this task",
            "n_tests": 0,
        }

    with tempfile.TemporaryDirectory(prefix="skillevo_mbpp_") as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "candidate.py").write_text(candidate_code)
        (tmp_path / "setup.py").write_text(task.test_setup_code or "")
        (tmp_path / "tests.py").write_text("\n".join(tests))
        runner = tmp_path / "run.py"
        runner.write_text(_RUNNER_SCRIPT)
        try:
            proc = subprocess.run(
                [sys.executable, str(runner)],
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=tmp,
            )
        except subprocess.TimeoutExpired:
            return {
                "task_id": task.task_id,
                "passed": False,
                "error": f"timeout after {timeout}s",
                "n_tests": len(tests),
            }

    if proc.returncode == 0:
        return {
            "task_id": task.task_id,
            "passed": True,
            "error": None,
            "n_tests": len(tests),
        }
    err_tail = (proc.stderr or proc.stdout or "").strip()[-400:]
    return {
        "task_id": task.task_id,
        "passed": False,
        "error": err_tail or f"exit={proc.returncode}",
        "n_tests": len(tests),
    }


# Runner executed in a fresh subprocess against the per-task temp dir.
# Reads candidate / setup / tests from sibling files so we don't have to
# escape them into a source literal.
_RUNNER_SCRIPT = textwrap.dedent(
    """
    import pathlib, sys
    here = pathlib.Path(__file__).parent
    ns = {}
    exec((here / 'candidate.py').read_text(), ns)
    setup = (here / 'setup.py').read_text()
    if setup.strip():
        exec(setup, ns)
    exec((here / 'tests.py').read_text(), ns)
    sys.exit(0)
    """
).lstrip()


# ------------------------------------------------------------------ Ratchet runner


# A function that, given the task, returns the candidate Python code.
# Injectable so tests and future Claude-Code backends can swap in their
# own implementation without going through ``Engine.run``.
AgentApplier = Callable[[MBPPTask], str]


@dataclass
class MBPPRunResult:
    suite: str
    total: int
    resolved: int
    pass_at_1: float
    wall_time_s: float
    per_task: list[dict] = field(default_factory=list)


class MBPPRunner:
    """End-to-end MBPP+ runner that writes capsules.

    Flow per task:
      1. ``agent_applier(task)`` — or drive ``Engine.run(task_dict)``
         and pull ``output["code"]`` (or a fenced python block from
         ``output["text"]``) out of the ``TaskResult``.
      2. ``evaluate_code`` — subprocess, pass/fail.
      3. ``CapsuleStore.record`` — one capsule per task with the full
         trace so the curator can score per-skill rates.
    """

    def __init__(
        self,
        engine: Engine,
        capsules: CapsuleStore,
        *,
        dataset_name: str = DEFAULT_DATASET_NAME,
        eval_timeout_s: int = 10,
        use_challenge_tests: bool = False,
        concurrency: int = 8,
    ):
        self.engine = engine
        self.capsules = capsules
        self.dataset_name = dataset_name
        self.eval_timeout_s = eval_timeout_s
        self.use_challenge_tests = use_challenge_tests
        # Parallelism for the per-task loop. Each task is ~1.5s of
        # Bedrock wait + a ~50-300ms subprocess grader, so threads
        # (IO-bound) give a ~7x speedup at concurrency=8 without
        # blowing Bedrock's rate limits. concurrency=1 keeps the
        # sequential behaviour for tests / deterministic repro.
        self.concurrency = max(1, int(concurrency))
        # We write one authoritative pass/fail capsule per task below;
        # silence the engine's per-attempt SUCCESS capsule so stats
        # aren't inflated by dispatcher skills whose apply() returns
        # without raising but produces no usable code.
        self.engine.record_capsules = False

    def run(
        self,
        tasks: list[MBPPTask],
        *,
        agent_applier: AgentApplier | None = None,
    ) -> MBPPRunResult:
        import time

        start = time.perf_counter()
        if self.concurrency <= 1 or len(tasks) <= 1:
            per_task = [self._run_one(t, agent_applier) for t in tasks]
        else:
            per_task = self._run_parallel(tasks, agent_applier)
        resolved = sum(1 for r in per_task if r["passed"])

        wall = time.perf_counter() - start
        total = len(tasks)
        return MBPPRunResult(
            suite="mbpp",
            total=total,
            resolved=resolved,
            pass_at_1=resolved / total if total else 0.0,
            wall_time_s=wall,
            per_task=per_task,
        )

    def _run_parallel(
        self, tasks: list[MBPPTask], agent_applier: AgentApplier | None
    ) -> list[dict]:
        """Fan out per-task execution across a thread pool.

        Safety: _run_one is self-contained per task — reads only its
        own task, writes one capsule via CapsuleStore.record (per-call
        SQLite connection, safe under concurrent writes), and returns
        an independent dict.
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed

        results_by_index: dict[int, dict] = {}
        with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
            futures = {
                pool.submit(self._run_one, task, agent_applier): i
                for i, task in enumerate(tasks)
            }
            for fut in as_completed(futures):
                i = futures[fut]
                try:
                    results_by_index[i] = fut.result()
                except Exception as exc:  # noqa: BLE001 — preserve batch
                    logger.warning(
                        "mbpp task %s crashed in thread: %s",
                        tasks[i].task_id,
                        exc,
                    )
                    results_by_index[i] = {
                        "task_id": tasks[i].task_id,
                        "passed": False,
                        "error": f"thread crashed: {exc}",
                    }
        return [results_by_index[i] for i in range(len(tasks))]

    def _run_one(
        self, task: MBPPTask, agent_applier: AgentApplier | None
    ) -> dict:
        logger.info("mbpp task=%s", task.task_id)
        task_result: TaskResult | None = None
        try:
            if agent_applier is not None:
                code = agent_applier(task)
            else:
                task_result = self.engine.run(task.to_agent_task())
                code = _extract_code(task_result)
        except Exception as exc:  # noqa: BLE001 — applier boundary
            self._record_failure(task, f"agent raised: {exc}")
            return {
                "task_id": task.task_id,
                "passed": False,
                "error": f"agent raised: {exc}",
            }

        if not code:
            chosen_skill_id, chosen_skill_ver = _selection_metadata(task_result)
            if chosen_skill_id == NO_SKILL_SENTINEL:
                self._record_failure(task, "agent produced empty code")
            else:
                self.capsules.record(
                    skill_id=chosen_skill_id,
                    skill_version=chosen_skill_ver,
                    task_id=f"mbpp-{task.task_id}",
                    context={"tags": ["mbpp"], "triggers": ["mbpp"]},
                    inputs=_capsule_inputs(task),
                    result=ExecutionResult(
                        outcome=Outcome.FAIL,
                        output={"code": "", "code_chars": 0},
                        error="skill returned no extractable code",
                        execution_time_ms=0.0,
                        validation_passed=False,
                    ),
                    metadata={
                        "dataset": self.dataset_name,
                        "reason": "empty_code",
                    },
                )
            return {
                "task_id": task.task_id,
                "passed": False,
                "error": "agent produced empty code",
            }

        eval_result = evaluate_code(
            task,
            code,
            timeout=self.eval_timeout_s,
            use_challenge_tests=self.use_challenge_tests,
        )
        passed = bool(eval_result.get("passed"))

        chosen_skill_id, chosen_skill_ver = _selection_metadata(task_result)
        rendered_prompt = _extract_rendered_prompt(task_result)
        replay = _extract_replay_ids(task_result)
        self.capsules.record(
            skill_id=chosen_skill_id,
            skill_version=chosen_skill_ver,
            task_id=f"mbpp-{task.task_id}",
            context={"tags": ["mbpp"], "triggers": ["mbpp"]},
            inputs=_capsule_inputs(task),
            result=ExecutionResult(
                outcome=Outcome.SUCCESS if passed else Outcome.FAIL,
                output={
                    "code": code,
                    "code_chars": len(code),
                    "rendered_prompt": rendered_prompt,
                    **replay,
                },
                error=eval_result.get("error"),
                execution_time_ms=0.0,
                validation_passed=passed,
            ),
            metadata={
                "eval": eval_result,
                "dataset": self.dataset_name,
            },
        )
        return {
            "task_id": task.task_id,
            "passed": passed,
            "error": eval_result.get("error"),
            "code_chars": len(code),
            "skill_id": chosen_skill_id,
        }

    def _record_failure(self, task: MBPPTask, error: str) -> None:
        self.capsules.record(
            skill_id=NO_SKILL_SENTINEL,
            skill_version="",
            task_id=f"mbpp-{task.task_id}",
            context={"tags": ["mbpp"], "triggers": ["mbpp"]},
            inputs=_capsule_inputs(task),
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error=error,
                execution_time_ms=0.0,
                validation_passed=False,
            ),
            metadata={"dataset": self.dataset_name},
        )


def _first_assert_line(test_list: list[str]) -> str:
    """Return the first top-level ``assert ...`` line across ``test_list``.

    For MBPP+ the single entry is a full Python script with imports
    and helpers — we want the first assert **at column 0** (not
    asserts nested inside helper defs like
    ``def assertion(): assert out == exp``). Returns an empty string
    if nothing matches.
    """
    for item in test_list or []:
        if not isinstance(item, str):
            continue
        for line in item.splitlines():
            if line.startswith("assert "):
                return line.strip()
    # Fallback: if there's no column-0 assert, take the first assert
    # anywhere — better than empty for usability.
    for item in test_list or []:
        if not isinstance(item, str):
            continue
        for line in item.splitlines():
            s = line.strip()
            if s.startswith("assert "):
                return s
    return ""


def _capsule_inputs(task: MBPPTask) -> dict:
    """Forensic input record for the capsule."""
    return {
        "task_id": task.task_id,
        "prompt": task.prompt,
        "example_assert": _first_assert_line(task.test_list),
        "test_list": list(task.test_list),
        "setup": task.test_setup_code,
    }


def _extract_code(task_result: TaskResult) -> str:
    """Pull Python source out of a TaskResult."""
    if task_result.final is None:
        return ""
    output = task_result.final.output
    if isinstance(output, str):
        return _strip_fence(output)
    if isinstance(output, dict):
        if isinstance(output.get("code"), str):
            return output["code"]
        if isinstance(output.get("text"), str):
            return _strip_fence(output["text"])
    return ""


def _strip_fence(text: str) -> str:
    """Extract a fenced ``python`` block if present, else return as-is."""
    marker = "```python"
    if marker in text:
        after = text.split(marker, 1)[1]
        body = after.split("```", 1)[0]
        return body.strip()
    if "```" in text:
        body = text.split("```", 1)[1].split("```", 1)[0]
        return body.strip()
    return text.strip()


def _extract_rendered_prompt(task_result: TaskResult | None) -> str:
    """Rendered solver prompt, stored under ``output['rendered_prompt']``."""
    if task_result is None or task_result.final is None:
        return ""
    out = task_result.final.output
    if isinstance(out, dict):
        return out.get("rendered_prompt", "") or ""
    return ""


def _extract_replay_ids(task_result: TaskResult | None) -> dict:
    """Bedrock model id that actually answered (+ whether the
    fallback kicked in). These are the only facts not recoverable
    from (PROMPTS + skill_id/version + task inputs), so they're the
    only extra bits we store beyond ``rendered_prompt``."""
    if task_result is None or task_result.final is None:
        return {}
    out = task_result.final.output
    if not isinstance(out, dict):
        return {}
    return {
        "model_id": out.get("model_id"),
        "used_fallback": bool(out.get("used_fallback", False)),
    }


def _selection_metadata(task_result: TaskResult | None) -> tuple[str, str]:
    if task_result is None or not task_result.selections:
        return NO_SKILL_SENTINEL, ""
    sel = task_result.selections[0]
    return sel.skill.id, sel.skill.version
