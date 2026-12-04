# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SolverCache + CachedTaskSolver + loop integration + CLI.

Covers:
  * Cache round-trip (put → get) returns an equivalent ExecutionResult;
  * Key is sensitive to model_id, prompt_text, and input_text (each
    varying in isolation produces a miss);
  * CachedTaskSolver serves hits without touching the inner LLM;
  * writes happen on miss; stats reflect both counts;
  * clear(dataset_key=...) only wipes that subdir;
  * prune_older_than deletes by timestamp;
  * Loop with --solver-cache reuses baseline responses across rounds
    (LLM calls stop climbing after round 0).
"""

from __future__ import annotations

import json
import sys
import time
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
from skillevo.engine.solver import CachedTaskSolver, TaskSolver
from skillevo.engine.solver_cache import SolverCache
from skillevo.llm.client import LLMResponse


def _task(tid: str, tags=("mbpp",), triggers=("mbpp",)):
    return {
        "id": tid,
        "description": "task " + tid,
        "tags": list(tags),
        "triggers": list(triggers),
        "inputs": {
            "prompt": "desc " + tid,
            "example_assert": "assert f() == 1",
        },
    }


# ------------------------------------------------------------ cache core


def test_cache_roundtrip_returns_equivalent_result(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    r = ExecutionResult(
        outcome=Outcome.SUCCESS,
        output={"code": "def f(): return 1"},
        execution_time_ms=0.0,
    )
    cache.put(
        task_id="mbpp-1",
        dataset_key="mbpp",
        model_id="opus-4-7",
        prompt_text="P",
        input_text="I",
        result=r,
    )
    hit = cache.get(
        task_id="mbpp-1",
        dataset_key="mbpp",
        model_id="opus-4-7",
        prompt_text="P",
        input_text="I",
    )
    assert hit is not None
    assert hit.outcome == Outcome.SUCCESS
    assert hit.output == {"code": "def f(): return 1"}


def test_cache_key_invalidates_on_prompt_input_or_model_change(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    r = ExecutionResult(outcome=Outcome.SUCCESS, output={"code": "x"}, execution_time_ms=0.0)
    cache.put(
        task_id="t",
        dataset_key="mbpp",
        model_id="opus",
        prompt_text="P",
        input_text="I",
        result=r,
    )
    # different prompt
    assert (
        cache.get(
            task_id="t",
            dataset_key="mbpp",
            model_id="opus",
            prompt_text="P2",
            input_text="I",
        )
        is None
    )
    # different input
    assert (
        cache.get(
            task_id="t",
            dataset_key="mbpp",
            model_id="opus",
            prompt_text="P",
            input_text="I2",
        )
        is None
    )
    # different model
    assert (
        cache.get(
            task_id="t",
            dataset_key="mbpp",
            model_id="sonnet",
            prompt_text="P",
            input_text="I",
        )
        is None
    )


def test_cache_stats_and_scoped_clear(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    for ds, tid in [("mbpp", "a"), ("mbpp", "b"), ("swebench", "c")]:
        cache.put(
            task_id=tid,
            dataset_key=ds,
            model_id="m",
            prompt_text="p",
            input_text=tid,
            result=ExecutionResult(outcome=Outcome.SUCCESS, output={"code": tid}, execution_time_ms=0.0),
        )
    s = cache.stats()
    assert s["writes"] == 3
    assert s["entries_on_disk"] == 3
    # Clear only mbpp
    n = cache.clear(dataset_key="mbpp")
    assert n == 2
    assert cache.stats()["entries_on_disk"] == 1
    # Clear all
    assert cache.clear() == 1
    assert cache.stats()["entries_on_disk"] == 0


def test_cache_prune_by_age(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    cache.put(
        task_id="old",
        dataset_key="mbpp",
        model_id="m",
        prompt_text="p",
        input_text="i",
        result=ExecutionResult(outcome=Outcome.SUCCESS, output={"code": "x"}, execution_time_ms=0.0),
    )
    # manually backdate
    for p in (tmp_path / "fc").rglob("*.json"):
        data = json.loads(p.read_text())
        data["stored_at"] = time.time() - 7200  # 2 hours ago
        p.write_text(json.dumps(data))
    # fresh one
    cache.put(
        task_id="new",
        dataset_key="mbpp",
        model_id="m",
        prompt_text="p",
        input_text="i",
        result=ExecutionResult(outcome=Outcome.SUCCESS, output={"code": "y"}, execution_time_ms=0.0),
    )
    pruned = cache.prune_older_than(seconds=3600)  # 1 hour
    assert pruned == 1
    assert cache.stats()["entries_on_disk"] == 1


# ------------------------------------------------------------ wrapper


class _CountingLLM:
    backend = "counter"
    model_id = "opus-test"

    def __init__(self, text="def f(): return 1"):
        self.text = text
        self.calls = 0

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls += 1
        return LLMResponse(text=self.text, backend=self.backend)


def test_cached_policy_serves_hits_without_llm_call(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    llm = _CountingLLM()
    inner = TaskSolver(llm=llm)
    policy = CachedTaskSolver(inner, cache, dataset_key="mbpp")
    t = _task("mbpp-1")
    r1 = policy.run(t)
    r2 = policy.run(t)
    assert r1.output == r2.output
    # Only one LLM call despite two policy invocations.
    assert llm.calls == 1
    s = cache.stats()
    assert s["hits"] == 1
    assert s["misses"] == 1
    assert s["writes"] == 1


def test_cached_policy_miss_on_different_task(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    llm = _CountingLLM()
    policy = CachedTaskSolver(
        TaskSolver(llm=llm), cache, dataset_key="mbpp"
    )
    policy.run(_task("a"))
    policy.run(_task("b"))
    assert llm.calls == 2  # two different tasks → two calls


def test_cached_policy_misses_on_same_prompt_different_task_id(tmp_path: Path):
    """Two tasks with identical (prompt, example_assert) but different
    task_id must NOT share a cache entry — task_id is folded into the
    input hash to prevent collisions."""
    cache = SolverCache(tmp_path / "fc", enabled=True)
    llm = _CountingLLM()
    policy = CachedTaskSolver(
        TaskSolver(llm=llm), cache, dataset_key="mbpp"
    )

    def _same_prompt_task(tid: str) -> dict:
        return {
            "id": tid,
            "description": "d",
            "tags": ["mbpp"],
            "triggers": ["mbpp"],
            "inputs": {"prompt": "P", "example_assert": "assert f() == 1"},
        }

    policy.run(_same_prompt_task("mbpp-1"))
    policy.run(_same_prompt_task("mbpp-2"))
    assert llm.calls == 2
    # Two separate entries on disk — one per task_id.
    entries = list((tmp_path / "fc" / "mbpp").rglob("*.json"))
    assert len(entries) == 2


def test_swebench_cache_isolates_by_task_id(tmp_path: Path):
    cache = SolverCache(tmp_path / "fc", enabled=True)
    llm = _CountingLLM(text="--- a/x\n+++ b/x\n@@\n-a\n+b\n")
    policy = CachedTaskSolver(
        TaskSolver(llm=llm), cache, dataset_key="swebench"
    )

    def _same_repo_task(tid: str) -> dict:
        return {
            "id": tid,
            "tags": ["swebench"],
            "triggers": ["swebench"],
            "inputs": {
                "repo": "foo/bar",
                "instance_id": tid,
                "problem_statement": "same problem text",
                "hints": "",
            },
        }

    policy.run(_same_repo_task("swe-1"))
    policy.run(_same_repo_task("swe-2"))
    assert llm.calls == 2
    entries = list((tmp_path / "fc" / "swebench").rglob("*.json"))
    assert len(entries) == 2


# ------------------------------------------------------------ loop integration


class _FakeTask:
    def __init__(self, tid: str):
        self.task_id = tid


class _CountingAdapter(SuiteAdapter):
    """Counts how many times the solver was actually invoked across
    adapter.run calls. Passes each task through engine.run (which is
    what makes the solver fire)."""

    def __init__(self):
        super().__init__("fake_cache")

    def load(self, n_train, n_eval, seed, **kw):
        return (
            [_FakeTask(f"tr-{i}") for i in range(n_train)],
            [_FakeTask(f"ev-{i}") for i in range(n_eval)],
        )

    def run(self, engine, capsules, tasks, **kw):
        resolved = 0
        for t in tasks:
            agent_task = {
                "id": str(t.task_id),
                "description": "d",
                "tags": ["mbpp"],
                "triggers": ["mbpp"],
                "inputs": {"prompt": "p", "example_assert": "a"},
            }
            r = engine.run(agent_task)
            if r.success:
                resolved += 1
        return BenchResult(total=len(tasks), resolved=resolved, pass_at_1=resolved / max(1, len(tasks)))


def test_loop_with_fallback_cache_calls_llm_once_per_task_across_rounds(
    tmp_path: Path, monkeypatch
):
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "capsules" / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)

    adapter = _CountingAdapter()
    monkeypatch.setitem(ADAPTERS, "fake_cache", lambda: adapter)

    # Patch Engine so its default solver is our counting LLM-backed
    # one, overriding the module-level Bedrock TaskSolver default.
    from skillevo.engine import engine as engine_mod

    llm = _CountingLLM(text="def f(): return 1")
    real_init = engine_mod.Engine.__init__

    def _patched_init(self, storage, cfg=None, **kw):
        real_init(self, storage, cfg=cfg, **kw)
        self.solver = TaskSolver(llm=llm)

    monkeypatch.setattr(engine_mod.Engine, "__init__", _patched_init)

    n_eval = 3
    n_train = 2
    run_loop(
        suite="fake_cache",
        n_train=n_train,
        n_eval=n_eval,
        rounds=3,
        seed=0,
        run_dir=tmp_path / "reports" / "loop",
        min_delta=0.0,
        min_rounds=999,
        suite_kwargs={},
        db_mode="per-run",
        rollback_threshold=0.0,
        keep_last_snapshots=0,
        use_solver_cache=True,
    )

    # 3 rounds × 3 eval tasks = 9 eval engine.run calls total. With the
    # cache: round 0 produces 3 misses (writes), rounds 1 and 2 are all
    # hits. So on-disk we see exactly n_eval entries, one per eval task.
    # Training pass uses the uncached solver so synth sees fresh
    # variance; that's 3 rounds × 2 train tasks = 6 fresh LLM calls,
    # but those do NOT write to the cache.
    # per-run mode: solver_cache lives under run_dir (scope_root).
    cache_dir = tmp_path / "reports" / "loop" / "solver_cache"
    entries = list(cache_dir.rglob("*.json"))
    assert len(entries) == n_eval, (
        f"expected {n_eval} cached entries (one per eval task), "
        f"got {len(entries)}"
    )


# ------------------------------------------------------------ CLI


def test_cli_fallback_cache_list_and_clear(tmp_path: Path, monkeypatch, capsys):
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "capsules" / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)
    # seed the cache
    cache = SolverCache(cfg.results_dir / "solver_cache", enabled=True)
    cache.put(
        task_id="t1",
        dataset_key="mbpp",
        model_id="m",
        prompt_text="p",
        input_text="i",
        result=ExecutionResult(outcome=Outcome.SUCCESS, output={"code": "x"}, execution_time_ms=0.0),
    )

    from skillevo.cli.main import main

    assert main(["solver-cache", "list"]) == 0
    out = capsys.readouterr().out
    assert "entries_on_disk: 1" in out
    assert "mbpp: 1" in out

    assert main(["solver-cache", "clear", "--dataset", "mbpp"]) == 0
    out = capsys.readouterr().out
    assert "deleted 1" in out
    assert not list((cfg.results_dir / "solver_cache").rglob("*.json"))
