# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Skill/meta-skill bank invariants from the reframe spec.

Locks in:
  * Synthesizer re-asks the LLM when the skill YAML exceeds
    ``skill_max_chars``, up to ``skill_synth_max_retries``.
  * When the bank is full, a new skill evicts the lowest-scoring
    ACTIVE skill (marked DEPRECATED, row + evidence retained).
  * MetaSynthesizer enforces a single ACTIVE meta-skill: a new one
    retires the previous active; neither is deleted.
"""

from __future__ import annotations

from pathlib import Path

from skillevo.capsule.query import CapsuleQuery
from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import (
    Attribution,
    Confidence,
    ExecutionResult,
    MetaSkill,
    Outcome,
    Skill,
    SkillStatus,
    Verdict,
)
from skillevo.llm.client import LLMResponse
from skillevo.metaskill.registry import MetaSkillRegistry
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.metaskill_synth import MetaSynthesizer
from skillevo.synthesizer.skill_synth import Synthesizer


def _seed(tmp_path: Path, **overrides) -> Config:
    params = dict(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        # Disable dup gate unless a test explicitly overrides — most
        # canned LLMs here emit near-identical YAMLs which would
        # otherwise trip the similarity check under HashEmbedder.
        skill_dup_similarity_threshold=1.01,
    )
    params.update(overrides)
    cfg = Config(**params)
    set_config(cfg)
    return cfg


def _fail_capsules(store: CapsuleStore, sid: str, n: int) -> None:
    for i in range(n):
        store.record(
            skill_id=sid,
            skill_version="1.0.0",
            task_id=f"{sid}-t{i}",
            context={"tags": ["x"]},
            inputs={"prompt": f"problem {i}"},
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error="ValueError: bad input",
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )


# ------------------------- char-limit retries -------------------------


class _OversizeThenValidLLM:
    """First N calls return an oversize YAML; call N+1 returns a valid
    short one. Lets us assert Synthesizer retries until under budget."""

    backend = "canned"

    def __init__(self, oversize_for: int = 2):
        self.calls = 0
        self.oversize_for = oversize_for

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls += 1
        if self.calls <= self.oversize_for:
            filler = "x " * 2000  # >>> 1000 chars
            text = (
                f"id: synth_big_{self.calls}\n"
                f"name: synth_big_{self.calls}\n"
                f"version: 0.1.0\n"
                f"description: padded to exceed budget {filler}\n"
                f"signals_match: [canned]\n"
                f"status: active\n"
                f"guidance:\n"
                f"  applies_when: canned\n"
                f"  key_insight: {filler}\n"
            )
        else:
            text = (
                "id: synth_fit\n"
                "name: synth_fit\n"
                "version: 0.1.0\n"
                "description: short\n"
                "signals_match: [fit]\n"
                "status: active\n"
                "guidance:\n"
                "  applies_when: fit\n"
                "  key_insight: terse\n"
            )
        return LLMResponse(text=text, backend=self.backend)


def test_synth_retries_when_yaml_over_budget(tmp_path: Path):
    cfg = _seed(tmp_path, skill_max_chars=1000, skill_synth_max_retries=5)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    _fail_capsules(store, "legacy", n=5)

    llm = _OversizeThenValidLLM(oversize_for=2)
    report = Synthesizer(reg, CapsuleQuery(storage), llm=llm, cfg=cfg).run()
    assert report.created == ["synth_fit"]
    assert llm.calls == 3  # 2 oversize + 1 valid


def test_synth_gives_up_after_max_retries(tmp_path: Path):
    cfg = _seed(tmp_path, skill_max_chars=1000, skill_synth_max_retries=3)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    _fail_capsules(store, "legacy", n=5)

    # Always oversize.
    llm = _OversizeThenValidLLM(oversize_for=999)
    report = Synthesizer(reg, CapsuleQuery(storage), llm=llm, cfg=cfg).run()
    assert report.created == []
    assert len(report.skipped) == 1
    assert llm.calls == 3  # exactly cfg.skill_synth_max_retries


# ---------------------- bank cap + eviction --------------------------


class _CountingLLM:
    """Valid short YAML, new id every call."""

    backend = "counting"

    def __init__(self):
        self.calls = 0

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls += 1
        text = (
            f"id: new_skill_{self.calls}\n"
            f"name: new_skill_{self.calls}\n"
            f"version: 0.1.0\n"
            f"description: short\n"
            f"signals_match: [shape]\n"
            f"status: active\n"
            f"guidance:\n"
            f"  applies_when: shape tasks\n"
            f"  key_insight: terse\n"
        )
        return LLMResponse(text=text, backend=self.backend)


def test_synth_evicts_lowest_scorer_when_bank_full(tmp_path: Path):
    cfg = _seed(tmp_path, skill_bank_max=2)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    # Seed two ACTIVE skills with different scores.
    for sid, ok, fail in (("a_high", 9, 1), ("b_low", 1, 9)):
        reg.add_skill(
            Skill(id=sid, name=sid, version="0.1.0", description="",
                  status=SkillStatus.ACTIVE)
        )
        for _ in range(ok):
            store.record(
                skill_id=sid,
                skill_version="0.1.0",
                task_id=f"{sid}-ok",
                context={},
                inputs={},
                result=ExecutionResult(
                    outcome=Outcome.SUCCESS, execution_time_ms=0.0,
                    validation_passed=True,
                ),
            )
        for _ in range(fail):
            store.record(
                skill_id=sid,
                skill_version="0.1.0",
                task_id=f"{sid}-f",
                context={},
                inputs={},
                result=ExecutionResult(
                    outcome=Outcome.FAIL, error="e", execution_time_ms=0.0,
                    validation_passed=False,
                ),
            )
    from skillevo.aggregator.stats import StatsAggregator
    agg = StatsAggregator(storage, cfg)
    agg.recompute_for_skill("a_high")
    agg.recompute_for_skill("b_low")

    # A single novel failure cluster to drive exactly one synth.
    _fail_capsules(store, "legacy", n=5)

    report = Synthesizer(
        reg,
        CapsuleQuery(storage),
        llm=_CountingLLM(),
        cfg=cfg,
        max_skills_per_round=1,
    ).run()

    assert len(report.created) == 1
    assert report.evicted == ["b_low"], report.evicted
    # Bank is back at capacity; a_high kept, b_low evicted.
    active_ids = {s.id for s in reg.list_skills(SkillStatus.ACTIVE)}
    assert len(active_ids) == 2
    assert "a_high" in active_ids
    # Evicted skill is still in the DB with its evidence log.
    assert reg.get_skill("b_low").status == SkillStatus.DEPRECATED
    caps = storage.query_capsules(skill_id="b_low", limit=100)
    assert len(caps) == 10


def test_bank_cap_prefers_policy_retire_over_wilson_eviction(tmp_path: Path):
    """Bank-cap eviction's 2-pass priority:

      Pass 1: evict a skill the Curator's contribution-score policy
              would ALREADY retire (past grace period + below the
              threshold). This is the "consistency fix" — without
              it, cap eviction could sideways-kill skills the
              policy said to keep, or vice versa.
      Pass 2: if every skill passes the policy, fall back to
              contribution-score-worst.

    Setup: bank cap = 2, with one skill that is clearly policy-
    retirable (lots of attempts, very negative contribution) and
    one that is marginal but inside the grace period. The retirable
    one must be evicted by pass 1, regardless of any Wilson-LB tie.
    """
    cfg = _seed(
        tmp_path,
        skill_bank_max=2,
        skill_retire_min_tasks=20,
        skill_retire_contribution_threshold=-0.10,
    )
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    # "past_grace_bad": 30 attempts, 2s/28f → contribution = -0.87.
    # Past min_tasks=20, below threshold=-0.10 → policy would retire.
    reg.add_skill(
        Skill(id="past_grace_bad", name="past_grace_bad", version="0.1.0",
              description="", status=SkillStatus.ACTIVE)
    )
    for _ in range(2):
        store.record(
            skill_id="past_grace_bad", skill_version="0.1.0",
            task_id="pgb-ok", context={}, inputs={},
            result=ExecutionResult(outcome=Outcome.SUCCESS,
                                   execution_time_ms=0.0,
                                   validation_passed=True),
        )
    for _ in range(28):
        store.record(
            skill_id="past_grace_bad", skill_version="0.1.0",
            task_id="pgb-f", context={}, inputs={},
            result=ExecutionResult(outcome=Outcome.FAIL, error="e",
                                   execution_time_ms=0.0,
                                   validation_passed=False),
        )

    # "in_grace_marginal": 5 attempts, 0s/5f → looks worse by raw
    # count but is INSIDE the grace window (5 < min_tasks=20) so the
    # policy must KEEP it. Under the old Wilson-LB-only eviction,
    # this skill would lose because its Wilson-LB is near 0.
    reg.add_skill(
        Skill(id="in_grace_marginal", name="in_grace_marginal",
              version="0.1.0", description="",
              status=SkillStatus.ACTIVE)
    )
    for _ in range(5):
        store.record(
            skill_id="in_grace_marginal", skill_version="0.1.0",
            task_id="igm-f", context={}, inputs={},
            result=ExecutionResult(outcome=Outcome.FAIL, error="e",
                                   execution_time_ms=0.0,
                                   validation_passed=False),
        )
    from skillevo.aggregator.stats import StatsAggregator
    agg = StatsAggregator(storage, cfg)
    agg.recompute_for_skill("past_grace_bad")
    agg.recompute_for_skill("in_grace_marginal")

    _fail_capsules(store, "legacy", n=5)
    report = Synthesizer(
        reg,
        CapsuleQuery(storage),
        llm=_CountingLLM(),
        cfg=cfg,
        max_skills_per_round=1,
    ).run()

    assert len(report.created) == 1
    # Pass 1 must evict past_grace_bad; in_grace_marginal is
    # policy-protected by the grace window.
    assert report.evicted == ["past_grace_bad"], report.evicted
    active_ids = {s.id for s in reg.list_skills(SkillStatus.ACTIVE)}
    assert "in_grace_marginal" in active_ids
    assert reg.get_skill("past_grace_bad").status == SkillStatus.DEPRECATED


# ---------------------- single-active meta-skill ---------------------


class _MetaMDStub:
    """Returns a valid terse meta-skill Markdown doc per call."""

    backend = "stub"

    def __init__(self, start: int = 1):
        self.n = start - 1

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.n += 1
        text = (
            "---\n"
            f"id: meta_{self.n}\n"
            "description: test meta-skill\n"
            "status: candidate\n"
            "---\n"
            "# Meta-Skill: How to Write Skills\n\n"
            "## Format (required)\n"
            "- YAML frontmatter + Markdown body\n\n"
            "## Content Rules\n"
            "- Prefer negative constraints\n\n"
            "## Anti-patterns (don't do)\n"
            "- Generic style rules\n"
        )
        return LLMResponse(text=text, backend=self.backend)


def _seed_verdicts(storage: SQLiteStorage, n: int = 20) -> None:
    for i in range(n):
        storage.save_verdict(
            Verdict(
                task_id=f"t{i}",
                skill_id=f"skill_{i % 3}",
                round_idx=0,
                outcome=Outcome.FAIL if i % 2 else Outcome.SUCCESS,
                verdict_text="sample",
                attribution=(
                    Attribution.HURT if i % 2 else Attribution.HELPED
                ),
                confidence=Confidence.MEDIUM,
                pattern="demo",
            )
        )


def test_metasynth_enforces_single_active(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    meta_reg = MetaSkillRegistry(storage, cfg)
    skill_reg = SkillRegistry(storage, cfg)

    # Pre-seed one ACTIVE meta-skill with markdown body.
    meta_reg.add_metaskill(
        MetaSkill(
            id="prior",
            description="prior",
            body=(
                "# Meta-Skill: How to Write Skills\n\n"
                "## Format (required)\n- v1\n"
            ),
            status=SkillStatus.ACTIVE,
        )
    )
    _seed_verdicts(storage, n=20)

    ms = MetaSynthesizer(
        meta_reg, skill_reg, llm=_MetaMDStub(), cfg=cfg, min_verdicts=5
    )
    report = ms.run()
    assert len(report.created) == 1
    assert report.retired == ["prior"]

    actives = meta_reg.list_metaskills(SkillStatus.ACTIVE)
    assert len(actives) == 1
    assert actives[0].id == report.created[0]
    # Body is the markdown text the LLM wrote.
    assert "Meta-Skill" in actives[0].body
    # Prior is not deleted — still queryable, just DEPRECATED.
    assert meta_reg.get_metaskill("prior").status == SkillStatus.DEPRECATED


def test_metasynth_retries_when_over_char_budget(tmp_path: Path):
    cfg = _seed(tmp_path, metaskill_max_chars=200, metaskill_synth_max_retries=5)
    storage = SQLiteStorage(cfg.db_path)
    meta_reg = MetaSkillRegistry(storage, cfg)
    skill_reg = SkillRegistry(storage, cfg)
    _seed_verdicts(storage, n=20)

    class _OversizeLLM:
        backend = "os"

        def __init__(self):
            self.calls = 0

        def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
            self.calls += 1
            if self.calls < 3:
                filler = "y " * 400
                text = (
                    "---\n"
                    f"id: big_{self.calls}\n"
                    "description: oversize\n"
                    "status: candidate\n"
                    "---\n"
                    f"# Meta-Skill: How to Write Skills\n\n{filler}\n"
                )
            else:
                text = (
                    "---\n"
                    "id: fit\n"
                    "description: short\n"
                    "status: candidate\n"
                    "---\n"
                    "# Meta-Skill: How to Write Skills\n\n"
                    "## Format\n- terse rule\n"
                )
            return LLMResponse(text=text, backend=self.backend)

    llm = _OversizeLLM()
    report = MetaSynthesizer(
        meta_reg, skill_reg, llm=llm, cfg=cfg, min_verdicts=5
    ).run()
    assert report.created == ["fit"]
    assert llm.calls == 3  # 2 oversize, 1 valid
