# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""load_mbpp_dataset hits the single `test` split on evalplus/mbppplus.

MBPP+ only publishes a `test` split (378 rows); the loader no longer
takes split / plus kwargs. HF is mocked so these run hermetically.
"""

from __future__ import annotations

import sys
import types


def _mock_hf(monkeypatch, rows: list[dict]):
    """Mock datasets.load_dataset so the loader doesn't hit HF."""
    mock_module = types.ModuleType("datasets")

    def _load(name, split):  # noqa: ARG001
        assert split == "test"
        return rows

    mock_module.load_dataset = _load
    monkeypatch.setitem(sys.modules, "datasets", mock_module)


def _mk_row(tid: int) -> dict:
    return {
        "task_id": tid,
        "text": f"prompt {tid}",
        "test": f"assert f({tid}) == {tid}\n",
        "canonical_solution": "def f(x): return x",
    }


def test_loads_test_split_directly(monkeypatch):
    _mock_hf(monkeypatch, [_mk_row(i) for i in range(378)])
    from skillevo.evaluator.datasets.mbpp import load_mbpp_dataset

    tasks = load_mbpp_dataset()
    assert len(tasks) == 378
    assert {t.task_id for t in tasks} == {str(i) for i in range(378)}


def test_dedupes_duplicate_task_ids(monkeypatch):
    """If the upstream split ever has duplicates, de-dup by task_id so
    slicing stays predictable."""
    _mock_hf(
        monkeypatch,
        [_mk_row(1), _mk_row(2), _mk_row(1), _mk_row(3)],
    )
    from skillevo.evaluator.datasets.mbpp import load_mbpp_dataset

    tasks = load_mbpp_dataset()
    assert [t.task_id for t in tasks] == ["1", "2", "3"]
