# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Synthesiser hard-case filter + per-round budget + cross-round novelty.

Three mechanisms we want to lock in:
  * CapsuleQuery.hard_cases returns FAILs that are either contradictions
    (task also has a SUCCESS somewhere in the window) or novel (error
    head not in known set);
  * SkillSynthesizer.max_skills_per_round caps how many skills one run
    creates, so the bank can't gain 5+ near-duplicates per round;
  * SkillSynthesizer remembers cluster signatures across rounds and
    won't re-synthesise the same (skill_id, error_head) pair twice.
"""

from __future__ import annotations

from pathlib import Path

from skillevo.capsule.query import CapsuleQuery
from skillevo.capsule.store import CapsuleStore
from skillevo.core.config import Config, set_config
from skillevo.core.types import ExecutionResult, Outcome
from skillevo.llm.client import LLMResponse
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.skill_synth import Synthesizer as SkillSynthesizer


def _seed(tmp_path: Path) -> Config:
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        results_dir=tmp_path / "results",
        # Disable the duplicate-embedding gate: this file's canned LLM
        # returns nearly-identical YAMLs that differ only in id suffix,
        # which the offline HashEmbedder treats as near-duplicates.
        # Similarity is covered in its own test module.
        skill_dup_similarity_threshold=1.01,
    )
    set_config(cfg)
    return cfg


class _CountingLLM:
    """Returns a unique valid YAML skill each call and counts calls."""

    backend = "counting"

    def __init__(self):
        self.calls = 0

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls += 1
        text = (
            f"id: synth_{self.calls}\n"
            f"name: synth_{self.calls}\n"
            f"version: 0.1.0\n"
            f"description: auto\n"
            f"intent: Synth fixture number {self.calls}\n"
            f"signals_match: [fixture]\n"
            f"status: candidate\n"
            f"guidance:\n"
            f"  applies_when: fixture tasks for synth\n"
            f"  key_insight: test stub insight\n"
        )
        return LLMResponse(text=text, backend=self.backend)


def _record_fail(
    store: CapsuleStore, *, skill_id: str, task_id: str, error: str
) -> None:
    store.record(
        skill_id=skill_id,
        skill_version="0.1.0",
        task_id=task_id,
        context={"tags": ["x"]},
        inputs={},
        result=ExecutionResult(
            outcome=Outcome.FAIL,
            error=error,
            execution_time_ms=1.0,
            validation_passed=False,
        ),
    )


def _record_ok(store: CapsuleStore, *, skill_id: str, task_id: str) -> None:
    store.record(
        skill_id=skill_id,
        skill_version="0.1.0",
        task_id=task_id,
        context={"tags": ["x"]},
        inputs={},
        result=ExecutionResult(
            outcome=Outcome.SUCCESS, execution_time_ms=1.0, validation_passed=True
        ),
    )


def test_hard_cases_picks_contradictions(tmp_path: Path):
    """Task t1 has both SUCCESS and FAIL → FAIL capsule is hard.
    Task t2 is all-FAIL with a known head → not hard.
    """
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    store = CapsuleStore(storage)
    _record_fail(store, skill_id="a", task_id="t1", error="KeyError: op")
    _record_ok(store, skill_id="b", task_id="t1")
    for _ in range(3):
        _record_fail(store, skill_id="a", task_id="t2", error="KeyError: op")

    q = CapsuleQuery(storage)
    hard = q.hard_cases(known_error_heads={"KeyError: op"})
    task_ids = {c.task_id for c in hard}
    # t1 contradiction kept; t2 head is known and not a contradiction → excluded.
    assert "t1" in task_ids
    assert "t2" not in task_ids


def test_hard_cases_picks_novel_heads(tmp_path: Path):
    """No contradictions anywhere; novelty alone should carry."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    store = CapsuleStore(storage)
    # One known-head cluster and one novel-head cluster, neither with SUCCESS.
    for i in range(4):
        _record_fail(store, skill_id="a", task_id=f"known-{i}", error="KeyError: op")
    for i in range(4):
        _record_fail(
            store, skill_id="a", task_id=f"novel-{i}", error="TypeError: x is None"
        )

    q = CapsuleQuery(storage)
    hard = q.hard_cases(known_error_heads={"KeyError: op"})
    errs = {c.error for c in hard}
    assert "TypeError: x is None" in errs
    assert "KeyError: op" not in errs


def test_synthesizer_caps_skills_per_round(tmp_path: Path):
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    # Five distinct failure clusters, each size >=3, all novel (no prior signatures).
    for cluster_idx in range(5):
        for i in range(3):
            _record_fail(
                store,
                skill_id=f"legacy_{cluster_idx}",
                task_id=f"c{cluster_idx}-t{i}",
                error=f"Error cluster {cluster_idx}",
            )

    llm = _CountingLLM()
    synth = SkillSynthesizer(
        reg,
        CapsuleQuery(storage),
        llm=llm,
        max_skills_per_round=2,
        use_hard_cases=False,  # pull all FAILs so clusters reach min_cluster_size
    )
    report = synth.run()
    assert len(report.created) == 2, report
    assert llm.calls == 2


def test_synthesizer_remembers_signatures_across_rounds(tmp_path: Path):
    """Run the synthesiser twice on the same capsule pool — the second
    call must not re-synthesise the cluster it already saw."""
    cfg = _seed(tmp_path)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    store = CapsuleStore(storage)
    for i in range(4):
        _record_fail(
            store, skill_id="legacy", task_id=f"t{i}", error="ValueError: bad"
        )

    llm = _CountingLLM()
    synth = SkillSynthesizer(
        reg,
        CapsuleQuery(storage),
        llm=llm,
        max_skills_per_round=5,
        use_hard_cases=False,
    )
    first = synth.run()
    assert len(first.created) == 1
    # Second call with no new capsules — novelty + signature memory should
    # suppress re-synthesis.
    second = synth.run()
    assert second.created == []
    # LLM was only called during the first round.
    assert llm.calls == 1
