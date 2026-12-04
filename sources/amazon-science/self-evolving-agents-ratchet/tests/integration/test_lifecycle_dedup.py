# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""ConflictDetector + LifecycleCurator._deduplicate_active.

Covers the case the curator's per-skill policy can't handle on its own:
two ACTIVE skills that are near-duplicates, both scoring above the
deprecate threshold. Without dedup, both stay ACTIVE forever and the
retriever keeps picking whichever one happens to rank first. With
dedup, the lower-scoring sibling is demoted to DEPRECATED.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome, Skill, SkillStatus
from skillevo.curator.conflict import ConflictDetector, _cosine
from skillevo.curator.lifecycle import LifecycleCurator
from tests._helpers.llm import HashEmbedder
from skillevo.skill.registry import SkillRegistry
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


def _active(sid: str, name: str, desc: str, signals: list[str]) -> Skill:
    return Skill(
        id=sid,
        name=name,
        version="0.1.0",
        description=desc,
        signals_match=signals,
        status=SkillStatus.ACTIVE,
    )


def _record(
    store: CapsuleStore, sid: str, ok: int, fail: int, now: datetime
) -> None:
    for i in range(ok):
        store.record(
            skill_id=sid,
            skill_version="0.1.0",
            task_id=f"{sid}-ok-{i}",
            context={"tags": ["x"]},
            inputs={},
            result=ExecutionResult(
                outcome=Outcome.SUCCESS, execution_time_ms=1.0, validation_passed=True
            ),
        )
    for i in range(fail):
        store.record(
            skill_id=sid,
            skill_version="0.1.0",
            task_id=f"{sid}-fail-{i}",
            context={"tags": ["x"]},
            inputs={},
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error="boom",
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )


def test_dedup_demotes_lower_scorer_when_both_pass_policy(tmp_path: Path):
    """Both skills >0.3 score — policy alone keeps them; dedup picks a
    loser based on which has the lower Wilson-LB."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    a = _active("a", "mbpp generator", "writes python for mbpp", ["mbpp"])
    b = _active("b", "mbpp generator", "writes python for mbpp", ["mbpp"])
    reg.add_skill(a, persist_to_disk=False)
    reg.add_skill(b, persist_to_disk=False)

    now = datetime.now(timezone.utc)
    _record(store, "a", ok=10, fail=0, now=now)
    _record(store, "b", ok=7, fail=3, now=now)  # score ~0.39, above 0.3

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}
    assert by_id["a"].new_status == SkillStatus.ACTIVE
    assert by_id["b"].new_status == SkillStatus.DEPRECATED
    assert reg.get_skill("b").status == SkillStatus.DEPRECATED


def test_dedup_leaves_dissimilar_skills_alone(tmp_path: Path):
    """Two ACTIVE skills with no signals overlap and unrelated descriptions
    should not trip dedup."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    a = _active("mbpp_gen", "mbpp generator", "writes python for mbpp", ["mbpp"])
    b = _active(
        "swebench_patch",
        "swebench patcher",
        "constructs unified diffs for swe-bench",
        ["swebench"],
    )
    reg.add_skill(a, persist_to_disk=False)
    reg.add_skill(b, persist_to_disk=False)

    now = datetime.now(timezone.utc)
    _record(store, "mbpp_gen", ok=10, fail=0, now=now)
    _record(store, "swebench_patch", ok=10, fail=0, now=now)

    reports = LifecycleCurator(storage, reg, cfg).curate_all()
    assert all(r.new_status == SkillStatus.ACTIVE for r in reports)


def test_conflict_detector_uses_embedding_overlap(tmp_path: Path):
    """Jaccard low, embedding high → detector still flags conflict."""
    a = _active("a", "Python code writer", "Generates Python source", ["code"])
    b = _active("b", "Python source generator", "Writes Python code", ["python"])
    # Jaccard(['code'], ['python']) = 0
    cd = ConflictDetector(
        overlap_threshold=0.99, embedding_threshold=0.7, embedder=HashEmbedder()
    )
    conflicts = cd.find_skill_conflicts([a, b])
    assert len(conflicts) == 1
    assert "embedding" in conflicts[0].reason
    # sanity check: cosine should indeed be high for these two
    emb = HashEmbedder()
    assert _cosine(emb.embed(f"{a.name}. {a.description}"), emb.embed(f"{b.name}. {b.description}")) > 0.5
