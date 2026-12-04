# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""TaskSolver + loop's delta-over-baseline metric.

Covers:
  * TaskSolver picks the code vs patch prompt from task metadata,
  * empty LLM output becomes a FAIL (not a silent SUCCESS),
  * LLM exceptions turn into FAIL with the error in ``error``,
  * run_loop populates eval_baseline_pass_at_1 (= round-0 eval) +
    eval_delta_over_baseline on every round.
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from scripts.run_skill_loop import (  # noqa: E402
    ADAPTERS,
    BenchResult,
    SuiteAdapter,
    run_loop,
)
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.engine.engine import Engine as AgentEngine
from skillevo.engine.solver import TaskSolver
from skillevo.llm.client import LLMResponse
from skillevo.storage.sqlite_store import SQLiteStorage


class _CannedLLM:
    """Returns whatever ``returns`` dict maps the matched system prompt to.

    Matches by substring of the system prompt so we can tell the code
    vs patch fallbacks apart.
    """

    backend = "canned"

    def __init__(self, returns: dict[str, str]):
        self.returns = returns
        self.calls: list[tuple[str, str]] = []

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls.append((system or "", prompt))
        for marker, text in self.returns.items():
            if marker in (system or ""):
                return LLMResponse(text=text, backend=self.backend)
        return LLMResponse(text="", backend=self.backend)


def test_fallback_picks_code_prompt_for_mbpp_style_task():
    llm = _CannedLLM(
        {
            "MBPP+": "def solve():\n    return 42\n",
            "SWE-bench": "SHOULD NOT BE USED",
        }
    )
    policy = TaskSolver(llm=llm)
    task = {
        "id": "t1",
        "description": "return 42",
        "tags": ["mbpp"],
        "triggers": ["mbpp", "python_code"],
        "inputs": {"prompt": "write a function that returns 42"},
    }
    r = policy.run(task)
    assert r.outcome == Outcome.SUCCESS
    assert "def solve()" in r.output["code"]
    assert "return 42" in r.output["code"]
    # Only the MBPP+ prompt should have been invoked.
    assert any("MBPP+" in s for s, _ in llm.calls)


def test_fallback_picks_patch_prompt_for_swebench_task():
    llm = _CannedLLM(
        {
            "SWE-bench": "--- a/foo.py\n+++ b/foo.py\n@@ -1 +1 @@\n-old\n+new\n",
            "MBPP+": "SHOULD NOT BE USED",
        }
    )
    policy = TaskSolver(llm=llm)
    task = {
        "id": "swe-123",
        "description": "fix X",
        "tags": ["swebench"],
        "triggers": ["swebench"],
        "inputs": {
            "repo": "foo/bar",
            "instance_id": "swe-123",
            "problem_statement": "fix X",
        },
    }
    r = policy.run(task)
    assert r.outcome == Outcome.SUCCESS
    assert "patch" in r.output and "--- a/foo.py" in r.output["patch"]
    assert any("SWE-bench" in s for s, _ in llm.calls)


def test_fallback_empty_response_is_fail_not_silent_success():
    policy = TaskSolver(llm=_CannedLLM({}))
    task = {"id": "t", "tags": ["mbpp"], "triggers": ["mbpp"], "inputs": {}}
    r = policy.run(task)
    assert r.outcome == Outcome.FAIL
    assert "empty" in (r.error or "").lower()


def test_fallback_llm_exception_becomes_fail():
    class _ExplodingLLM:
        backend = "boom"

        def complete(self, *a, **k):  # noqa: ARG002
            raise RuntimeError("rate-limited")

    policy = TaskSolver(llm=_ExplodingLLM())
    task = {"id": "t", "tags": ["mbpp"], "inputs": {}}
    r = policy.run(task)
    assert r.outcome == Outcome.FAIL
    assert "rate-limited" in (r.error or "")


def test_engine_falls_back_when_router_returns_nothing(tmp_path: Path):
    """Empty bank → every task goes through the solver. This is
    the baseline path; no opt-in flag required."""
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)
    storage = SQLiteStorage(cfg.db_path)

    class _PatchFallback:
        def __init__(self):
            self.called = 0

        def run(self, task, *, skill=None, temperature=None):  # noqa: ARG002
            self.called += 1
            return ExecutionResult(
                outcome=Outcome.SUCCESS, output={"code": "pass\n"}, execution_time_ms=0.0
            )

    fb = _PatchFallback()
    eng = AgentEngine(storage, cfg, solver=fb)
    r = eng.run({"id": "t", "tags": ["mbpp"], "triggers": ["mbpp"], "inputs": {}})
    assert r.success is True
    assert fb.called == 1
    assert r.selections == []  # router returned nothing since bank is empty


# ---------------- run_loop delta metric -----------------


class _FakeTask:
    def __init__(self, tid: str):
        self.task_id = tid


class _ScriptedAdapter(SuiteAdapter):
    """Returns scripted pass@1 values. adapter.run is called 2x per
    round now: eval then train. Pop from ``scores`` in that order."""

    def __init__(self, scores: list[float]):
        super().__init__("fake_delta")
        self._scores = list(scores)
        self._idx = 0

    def load(self, n_train, n_eval, seed, **kw):
        return (
            [_FakeTask(f"train-{i}") for i in range(n_train)],
            [_FakeTask(f"eval-{i}") for i in range(n_eval)],
        )

    def run(self, engine, capsules, tasks, **kw):
        score = self._scores[self._idx] if self._idx < len(self._scores) else 0.0
        self._idx += 1
        total = len(tasks)
        resolved = int(round(score * total))
        return BenchResult(total=total, resolved=resolved, pass_at_1=score)


def _loop_cfg(tmp_path: Path) -> None:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "capsules" / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)


def test_loop_derives_baseline_from_round_0(tmp_path: Path, monkeypatch):
    """Baseline pass@1 is round 0 eval (empty-bank case); later rounds'
    delta measures what the bank added above that baseline."""
    _loop_cfg(tmp_path)
    # round 0 eval=0.3, train=0.3; round 1 eval=0.6, train=0.6;
    # round 2 eval=0.7, train=0.7. Baseline = 0.3 for all.
    adapter = _ScriptedAdapter([0.3, 0.3, 0.6, 0.6, 0.7, 0.7])
    monkeypatch.setitem(ADAPTERS, "fake_delta", lambda: adapter)

    report = run_loop(
        suite="fake_delta",
        n_train=10,
        n_eval=10,
        rounds=3,
        seed=0,
        run_dir=tmp_path / "reports" / "loop",
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
        keep_last_snapshots=0,
    )
    assert len(report.rounds) == 3
    baseline = report.rounds[0].eval_pass_at_1  # 0.3
    for r in report.rounds:
        assert r.eval_baseline_pass_at_1 == baseline
    # Deltas
    assert abs(report.rounds[0].eval_delta_over_baseline - 0.0) < 1e-9
    assert abs(report.rounds[1].eval_delta_over_baseline - 0.3) < 1e-9
    assert abs(report.rounds[2].eval_delta_over_baseline - 0.4) < 1e-9


def test_loop_runs_exactly_two_adapter_calls_per_round(tmp_path: Path, monkeypatch):
    """The second eval pass (bank-off baseline) is gone — each round
    makes exactly one eval call and one train call."""
    _loop_cfg(tmp_path)
    adapter = _ScriptedAdapter([0.5, 0.5, 0.6, 0.6])
    monkeypatch.setitem(ADAPTERS, "fake_count", lambda: adapter)

    run_loop(
        suite="fake_count",
        n_train=10,
        n_eval=10,
        rounds=2,
        seed=0,
        run_dir=tmp_path / "reports" / "loop",
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
        keep_last_snapshots=0,
    )
    assert adapter._idx == 4  # 2 rounds × (eval + train)


def test_loop_always_records_phase_timings(tmp_path: Path, monkeypatch):
    """Per-phase timings are populated each round. With meta_every=1
    every phase including synth_metaskills fires on every round; with
    the default meta_every=3 the metaskill synth slot is absent on
    rounds 0 and 1."""
    _loop_cfg(tmp_path)
    adapter = _ScriptedAdapter([0.5, 0.5, 0.6, 0.6])
    monkeypatch.setitem(ADAPTERS, "fake_timing", lambda: adapter)

    report = run_loop(
        suite="fake_timing",
        n_train=3,
        n_eval=3,
        rounds=2,
        seed=0,
        run_dir=tmp_path / "reports" / "loop",
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
        keep_last_snapshots=0,
        meta_every=1,
    )
    for r in report.rounds:
        pt = r.phase_timings_s
        for phase in (
            "eval",
            "train",
            "critic",
            "synth_skills",
            "synth_metaskills",
            "curate",
            "snapshot",
        ):
            assert phase in pt, f"round {r.round_idx} missing phase {phase}"
            assert pt[phase] >= 0.0


def test_loop_meta_every_skips_metaskill_phase_off_cadence(
    tmp_path: Path, monkeypatch
):
    """With meta_every=3 over 2 rounds, synth_metaskills never fires."""
    _loop_cfg(tmp_path)
    adapter = _ScriptedAdapter([0.5, 0.5, 0.6, 0.6])
    monkeypatch.setitem(ADAPTERS, "fake_meta_skip", lambda: adapter)

    report = run_loop(
        suite="fake_meta_skip",
        n_train=3,
        n_eval=3,
        rounds=2,
        seed=0,
        run_dir=tmp_path / "reports" / "loop",
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
        keep_last_snapshots=0,
        meta_every=3,
    )
    for r in report.rounds:
        assert "synth_metaskills" not in r.phase_timings_s
        assert r.metaskills_synthesised == []


def test_loop_cli_parses_fallback_cache_flag_default_off():
    """CLI default is --solver-cache=off; --solver-cache turns it on.

    Training runs want fresh eval each round so the learning curve
    reflects the current bank, not cached round-0 replies for any
    task the router never picks a skill for. Inspection runs can
    opt back in with --solver-cache.
    """
    from scripts.run_skill_loop import _build_parser

    parser = _build_parser()
    # Default (no flag): off.
    args = parser.parse_args(["mbpp"])
    assert args.solver_cache is False
    # Explicit --solver-cache: on.
    args = parser.parse_args(["mbpp", "--solver-cache"])
    assert args.solver_cache is True
    # Explicit --no-solver-cache: off (redundant but should be valid).
    args = parser.parse_args(["mbpp", "--no-solver-cache"])
    assert args.solver_cache is False
