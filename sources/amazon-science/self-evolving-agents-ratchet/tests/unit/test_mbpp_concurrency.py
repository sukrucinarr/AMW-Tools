# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MBPPRunner's parallel per-task dispatch.

Pins:
  * concurrency=1 uses the sequential path (legacy behaviour);
  * concurrency>1 uses the thread pool, preserves input order in
    per_task, writes capsules for every task, scores the same
    resolved count as the sequential path;
  * a thread raising doesn't kill the whole batch — that task lands
    as a FAIL record and the rest finish.

Uses an agent_applier so no real LLM is involved; the mocks exercise
only the runner's fan-out/fan-in logic.
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock

import pytest

from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.evaluator.datasets.mbpp import MBPPRunner, MBPPTask
from skillevo.storage.sqlite_store import SQLiteStorage


@pytest.fixture
def storage(tmp_path: Path):
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)
    return SQLiteStorage(cfg.db_path)


def _mk(tid: str) -> MBPPTask:
    return MBPPTask(
        task_id=tid,
        prompt="Return the sum of two numbers.",
        test_list=["assert add(1, 2) == 3", "assert add(-1, 1) == 0"],
        reference_code="def add(a, b):\n    return a + b\n",
    )


def _correct_applier(_task: MBPPTask) -> str:
    return "def add(a, b):\n    return a + b\n"


def test_concurrency_1_uses_sequential_path(storage):
    """concurrency=1 short-circuits to the sequential loop — behaviour
    identical to the original implementation."""
    tasks = [_mk(str(i)) for i in range(5)]
    runner = MBPPRunner(
        engine=mock.Mock(),
        capsules=CapsuleStore(storage),
        concurrency=1,
    )
    result = runner.run(tasks, agent_applier=_correct_applier)
    assert result.total == 5
    assert result.resolved == 5
    # per_task order matches input order.
    assert [r["task_id"] for r in result.per_task] == [str(i) for i in range(5)]


def test_concurrency_n_preserves_order_and_resolves_all(storage):
    """With 8 threads and 20 correct tasks, all pass and per_task order
    still matches input order (the runner reassembles by index after
    as_completed returns results in arbitrary order)."""
    tasks = [_mk(str(i)) for i in range(20)]
    runner = MBPPRunner(
        engine=mock.Mock(),
        capsules=CapsuleStore(storage),
        concurrency=8,
    )
    result = runner.run(tasks, agent_applier=_correct_applier)
    assert result.total == 20
    assert result.resolved == 20
    assert [r["task_id"] for r in result.per_task] == [str(i) for i in range(20)]
    # Every task wrote a capsule.
    capsules = storage.query_capsules(limit=100)
    assert len(capsules) == 20


def test_parallel_survives_one_thread_crash(storage):
    """If the applier raises on one task, the runner records a failure
    for that task and the other 4 tasks still complete."""
    tasks = [_mk(str(i)) for i in range(5)]

    def _flaky(task):
        if task.task_id == "2":
            raise RuntimeError("boom")
        return "def add(a, b):\n    return a + b\n"

    runner = MBPPRunner(
        engine=mock.Mock(),
        capsules=CapsuleStore(storage),
        concurrency=4,
    )
    result = runner.run(tasks, agent_applier=_flaky)
    assert result.total == 5
    # 4 tasks passed (correct applier), 1 failed (the raise).
    assert result.resolved == 4
    # The failed task is recorded as not-passed in per_task.
    by_id = {r["task_id"]: r for r in result.per_task}
    assert by_id["2"]["passed"] is False


def test_concurrency_default_is_8(storage):
    """Sanity: the default is parallel, not sequential. The default
    matters because the loop uses it without an explicit flag."""
    r = MBPPRunner(engine=mock.Mock(), capsules=CapsuleStore(storage))
    assert r.concurrency == 8


def test_concurrency_zero_or_negative_coerces_to_1(storage):
    r = MBPPRunner(engine=mock.Mock(), capsules=CapsuleStore(storage), concurrency=0)
    assert r.concurrency == 1
    r = MBPPRunner(engine=mock.Mock(), capsules=CapsuleStore(storage), concurrency=-5)
    assert r.concurrency == 1
