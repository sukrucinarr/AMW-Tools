# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SWE-Bench Verified integration.

Adapted from ``~/PBRS-Rule-Shaping/src/utils/swebench.py``:
  - load ``princeton-nlp/SWE-bench_Verified`` via HuggingFace datasets
  - stratified subset selection (round-robin across repos for diversity)
  - per-task repo checkout at the exact ``base_commit``
  - evaluation via the official ``swebench.harness.run_evaluation`` Docker
    harness — produces the same pass/fail signal as the public leaderboard

What Ratchet adds on top:
  - ``SWEBenchRunner.run`` wires each task into ``Engine.run`` and writes
    a Capsule with ``outcome = SUCCESS`` iff the Docker harness says the
    instance resolved. Failed patch applications and harness timeouts are
    captured as FAIL capsules so the aggregator sees them.

Requirements:
  - ``pip install 'skillevo[swebench]'`` (adds ``datasets``).
  - Docker daemon running (harness launches per-repo containers).
  - Network access to HuggingFace + GitHub for first-time checkouts.

This module is **import-safe without those extras** — the heavy imports
happen inside the loader / evaluator functions.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from skillevo.capsule.store import CapsuleStore
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.engine.engine import Engine, TaskResult
from skillevo.observability.logger import get_logger

logger = get_logger("evaluator.swebench")


DEFAULT_DATASET_NAME = "princeton-nlp/SWE-bench_Verified"


@dataclass
class SWEBenchTask:
    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str
    hints_text: str = ""
    patch: str = ""  # gold patch (reference only)
    test_patch: str = ""
    version: str = ""
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)

    def to_agent_task(self) -> dict:
        """Convert to the dict shape that ``Engine.run`` expects."""
        return {
            "id": self.instance_id,
            "description": self.problem_statement[:2000],
            "tags": ["swebench", self.repo],
            "triggers": ["swebench"],
            "inputs": {
                "repo": self.repo,
                "base_commit": self.base_commit,
                "problem_statement": self.problem_statement,
                "hints": self.hints_text,
                "instance_id": self.instance_id,
            },
        }


# --------------------------------------------------------------- dataset load


def load_swebench_dataset(
    dataset_name: str = DEFAULT_DATASET_NAME,
    split: str = "test",
) -> list[SWEBenchTask]:
    """Load SWE-Bench Verified from HuggingFace.

    The schema stores ``FAIL_TO_PASS`` / ``PASS_TO_PASS`` as JSON strings; we
    parse them into lists.
    """
    try:
        from datasets import load_dataset  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "`datasets` not installed; pip install 'skillevo[swebench]'"
        ) from exc

    # Load HF_TOKEN from .env so the HF Hub stops emitting the
    # "unauthenticated requests" warning + applies the higher rate limit.
    from skillevo.core.env import load_dotenv
    load_dotenv()
    ds = load_dataset(dataset_name, split=split)

    tasks: list[SWEBenchTask] = []
    for row in ds:
        tasks.append(
            SWEBenchTask(
                instance_id=row["instance_id"],
                repo=row["repo"],
                base_commit=row["base_commit"],
                problem_statement=row["problem_statement"],
                hints_text=row.get("hints_text", "") or "",
                patch=row.get("patch", "") or "",
                test_patch=row.get("test_patch", "") or "",
                version=row.get("version", "") or "",
                fail_to_pass=_maybe_json(row.get("FAIL_TO_PASS", "[]")),
                pass_to_pass=_maybe_json(row.get("PASS_TO_PASS", "[]")),
            )
        )
    return tasks


def _maybe_json(value: Any) -> list[str]:
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str):
        try:
            out = json.loads(value)
        except json.JSONDecodeError:
            return []
        return out if isinstance(out, list) else []
    return []


def select_tasks(
    tasks: list[SWEBenchTask], n: int = 50, seed: int = 42
) -> list[SWEBenchTask]:
    """Stratified subset selection: round-robin across repos for diversity.

    Matches PBRS-Rule-Shaping's protocol so result tables are comparable.
    """
    import random

    rng = random.Random(seed)
    by_repo: dict[str, list[SWEBenchTask]] = {}
    for t in tasks:
        by_repo.setdefault(t.repo, []).append(t)

    repos_sorted = sorted(by_repo.keys(), key=lambda r: -len(by_repo[r]))
    repo_iters = {r: iter(rng.sample(ts, len(ts))) for r, ts in by_repo.items()}

    selected: list[SWEBenchTask] = []
    while len(selected) < n:
        added = False
        for repo in repos_sorted:
            if len(selected) >= n:
                break
            try:
                selected.append(next(repo_iters[repo]))
                added = True
            except StopIteration:
                continue
        if not added:
            break
    return selected[:n]


# ------------------------------------------------------------- repo checkout


def checkout_repo(task: SWEBenchTask, work_dir: Path | str) -> Path:
    """Clone (or reset) ``task.repo`` at ``task.base_commit`` inside ``work_dir``.

    Uses instance_id as the directory key so parallel tasks from the
    same repo get independent checkouts.
    """
    work_dir = Path(work_dir)
    repo_dir = work_dir / task.instance_id.replace("/", "__")

    if repo_dir.exists():
        subprocess.run(
            ["git", "checkout", task.base_commit, "--force"],
            cwd=str(repo_dir),
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["git", "clean", "-fdx"],
            cwd=str(repo_dir),
            capture_output=True,
            check=True,
        )
    else:
        repo_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", f"https://github.com/{task.repo}.git", str(repo_dir)],
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["git", "checkout", task.base_commit],
            cwd=str(repo_dir),
            capture_output=True,
            check=True,
        )
    return repo_dir


def get_agent_patch(repo_dir: Path | str) -> str:
    """Return ``git diff`` in the given repo — what the agent changed."""
    proc = subprocess.run(
        ["git", "diff"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
    )
    return proc.stdout


# ------------------------------------------------------------------ evaluate


def evaluate_patch_docker(
    instance_id: str,
    agent_patch: str,
    *,
    run_id: str = "skillevo",
    timeout: int = 300,
    dataset_name: str = DEFAULT_DATASET_NAME,
) -> dict:
    """Run the official SWE-Bench Docker harness on a single patch.

    Returns ``{"instance_id", "passed", "error", "report"}``.
    """
    with tempfile.TemporaryDirectory(prefix="swebench_eval_") as tmp:
        tmpdir = Path(tmp)
        pred_file = tmpdir / "predictions.json"
        prediction = [
            {
                "instance_id": instance_id,
                "model_patch": agent_patch,
                "model_name_or_path": "skillevo",
            }
        ]
        pred_file.write_text(json.dumps(prediction))

        report_dir = tmpdir / "reports"
        report_dir.mkdir()

        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "swebench.harness.run_evaluation",
                    "--dataset_name",
                    dataset_name,
                    "--split",
                    "test",
                    "--predictions_path",
                    str(pred_file),
                    "--instance_ids",
                    instance_id,
                    "--max_workers",
                    "1",
                    "--run_id",
                    run_id,
                    "--timeout",
                    str(timeout),
                    "--cache_level",
                    "instance",
                    "--report_dir",
                    str(report_dir),
                ],
                capture_output=True,
                text=True,
                timeout=timeout + 120,
            )
        except subprocess.TimeoutExpired:
            subprocess.run(
                ["docker", "container", "prune", "-f"],
                capture_output=True, timeout=30,
            )
            return {
                "instance_id": instance_id,
                "passed": False,
                "error": f"swebench harness timed out after {timeout + 120}s",
            }
        except FileNotFoundError as exc:
            return {
                "instance_id": instance_id,
                "passed": False,
                "error": f"swebench harness not installed: {exc}",
            }

        # Remove stopped containers from this evaluation to reclaim disk.
        subprocess.run(
            ["docker", "container", "prune", "-f"],
            capture_output=True, timeout=30,
        )

        report = _locate_report(report_dir, run_id)

        if report is None:
            return {
                "instance_id": instance_id,
                "passed": False,
                "error": f"no report file; stderr tail: {proc.stderr[-500:]}",
            }
        resolved = set(report.get("resolved_ids", []))
        return {
            "instance_id": instance_id,
            "passed": instance_id in resolved,
            "error": None,
            "report": report,
        }


def _locate_report(report_dir: Path, run_id: str) -> Optional[dict]:
    candidates = [
        report_dir / f"skillevo.{run_id}.json",
        Path.cwd() / f"skillevo.{run_id}.json",
    ]
    for path in candidates:
        if path.exists():
            try:
                data = json.loads(path.read_text())
            except json.JSONDecodeError:
                continue
            if path.parent == Path.cwd():
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            return data
    return None


# ------------------------------------------------------------------ Ratchet runner


# Type of a function that (after ``checkout_repo``) applies the agent to the
# working tree. It receives the task and the repo_dir and must return the
# unified diff string. Injectable so tests (and future Claude-Code / subprocess
# backends) can swap in their own implementation.
AgentApplier = Callable[[SWEBenchTask, Path], str]


@dataclass
class SWEBenchRunResult:
    suite: str
    total: int
    resolved: int
    pass_at_1: float
    wall_time_s: float
    per_task: list[dict] = field(default_factory=list)


class SWEBenchRunner:
    """End-to-end SWE-Bench Verified runner that writes capsules.

    Flow per task:
      1. ``checkout_repo`` at base_commit
      2. ``agent_applier(task, repo_dir)`` — writes a patch in the working tree
         and returns the unified diff (or ``""`` if the agent produced nothing)
      3. ``evaluate_patch_docker`` — official pass/fail
      4. ``CapsuleStore.record`` — one capsule per task with the full trace
         so the aggregator can compute per-repo / per-skill Wilson scores

    If ``agent_applier`` is ``None``, we default to driving ``Engine.run``
    and expect the selected skill to return a dict with ``"patch": "<diff>"``.
    """

    def __init__(
        self,
        engine: Engine,
        capsules: CapsuleStore,
        *,
        work_dir: Path | str | None = None,
        dataset_name: str = DEFAULT_DATASET_NAME,
        eval_timeout_s: int = 300,
        run_id_prefix: str = "skillevo",
        concurrency: int = 8,
    ):
        self.engine = engine
        self.capsules = capsules
        self.work_dir = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="skillevo_swebench_"))
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.dataset_name = dataset_name
        self.eval_timeout_s = eval_timeout_s
        self.run_id_prefix = run_id_prefix
        self.concurrency = concurrency
        # Docker harness is the ground truth; silence the engine's
        # per-attempt SUCCESS capsule so stats reflect actual patches
        # that passed, not apply() calls that merely didn't raise.
        self.engine.record_capsules = False

    def run(
        self,
        tasks: list[SWEBenchTask],
        *,
        agent_applier: AgentApplier | None = None,
    ) -> SWEBenchRunResult:
        import time

        start = time.perf_counter()
        if self.concurrency <= 1 or len(tasks) <= 1:
            per_task = [self._run_one(t, agent_applier) for t in tasks]
        else:
            per_task = self._run_parallel(tasks, agent_applier)
        resolved = sum(1 for r in per_task if r["passed"])

        wall = time.perf_counter() - start
        total = len(tasks)
        return SWEBenchRunResult(
            suite="swebench_verified",
            total=total,
            resolved=resolved,
            pass_at_1=resolved / total if total else 0.0,
            wall_time_s=wall,
            per_task=per_task,
        )

    def _run_parallel(
        self,
        tasks: list[SWEBenchTask],
        agent_applier: AgentApplier | None,
    ) -> list[dict]:
        """Fan out per-task execution across a thread pool.

        Each task gets its own repo checkout dir (keyed by instance_id)
        so parallel tasks don't conflict on the filesystem. The Engine
        and CapsuleStore are thread-safe (per-call DB connections).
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
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "swebench task %s crashed in thread: %s",
                        tasks[i].instance_id,
                        exc,
                    )
                    results_by_index[i] = {
                        "instance_id": tasks[i].instance_id,
                        "passed": False,
                        "error": f"thread crashed: {exc}",
                    }
        return [results_by_index[i] for i in range(len(tasks))]

    def _run_one(
        self, task: SWEBenchTask, agent_applier: AgentApplier | None
    ) -> dict:
        logger.info("swebench task=%s repo=%s", task.instance_id, task.repo)
        try:
            repo_dir = checkout_repo(task, self.work_dir)
        except subprocess.CalledProcessError as exc:
            self._record_failure(task, f"checkout failed: {exc}", patch="")
            return {
                "instance_id": task.instance_id,
                "passed": False,
                "error": f"checkout failed: {exc}",
            }

        # 2. Run the agent
        task_result: TaskResult | None = None
        try:
            if agent_applier is not None:
                patch = agent_applier(task, repo_dir)
            else:
                task_result = self.engine.run(task.to_agent_task())
                patch = _extract_patch(task_result, repo_dir)
        except Exception as exc:  # noqa: BLE001 — boundary with user-supplied applier
            self._record_failure(task, f"agent raised: {exc}", patch="")
            shutil.rmtree(repo_dir, ignore_errors=True)
            return {
                "instance_id": task.instance_id,
                "passed": False,
                "error": f"agent raised: {exc}",
            }

        if not patch:
            self._record_failure(task, "agent produced empty patch", patch="")
            shutil.rmtree(repo_dir, ignore_errors=True)
            return {
                "instance_id": task.instance_id,
                "passed": False,
                "error": "agent produced empty patch",
            }

        # 3. Official evaluation
        eval_result = evaluate_patch_docker(
            task.instance_id,
            patch,
            run_id=f"{self.run_id_prefix}_{task.instance_id}".replace("/", "_"),
            timeout=self.eval_timeout_s,
            dataset_name=self.dataset_name,
        )
        passed = bool(eval_result.get("passed"))

        # 4. Capsule
        chosen_skill_id, chosen_skill_ver = _selection_metadata(task_result)
        self.capsules.record(
            skill_id=chosen_skill_id,
            skill_version=chosen_skill_ver,
            task_id=task.instance_id,
            context={
                "tags": ["swebench", task.repo],
                "triggers": ["swebench"],
                "repo": task.repo,
            },
            inputs=_capsule_inputs(task),
            result=ExecutionResult(
                outcome=Outcome.SUCCESS if passed else Outcome.FAIL,
                output={
                    "patch": patch,
                    "patch_bytes": len(patch),
                    "rendered_prompt": _extract_rendered_prompt(task_result),
                    **_extract_replay_ids(task_result),
                },
                error=eval_result.get("error"),
                execution_time_ms=0.0,
                validation_passed=passed,
            ),
            metadata={
                "eval": {k: v for k, v in eval_result.items() if k != "report"},
                "repo": task.repo,
                "base_commit": task.base_commit,
            },
        )
        # Clean up the repo checkout to reclaim disk space.
        # checkout_repo() will re-clone if needed next round.
        shutil.rmtree(repo_dir, ignore_errors=True)

        return {
            "instance_id": task.instance_id,
            "passed": passed,
            "error": eval_result.get("error"),
            "patch_bytes": len(patch),
            "skill_id": chosen_skill_id,
        }

    def _record_failure(self, task: SWEBenchTask, error: str, *, patch: str) -> None:
        self.capsules.record(
            skill_id=NO_SKILL_SENTINEL,
            skill_version="",
            task_id=task.instance_id,
            context={
                "tags": ["swebench", task.repo],
                "triggers": ["swebench"],
                "repo": task.repo,
            },
            inputs=_capsule_inputs(task),
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                output={"patch": patch or "", "patch_bytes": len(patch or "")},
                error=error,
                execution_time_ms=0.0,
                validation_passed=False,
            ),
            metadata={"repo": task.repo, "base_commit": task.base_commit},
        )


def _capsule_inputs(task: SWEBenchTask) -> dict:
    """Forensic input record for the capsule. Enough to reproduce the
    task offline without re-querying HuggingFace."""
    return {
        "instance_id": task.instance_id,
        "repo": task.repo,
        "base_commit": task.base_commit,
        "problem_statement": task.problem_statement,
        "hints": task.hints_text,
    }


def _extract_patch(task_result: TaskResult, repo_dir: Path) -> str:
    """Pull a unified diff out of a TaskResult, falling back to git diff."""
    if task_result.final is not None:
        output = task_result.final.output
        if isinstance(output, dict) and isinstance(output.get("patch"), str):
            return output["patch"]
    return get_agent_patch(repo_dir)


def _extract_rendered_prompt(task_result: TaskResult | None) -> str:
    if task_result is None or task_result.final is None:
        return ""
    out = task_result.final.output
    if isinstance(out, dict):
        return out.get("rendered_prompt", "") or ""
    return ""


def _extract_replay_ids(task_result: TaskResult | None) -> dict:
    """Bedrock model id + fallback flag. Matches the MBPP runner."""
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
