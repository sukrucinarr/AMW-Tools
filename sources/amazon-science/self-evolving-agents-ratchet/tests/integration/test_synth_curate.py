# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""End-to-end: failing capsules → synthesizer → curator.

Synthesizer ships skills ACTIVE directly (no CANDIDATE staging). The
curator retires them via the contribution-score policy.
"""

from __future__ import annotations

from pathlib import Path

from skillevo.capsule.query import CapsuleQuery
from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome, SkillStatus
from skillevo.curator.lifecycle import LifecycleCurator
from skillevo.llm.client import LLMResponse
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.skill_synth import Synthesizer


class _CannedLLM:
    """Deterministic LLM that always returns the same valid-YAML skill."""

    backend = "canned"

    def __init__(self, skill_id: str = "synth_demo"):
        self.skill_id = skill_id

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        text = (
            f"id: {self.skill_id}\n"
            f"name: {self.skill_id}\n"
            f"version: 0.1.0\n"
            f"description: canned for the integration test\n"
            f"intent: canned guidance fixture\n"
            f"signals_match: [canned]\n"
            f"status: active\n"
            f"guidance:\n"
            f"  applies_when: canned fixture tasks\n"
            f"  key_insight: test stub\n"
        )
        return LLMResponse(text=text, backend=self.backend)


def _seed(tmp_path: Path) -> Config:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        skill_dup_similarity_threshold=1.01,
    )
    set_config(cfg)
    return cfg


def _record_failures(
    store: CapsuleStore, skill_id: str, n: int, error: str
) -> None:
    for i in range(n):
        store.record(
            skill_id=skill_id,
            skill_version="1.0.0",
            task_id=f"task-{i}",
            context={"tags": ["demo"]},
            inputs={"i": i},
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error=error,
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )


def test_synth_creates_active_skill_directly(tmp_path: Path):
    """Synthesizer ships ACTIVE — no CANDIDATE staging step."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    registry = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    _record_failures(store, "legacy_skill", n=5, error="ValueError: bad input")

    report = Synthesizer(
        registry, CapsuleQuery(storage), llm=_CannedLLM("synth_demo")
    ).run()
    assert len(report.created) == 1
    created_id = report.created[0]
    assert registry.get_skill(created_id).status == SkillStatus.ACTIVE


def test_synth_survives_empty_guidance_from_llm(tmp_path: Path):
    """A YAML skill with empty guidance is rejected and the cluster is
    memorised as skipped so the loop doesn't retry the same cluster."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    registry = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    class _EmptyGuidanceLLM:
        backend = "empty"

        def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
            text = (
                "id: no_guidance\n"
                "name: no_guidance\n"
                "version: 0.1.0\n"
                "description: missing the whole guidance block\n"
                "status: active\n"
            )
            return LLMResponse(text=text, backend=self.backend)

    _record_failures(store, "legacy", n=5, error="ValueError: bad")

    report = Synthesizer(
        registry, CapsuleQuery(storage), llm=_EmptyGuidanceLLM()
    ).run()

    assert report.created == []
    assert len(report.skipped) == 1
    assert registry.list_skills() == []


def test_synth_skips_clusters_below_min_size(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    registry = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    _record_failures(store, "lonely_skill", n=1, error="TypeError")

    report = Synthesizer(
        registry, CapsuleQuery(storage), llm=_CannedLLM(), min_cluster_size=3
    ).run()
    assert report.created == []


def test_curator_keeps_fresh_skill_without_streak(tmp_path: Path):
    """A freshly-added ACTIVE skill with no evidence stays ACTIVE."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    registry = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)  # noqa: F841 — keeps helper import consistent

    from skillevo.core.types import Skill

    skill = Skill(
        id="fresh",
        name="fresh",
        version="0.1.0",
        description="",
        status=SkillStatus.ACTIVE,
    )
    registry.add_skill(skill, persist_to_disk=False)

    reports = LifecycleCurator(storage, registry, cfg).curate_all()
    fresh = next(r for r in reports if r.skill_id == "fresh")
    assert fresh.new_status == SkillStatus.ACTIVE


def test_curator_skips_do_not_retire_skill_with_terrible_stats(tmp_path: Path):
    """Locked skills bypass the contribution-score policy regardless of stats.

    The audit still gets a report with live stats so a human can decide
    whether to unlock. This exercises the customer-bank scenario where
    a skill is required for compliance and must not be auto-retired.
    """
    cfg = _seed(tmp_path)
    # Tighten the grace period so 5 failure capsules are enough.
    cfg.skill_retire_min_tasks = 3
    cfg.skill_retire_contribution_threshold = -0.1
    storage = SQLiteStorage(cfg.db_path)
    registry = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    from skillevo.core.types import Skill

    locked = Skill(
        id="locked", name="locked", version="0.1.0", description="",
        status=SkillStatus.ACTIVE, do_not_retire=True,
    )
    normal = Skill(
        id="normal", name="normal", version="0.1.0", description="",
        status=SkillStatus.ACTIVE, do_not_retire=False,
    )
    registry.add_skill(locked, persist_to_disk=False)
    registry.add_skill(normal, persist_to_disk=False)
    _record_failures(store, "locked", n=5, error="ValueError: no")
    _record_failures(store, "normal", n=5, error="ValueError: no")

    reports = LifecycleCurator(storage, registry, cfg).curate_all()
    by_id = {r.skill_id: r for r in reports}

    assert by_id["locked"].new_status == SkillStatus.ACTIVE  # exempt
    assert by_id["normal"].new_status == SkillStatus.DEPRECATED  # retired
    # Locked-skill report still surfaces the contribution score.
    assert by_id["locked"].contribution_score < 0


def test_stats_aggregator_on_empty_skill_returns_zero(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    from skillevo.aggregator.stats import StatsAggregator

    agg = StatsAggregator(storage, cfg)
    stats = agg.recompute_for_skill("ghost")
    assert stats.skill_id == "ghost"
    assert stats.total_applications == 0
    assert stats.score == 0.0
