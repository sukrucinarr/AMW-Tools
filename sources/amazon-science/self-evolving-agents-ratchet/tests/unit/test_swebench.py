# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the SWE-Bench integration.

The real dataset load, git clone, and Docker harness are all mocked out so
these tests are hermetic (no network, no Docker, no HuggingFace).
"""

from __future__ import annotations

from pathlib import Path
from unittest import mock


from skillevo.capsule.store import CapsuleStore
from skillevo.evaluator.datasets.swebench import (
    SWEBenchRunner,
    SWEBenchTask,
    _maybe_json,
    select_tasks,
)


def _mk(repo: str, i: int) -> SWEBenchTask:
    return SWEBenchTask(
        instance_id=f"{repo.replace('/', '__')}-{i}",
        repo=repo,
        base_commit="abc123",
        problem_statement=f"fix issue {i} in {repo}",
        fail_to_pass=[f"tests/test_{i}.py::test_it"],
    )


def test_maybe_json_handles_all_shapes():
    assert _maybe_json('["a","b"]') == ["a", "b"]
    assert _maybe_json(["x"]) == ["x"]
    assert _maybe_json("not-json") == []
    assert _maybe_json(None) == []


def test_select_tasks_round_robin_across_repos():
    tasks = (
        [_mk("django/django", i) for i in range(6)]
        + [_mk("sympy/sympy", i) for i in range(4)]
        + [_mk("astropy/astropy", i) for i in range(2)]
    )
    picked = select_tasks(tasks, n=6, seed=1)
    repos = [t.repo for t in picked]
    # With 3 repos and n=6, every repo should contribute at least once.
    assert set(repos) == {"django/django", "sympy/sympy", "astropy/astropy"}


def test_select_tasks_deterministic():
    tasks = [_mk("django/django", i) for i in range(20)]
    a = [t.instance_id for t in select_tasks(tasks, n=5, seed=7)]
    b = [t.instance_id for t in select_tasks(tasks, n=5, seed=7)]
    assert a == b


def test_swebench_task_to_agent_task_shape():
    t = _mk("django/django", 0)
    d = t.to_agent_task()
    assert d["id"] == t.instance_id
    assert "swebench" in d["triggers"]
    assert d["inputs"]["repo"] == "django/django"


def test_runner_on_empty_task_list_returns_zero(tmp_path: Path, storage):
    engine = mock.Mock()
    runner = SWEBenchRunner(
        engine=engine,
        capsules=CapsuleStore(storage),
        work_dir=tmp_path,
    )
    result = runner.run([])
    assert result.total == 0
    assert result.resolved == 0
    assert result.pass_at_1 == 0.0
    assert storage.query_capsules(limit=10) == []
