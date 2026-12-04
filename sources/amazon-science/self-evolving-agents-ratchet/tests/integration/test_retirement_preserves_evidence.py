# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Retirement invariant with the contribution-score policy.

Retire when BOTH:
  * total suite tasks since the skill was added >= skill_retire_min_tasks,
  * (successes - failures) / total_tasks_since_added <= threshold.

Nothing is deleted. DEPRECATED is terminal; the skill row, its
capsules, its verdicts, and its YAML all survive the retirement.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import (
    Attribution,
    Confidence,
    ExecutionResult,
    Outcome,
    Skill,
    SkillStatus,
    Verdict,
)
from skillevo.curator.lifecycle import LifecycleCurator
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage


def _seed(tmp_path: Path, **overrides) -> Config:
    params = dict(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        skill_retire_min_tasks=20,
        skill_retire_contribution_threshold=0.0,
    )
    params.update(overrides)
    cfg = Config(**params)
    set_config(cfg)
    return cfg


def _record(
    store: CapsuleStore, *, sid: str, outcome: Outcome, task_id: str
) -> None:
    store.record(
        skill_id=sid,
        skill_version="0.1.0",
        task_id=task_id,
        context={"tags": ["x"]},
        inputs={"t": task_id},
        result=ExecutionResult(
            outcome=outcome,
            error=None if outcome == Outcome.SUCCESS else "fail",
            execution_time_ms=1.0,
            validation_passed=outcome == Outcome.SUCCESS,
        ),
    )


def _mk_skill(sid: str, *, created_at: datetime | None = None) -> Skill:
    return Skill(
        id=sid,
        name=sid,
        version="0.1.0",
        description="",
        status=SkillStatus.ACTIVE,
        created_at=created_at or datetime.now(timezone.utc),
    )


def test_net_negative_retires_with_full_evidence_preserved(tmp_path: Path):
    """Suite of 100 tasks, this skill called 20 times, succeeds 2 ×
    → contribution = -0.16 → retire. Capsules + verdicts all stay."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    base_time = datetime.now(timezone.utc) - timedelta(days=1)
    reg.add_skill(_mk_skill("doomed", created_at=base_time))
    # This skill's own history: 2 SUCCESS, 18 FAIL.
    for i in range(2):
        _record(store, sid="doomed", outcome=Outcome.SUCCESS, task_id=f"d-ok-{i}")
    for i in range(18):
        _record(store, sid="doomed", outcome=Outcome.FAIL, task_id=f"d-f-{i}")
    # 80 more tasks were attempted across the suite by other skills.
    for i in range(80):
        _record(store, sid="other", outcome=Outcome.SUCCESS, task_id=f"o-{i}")
    # Verdict so we can check evidence survives retirement.
    storage.save_verdict(
        Verdict(
            task_id="d-f-0",
            skill_id="doomed",
            round_idx=0,
            outcome=Outcome.FAIL,
            verdict_text="skill is mostly producing wrong outputs",
            attribution=Attribution.HURT,
            confidence=Confidence.HIGH,
            pattern="wrong-output",
        )
    )

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["doomed"].new_status == SkillStatus.DEPRECATED
    assert abs(by_id["doomed"].contribution_score - (-0.16)) < 1e-9
    assert by_id["doomed"].total_tasks_since_added == 100

    # Retirement does not delete.
    assert reg.get_skill("doomed") is not None
    assert len(storage.query_capsules(skill_id="doomed", limit=1000)) == 20
    assert len(storage.query_verdicts(skill_id="doomed")) == 1


def test_rare_but_neutral_retires(tmp_path: Path):
    """Called only 2 of 100 tasks, 1 success 1 failure → contribution
    0.0 → retire (break-even at default threshold=0)."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    base_time = datetime.now(timezone.utc) - timedelta(days=1)
    reg.add_skill(_mk_skill("neutral", created_at=base_time))
    _record(store, sid="neutral", outcome=Outcome.SUCCESS, task_id="n-ok")
    _record(store, sid="neutral", outcome=Outcome.FAIL, task_id="n-f")
    for i in range(98):
        _record(store, sid="other", outcome=Outcome.SUCCESS, task_id=f"o-{i}")

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["neutral"].new_status == SkillStatus.DEPRECATED
    assert abs(by_id["neutral"].contribution_score - 0.0) < 1e-9


def test_net_positive_keeps(tmp_path: Path):
    """Called 10 of 100 tasks, 6 succeed → contribution +0.02 → keep."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    base_time = datetime.now(timezone.utc) - timedelta(days=1)
    reg.add_skill(_mk_skill("winner", created_at=base_time))
    for i in range(6):
        _record(store, sid="winner", outcome=Outcome.SUCCESS, task_id=f"w-ok-{i}")
    for i in range(4):
        _record(store, sid="winner", outcome=Outcome.FAIL, task_id=f"w-f-{i}")
    for i in range(90):
        _record(store, sid="other", outcome=Outcome.SUCCESS, task_id=f"o-{i}")

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["winner"].new_status == SkillStatus.ACTIVE
    assert abs(by_id["winner"].contribution_score - 0.02) < 1e-9


def test_grace_period_keeps_fresh_skill(tmp_path: Path):
    """Fewer than skill_retire_min_tasks opportunities since skill was
    added → KEEP regardless of the raw ratio."""
    cfg = _seed(tmp_path, skill_retire_min_tasks=20)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    base_time = datetime.now(timezone.utc) - timedelta(seconds=1)
    reg.add_skill(_mk_skill("fresh", created_at=base_time))
    # 0 successes, 5 failures — ratio -1, but only 5 tasks in the suite
    # since the skill was added → under the grace gate → KEEP.
    for i in range(5):
        _record(store, sid="fresh", outcome=Outcome.FAIL, task_id=f"f-{i}")

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["fresh"].new_status == SkillStatus.ACTIVE


def test_deprecated_stays_deprecated(tmp_path: Path):
    """DEPRECATED is terminal; more evidence after retirement doesn't
    archive or delete it."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    reg.add_skill(
        Skill(
            id="stays_deprecated",
            name="stays_deprecated",
            version="0.1.0",
            description="",
            status=SkillStatus.DEPRECATED,
            created_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    for i in range(50):
        _record(
            store, sid="stays_deprecated", outcome=Outcome.FAIL, task_id=f"x-{i}"
        )

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["stays_deprecated"].new_status == SkillStatus.DEPRECATED
    assert reg.get_skill("stays_deprecated") is not None
