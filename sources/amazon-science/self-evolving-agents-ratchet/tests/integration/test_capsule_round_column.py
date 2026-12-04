# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""capsules.round_idx promoted from JSON blob to a real column.

Two things to lock in:
  * Inserts fill the column from ``Capsule.metadata['round_idx']``.
  * ``query_capsules(round_idx=N)`` returns only that round's rows.
"""

from __future__ import annotations

from pathlib import Path

from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.storage.sqlite_store import SQLiteStorage


def _seed(tmp_path: Path) -> Config:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        results_dir=tmp_path / "results",
    )
    set_config(cfg)
    return cfg


def _record(store: CapsuleStore, *, sid: str, round_idx: int, task_id: str) -> None:
    store.record(
        skill_id=sid,
        skill_version="0.1.0",
        task_id=task_id,
        context={"tags": ["mbpp"]},
        inputs={},
        result=ExecutionResult(
            outcome=Outcome.SUCCESS, execution_time_ms=0.0, validation_passed=True
        ),
        metadata={"round_idx": round_idx},
    )


def test_round_idx_column_filters_by_round(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    store = CapsuleStore(storage)

    _record(store, sid="a", round_idx=0, task_id="r0-a")
    _record(store, sid="a", round_idx=0, task_id="r0-b")
    _record(store, sid="a", round_idx=1, task_id="r1-a")
    _record(store, sid="b", round_idx=1, task_id="r1-b")
    _record(store, sid="c", round_idx=2, task_id="r2-a")

    r0 = storage.query_capsules(round_idx=0, limit=10)
    r1 = storage.query_capsules(round_idx=1, limit=10)
    r2 = storage.query_capsules(round_idx=2, limit=10)
    assert sorted(c.task_id for c in r0) == ["r0-a", "r0-b"]
    assert sorted(c.task_id for c in r1) == ["r1-a", "r1-b"]
    assert sorted(c.task_id for c in r2) == ["r2-a"]


def test_round_idx_column_is_promoted_from_metadata(tmp_path: Path):
    """Writing a capsule with metadata.round_idx=3 must surface in the
    row's round_idx column — checked via a direct SQL query."""
    import sqlite3

    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    store = CapsuleStore(storage)
    _record(store, sid="x", round_idx=3, task_id="t")

    conn = sqlite3.connect(str(cfg.db_path))
    try:
        rows = conn.execute(
            "SELECT round_idx FROM capsules WHERE skill_id='x'"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [(3,)]


def test_round_idx_default_when_metadata_missing(tmp_path: Path):
    """Capsules without a round_idx metadata key default to -1 so the
    column is never NULL."""
    import sqlite3

    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    store = CapsuleStore(storage)
    store.record(
        skill_id="y",
        skill_version="0.1.0",
        task_id="t",
        context={},
        inputs={},
        result=ExecutionResult(
            outcome=Outcome.SUCCESS, execution_time_ms=0.0, validation_passed=True
        ),
        # no metadata → round_idx defaults to -1.
    )

    conn = sqlite3.connect(str(cfg.db_path))
    try:
        rows = conn.execute(
            "SELECT round_idx FROM capsules WHERE skill_id='y'"
        ).fetchall()
    finally:
        conn.close()
    assert rows == [(-1,)]
