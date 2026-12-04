# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Suite-aware meta-skill routing.

Two distinct meta-skills (mbpp + swebench) coexist ACTIVE. The
Synthesizer must pick the one whose suite matches the failure
cluster's context tags. The MetaSynthesizer must retire only
same-suite priors when it installs a new active.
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
        skill_dup_similarity_threshold=1.01,
    )
    params.update(overrides)
    cfg = Config(**params)
    set_config(cfg)
    return cfg


class _CapturePromptLLM:
    backend = "capture"

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls.append((system or "", prompt))
        # Return a valid minimal skill so synth succeeds end-to-end.
        return LLMResponse(
            text=(
                "id: out_skill\n"
                "name: out_skill\n"
                "version: 0.1.0\n"
                "description: test\n"
                "signals_match: [shape]\n"
                "status: active\n"
                "guidance:\n"
                "  applies_when: shape tasks\n"
                "  key_insight: terse\n"
            ),
            backend=self.backend,
        )


def test_synthesizer_uses_mbpp_metaskill_for_mbpp_cluster(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    skill_reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    # Two ACTIVE meta-skills, distinct bodies, distinct suites.
    meta_reg.add_metaskill(
        MetaSkill(
            id="mbpp_meta",
            description="mbpp advice",
            suite="mbpp",
            body="## Do\n- MBPP_MARKER pick-me\n",
            status=SkillStatus.ACTIVE,
        )
    )
    meta_reg.add_metaskill(
        MetaSkill(
            id="swebench_meta",
            description="swebench advice",
            suite="swebench",
            body="## Do\n- SWEBENCH_MARKER do-not-pick-me\n",
            status=SkillStatus.ACTIVE,
        )
    )
    # Seed 5 failure capsules tagged as mbpp so the cluster's suite
    # resolves to mbpp.
    for i in range(5):
        store.record(
            skill_id="legacy",
            skill_version="0.1.0",
            task_id=f"t{i}",
            context={"tags": ["mbpp"], "triggers": ["mbpp"]},
            inputs={"prompt": "sum a list"},
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error="ValueError: bad input",
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )

    llm = _CapturePromptLLM()
    Synthesizer(
        skill_reg,
        CapsuleQuery(storage),
        llm=llm,
        meta_registry=meta_reg,
        cfg=cfg,
    ).run()

    assert llm.calls, "expected at least one synth LLM call"
    _, user_prompt = llm.calls[0]
    assert "MBPP_MARKER" in user_prompt
    assert "SWEBENCH_MARKER" not in user_prompt


def test_synthesizer_uses_swebench_metaskill_for_swebench_cluster(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    skill_reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    meta_reg.add_metaskill(
        MetaSkill(
            id="mbpp_meta",
            description="mbpp",
            suite="mbpp",
            body="## Do\n- MBPP_MARKER\n",
            status=SkillStatus.ACTIVE,
        )
    )
    meta_reg.add_metaskill(
        MetaSkill(
            id="swebench_meta",
            description="swebench",
            suite="swebench",
            body="## Do\n- SWEBENCH_MARKER\n",
            status=SkillStatus.ACTIVE,
        )
    )
    for i in range(5):
        store.record(
            skill_id="legacy",
            skill_version="0.1.0",
            task_id=f"t{i}",
            context={"tags": ["swebench"], "triggers": ["swebench"]},
            inputs={"problem_statement": "fix X"},
            result=ExecutionResult(
                outcome=Outcome.FAIL,
                error="AttributeError: missing",
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )

    llm = _CapturePromptLLM()
    Synthesizer(
        skill_reg,
        CapsuleQuery(storage),
        llm=llm,
        meta_registry=meta_reg,
        cfg=cfg,
    ).run()

    _, user_prompt = llm.calls[0]
    assert "SWEBENCH_MARKER" in user_prompt
    assert "MBPP_MARKER" not in user_prompt


def test_metasynth_retires_only_same_suite_prior(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    skill_reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)

    meta_reg.add_metaskill(
        MetaSkill(
            id="old_mbpp",
            description="",
            suite="mbpp",
            body="## Do\n- v1\n",
            status=SkillStatus.ACTIVE,
        )
    )
    meta_reg.add_metaskill(
        MetaSkill(
            id="keep_swebench",
            description="",
            suite="swebench",
            body="## Do\n- untouched\n",
            status=SkillStatus.ACTIVE,
        )
    )
    # Seed mbpp-tagged capsules + verdicts so the synthesizer has
    # enough evidence for the mbpp slot.
    skill_reg.add_skill(
        Skill(
            id="mbpp_skill",
            name="mbpp_skill",
            version="0.1.0",
            description="",
            status=SkillStatus.ACTIVE,
        )
    )
    store = CapsuleStore(storage)
    for i in range(15):
        store.record(
            skill_id="mbpp_skill",
            skill_version="0.1.0",
            task_id=f"m-{i}",
            context={"tags": ["mbpp"], "triggers": ["mbpp"]},
            inputs={"prompt": "x"},
            result=ExecutionResult(
                outcome=Outcome.FAIL, error="e", execution_time_ms=0.0, validation_passed=False
            ),
        )
        storage.save_verdict(
            Verdict(
                task_id=f"m-{i}",
                skill_id="mbpp_skill",
                round_idx=0,
                outcome=Outcome.FAIL,
                verdict_text="kept failing the same way",
                attribution=Attribution.HURT,
                confidence=Confidence.HIGH,
                pattern="same-failure",
            )
        )

    class _NewMetaLLM:
        backend = "stub"

        def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
            return LLMResponse(
                text=(
                    "---\n"
                    "id: new_mbpp\n"
                    "description: refined\n"
                    "suite: mbpp\n"
                    "status: candidate\n"
                    "---\n"
                    "## Do\n- refined advice\n"
                ),
                backend=self.backend,
            )

    report = MetaSynthesizer(
        meta_reg, skill_reg, llm=_NewMetaLLM(), cfg=cfg, min_verdicts=5
    ).run(suite="mbpp")

    assert report.created == ["new_mbpp"]
    assert report.retired == ["old_mbpp"]
    # swebench active is unaffected.
    assert meta_reg.get_metaskill("keep_swebench").status == SkillStatus.ACTIVE
    # Old mbpp row still exists (retired, not deleted).
    assert meta_reg.get_metaskill("old_mbpp").status == SkillStatus.DEPRECATED


def test_synth_falls_back_to_generic_when_no_suite_match(tmp_path: Path):
    """If only a suite-agnostic meta-skill exists, skills from any
    suite use it as the fallback."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    skill_reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    meta_reg.add_metaskill(
        MetaSkill(
            id="generic",
            description="",
            suite="",  # agnostic
            body="## Do\n- GENERIC_MARKER be terse\n",
            status=SkillStatus.ACTIVE,
        )
    )
    for i in range(5):
        store.record(
            skill_id="legacy",
            skill_version="0.1.0",
            task_id=f"t{i}",
            context={"tags": ["mbpp"], "triggers": ["mbpp"]},
            inputs={"prompt": "x"},
            result=ExecutionResult(
                outcome=Outcome.FAIL, error="e", execution_time_ms=0.0, validation_passed=False
            ),
        )

    llm = _CapturePromptLLM()
    Synthesizer(
        skill_reg,
        CapsuleQuery(storage),
        llm=llm,
        meta_registry=meta_reg,
        cfg=cfg,
    ).run()

    _, user_prompt = llm.calls[0]
    assert "GENERIC_MARKER" in user_prompt


def test_metasynth_ignores_no_skill_verdicts(tmp_path: Path):
    """No-skill verdicts are bookkeeping rows — they must not count
    toward min_verdicts nor appear in the meta-synth prompt. Without
    this filter a burst of router=NONE tasks would trigger meta-synth
    with nothing real to learn from."""
    from skillevo.core.constants import NO_SKILL_SENTINEL

    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    skill_reg = SkillRegistry(storage, cfg)
    meta_reg = MetaSkillRegistry(storage, cfg)

    # A real mbpp skill with 3 no-skill companion capsules (in case
    # the pre-filter needs them for the suite lookup).
    skill_reg.add_skill(
        Skill(
            id="real_mbpp_skill",
            name="real_mbpp_skill",
            version="0.1.0",
            description="",
            status=SkillStatus.ACTIVE,
        )
    )
    store = CapsuleStore(storage)
    store.record(
        skill_id="real_mbpp_skill",
        skill_version="0.1.0",
        task_id="t-real",
        context={"tags": ["mbpp"], "triggers": ["mbpp"]},
        inputs={"prompt": "x"},
        result=ExecutionResult(
            outcome=Outcome.FAIL, error="e", execution_time_ms=0.0, validation_passed=False
        ),
    )

    # 30 no-skill verdicts (what the critic writes when router picks
    # NONE) — pattern="no-skill", skill_id=NO_SKILL_SENTINEL.
    for i in range(30):
        storage.save_verdict(
            Verdict(
                task_id=f"no-skill-t{i}",
                skill_id=NO_SKILL_SENTINEL,
                round_idx=0,
                outcome=Outcome.FAIL,
                verdict_text="no skill applied; critic skipped",
                attribution=Attribution.UNKNOWN,
                confidence=Confidence.LOW,
                pattern="no-skill",
            )
        )

    # Too few real-skill verdicts to hit min_verdicts=5 → should skip.
    storage.save_verdict(
        Verdict(
            task_id="t-real",
            skill_id="real_mbpp_skill",
            round_idx=0,
            outcome=Outcome.FAIL,
            verdict_text="real judgment",
            attribution=Attribution.HURT,
            confidence=Confidence.MEDIUM,
            pattern="real-pattern",
        )
    )

    class _FailIfCalled:
        backend = "fail"

        def complete(self, *a, **k):  # noqa: ARG002
            raise AssertionError("meta-synth should NOT fire with only 1 real verdict")

    report = MetaSynthesizer(
        meta_reg, skill_reg, llm=_FailIfCalled(), cfg=cfg, min_verdicts=5
    ).run(suite="mbpp")

    # No-skill verdicts (30) + one real (1) = 31 rows total, but only
    # the 1 real one counts → below min_verdicts(5) → skip cleanly.
    assert report.created == []
    assert report.retired == []
    assert any(
        "not enough verdicts" in r for r in report.skipped_reasons
    ), report.skipped_reasons
