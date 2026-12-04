# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Embedding-based duplicate gate on new skills.

Locks in:
  * Each synthesised skill gets a full-YAML embedding stored on the row.
  * When a new candidate's embedding is >= cfg.skill_dup_similarity_threshold
    against any ACTIVE skill, the Synthesizer retries; the prior-issues
    feedback slot tells the LLM which existing skill it collided with
    so the next attempt can diverge.
  * Legacy skills loaded without an embedding get one filled lazily on
    the first synth call (so the bank comparison uses real vectors).
"""

from __future__ import annotations

from pathlib import Path

from skillevo.capsule.query import CapsuleQuery
from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome, Skill, SkillStatus
from skillevo.llm.client import LLMResponse
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.skill_synth import Synthesizer


def _seed(tmp_path: Path, **overrides) -> Config:
    params = dict(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        skill_dup_similarity_threshold=0.9,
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
                error="ValueError",
                execution_time_ms=1.0,
                validation_passed=False,
            ),
        )


class _FakeEmbedder:
    """Controllable embedder. ``vectors`` maps the YAML-id substring to
    a deterministic vector; unknown strings get a zero vector."""

    dim = 4

    def __init__(self, vectors: dict[str, list[float]]):
        self.vectors = vectors
        self.calls: list[str] = []

    def embed(self, text: str) -> list[float]:
        self.calls.append(text)
        for key, vec in self.vectors.items():
            if key in text:
                return list(vec)
        return [0.0] * self.dim


class _ScriptedLLM:
    """Returns a list of scripted YAML strings, one per call."""

    backend = "scripted"

    def __init__(self, outputs: list[str]):
        self.outputs = list(outputs)
        self.calls: list[tuple[str, str]] = []

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls.append((system or "", prompt))
        if not self.outputs:
            return LLMResponse(text="", backend=self.backend)
        return LLMResponse(text=self.outputs.pop(0), backend=self.backend)


_YAML_A = (
    "id: skill_a\n"
    "name: skill_a\n"
    "version: 0.1.0\n"
    "description: covers pattern A\n"
    "signals_match: [alpha]\n"
    "status: active\n"
    "guidance:\n"
    "  applies_when: A-like tasks\n"
    "  key_insight: prefer A over B\n"
)
_YAML_B = (
    "id: skill_b\n"
    "name: skill_b\n"
    "version: 0.1.0\n"
    "description: covers pattern B\n"
    "signals_match: [beta]\n"
    "status: active\n"
    "guidance:\n"
    "  applies_when: B-like tasks\n"
    "  key_insight: prefer B over A\n"
)


def test_embedding_persisted_on_new_skill(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    _fail_capsules(store, "legacy", n=5)

    emb = _FakeEmbedder({"skill_a": [1.0, 0.0, 0.0, 0.0]})
    llm = _ScriptedLLM([_YAML_A])
    report = Synthesizer(
        reg, CapsuleQuery(storage), llm=llm, embedder=emb, cfg=cfg
    ).run()
    assert report.created == ["skill_a"]

    saved = reg.get_skill("skill_a")
    assert saved is not None
    assert saved.embedding == [1.0, 0.0, 0.0, 0.0]


def test_duplicate_embedding_triggers_retry_with_reason(tmp_path: Path):
    """First attempt collides with an existing bank skill → retry
    receives a prior-issues hint naming the duplicate, second attempt
    diverges and succeeds."""
    cfg = _seed(tmp_path, skill_dup_similarity_threshold=0.9)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    # Pre-populate bank with skill_a (embedding [1,0,0,0]).
    reg.add_skill(
        Skill(
            id="skill_a",
            name="skill_a",
            version="0.1.0",
            description="",
            status=SkillStatus.ACTIVE,
            embedding=[1.0, 0.0, 0.0, 0.0],
        )
    )
    _fail_capsules(store, "legacy", n=5)

    # Attempt 1: returns YAML the embedder maps to [1,0,0,0] (dup).
    # Attempt 2: returns a YAML the embedder maps to [0,1,0,0] (clear).
    emb = _FakeEmbedder({
        "skill_dup": [1.0, 0.0, 0.0, 0.0],
        "skill_fresh": [0.0, 1.0, 0.0, 0.0],
    })
    yaml_dup = _YAML_A.replace("skill_a", "skill_dup")
    yaml_fresh = _YAML_B.replace("skill_b", "skill_fresh")
    llm = _ScriptedLLM([yaml_dup, yaml_fresh])

    report = Synthesizer(
        reg, CapsuleQuery(storage), llm=llm, embedder=emb, cfg=cfg
    ).run()

    assert report.created == ["skill_fresh"]
    assert len(llm.calls) == 2, "should have retried exactly once"
    # The second attempt's user prompt must name the duplicate skill id.
    _, second_prompt = llm.calls[1]
    assert "skill_a" in second_prompt
    assert "too similar" in second_prompt or "cosine" in second_prompt


def test_duplicate_exhaustion_skips_cluster(tmp_path: Path):
    """All attempts collide → cluster is skipped and no skill saved."""
    cfg = _seed(tmp_path, skill_synth_max_retries=3)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    reg.add_skill(
        Skill(
            id="skill_a",
            name="skill_a",
            version="0.1.0",
            description="",
            status=SkillStatus.ACTIVE,
            embedding=[1.0, 0.0, 0.0, 0.0],
        )
    )
    _fail_capsules(store, "legacy", n=5)

    emb = _FakeEmbedder({"skill_dup": [1.0, 0.0, 0.0, 0.0]})
    dup_yaml = _YAML_A.replace("skill_a", "skill_dup")
    llm = _ScriptedLLM([dup_yaml, dup_yaml, dup_yaml])

    report = Synthesizer(
        reg, CapsuleQuery(storage), llm=llm, embedder=emb, cfg=cfg
    ).run()

    assert report.created == []
    assert len(report.skipped) == 1
    assert len(llm.calls) == 3


def test_legacy_skill_gets_lazy_embedding(tmp_path: Path):
    """An ACTIVE skill with no stored embedding (loaded from a legacy
    on-disk YAML) gets one filled the first time the Synthesizer runs,
    so the dup comparison actually uses its vector."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)

    reg.add_skill(
        Skill(
            id="legacy_skill",
            name="legacy_skill",
            version="0.1.0",
            description="legacy without embedding",
            status=SkillStatus.ACTIVE,
            embedding=[],
        )
    )
    _fail_capsules(store, "legacy", n=5)

    emb = _FakeEmbedder({
        "legacy_skill": [0.7, 0.7, 0.0, 0.0],
        "skill_fresh": [0.0, 0.0, 1.0, 0.0],
    })
    yaml_fresh = _YAML_B.replace("skill_b", "skill_fresh")
    llm = _ScriptedLLM([yaml_fresh])

    Synthesizer(
        reg, CapsuleQuery(storage), llm=llm, embedder=emb, cfg=cfg
    ).run()

    filled = reg.get_skill("legacy_skill")
    assert filled.embedding == [0.7, 0.7, 0.0, 0.0]


def test_retry_feedback_includes_oversize_reason(tmp_path: Path):
    """When attempt 1 exceeds the char budget, attempt 2's prompt must
    tell the LLM exactly that."""
    cfg = _seed(tmp_path, skill_max_chars=200, skill_synth_max_retries=3)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    _fail_capsules(store, "legacy", n=5)

    # Attempt 1: oversize; attempt 2: tight.
    oversize = (
        "id: oversize_skill\n"
        "name: oversize_skill\n"
        "version: 0.1.0\n"
        f"description: {'x ' * 400}\n"
        "signals_match: [big]\n"
        "status: active\n"
        "guidance:\n"
        "  applies_when: big\n"
        "  key_insight: big\n"
    )
    tight = (
        "id: tight\n"
        "name: tight\n"
        "version: 0.1.0\n"
        "description: short\n"
        "signals_match: [s]\n"
        "status: active\n"
        "guidance:\n"
        "  applies_when: s\n"
        "  key_insight: s\n"
    )
    emb = _FakeEmbedder({"tight": [0.0, 0.0, 0.0, 1.0]})
    llm = _ScriptedLLM([oversize, tight])

    report = Synthesizer(
        reg, CapsuleQuery(storage), llm=llm, embedder=emb, cfg=cfg
    ).run()
    assert report.created == ["tight"]
    _, second_prompt = llm.calls[1]
    assert "chars" in second_prompt
    assert "budget" in second_prompt or "200" in second_prompt
