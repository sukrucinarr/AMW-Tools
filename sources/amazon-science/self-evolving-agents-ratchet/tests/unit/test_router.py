# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Router: LLM-decided 0-or-1 skill selection.

Two paths: small-bank passes every ACTIVE skill into the prompt;
large-bank pre-filters via TF-IDF ∪ embedding before the LLM pick.
"""

from pathlib import Path

from skillevo.core.config import Config, set_config
from skillevo.core.types import Skill, SkillStatus
from skillevo.llm.client import LLMResponse
from skillevo.metaskill.registry import MetaSkillRegistry
from skillevo.router.router import Router
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage


def _setup(tmp_path: Path):
    examples = Path(__file__).resolve().parents[2] / "examples"
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=examples / "skills",
        meta_skills_dir=examples / "meta_skills",
        db_path=tmp_path / "skillevo.db",
    )
    set_config(cfg)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    reg.load_from_disk()
    # Force loaded skills ACTIVE so the router path exercises them
    # (examples ship CANDIDATE by default).
    for s in reg.list_skills():
        if s.status != SkillStatus.ACTIVE:
            reg.set_status(s.id, SkillStatus.ACTIVE, reason="test fixture")
    MetaSkillRegistry(storage, cfg).load_from_disk()
    return storage, cfg


class _PickLLM:
    """Always returns the configured id. Records call count."""

    backend = "pick"

    def __init__(self, choice: str):
        self.choice = choice
        self.calls: list[tuple[str, str]] = []

    def complete(self, prompt, *, system=None, **kwargs):  # noqa: ARG002
        self.calls.append((system or "", prompt))
        return LLMResponse(text=self.choice, backend=self.backend)


def test_small_bank_passes_all_skills_to_llm(tmp_path: Path):
    storage, cfg = _setup(tmp_path)
    llm = _PickLLM("parse_csv_row")
    router = Router(storage, cfg, llm=llm)
    selections = router.route(
        {
            "description": "parse a csv row of fields",
            "inputs": {"row": "a,b,c"},
        }
    )
    assert selections and selections[0].skill.id == "parse_csv_row"
    # Exactly one LLM call (routing is a single select_skill call).
    assert len(llm.calls) == 1
    # Every active skill must appear in the candidates block (small-bank path).
    _, prompt = llm.calls[0]
    for sid in ("fetch_user", "parse_csv_row", "sum_numbers"):
        assert sid in prompt


def test_router_returns_none_when_llm_says_none(tmp_path: Path):
    storage, cfg = _setup(tmp_path)
    router = Router(storage, cfg, llm=_PickLLM("NONE"))
    selections = router.route(
        {"description": "sum a list of numbers", "inputs": {"values": [1, 2]}}
    )
    assert selections == []


def test_router_ignores_unknown_skill_id(tmp_path: Path):
    """If the LLM hallucinates an id not in the shortlist, treat as NONE."""
    storage, cfg = _setup(tmp_path)
    router = Router(storage, cfg, llm=_PickLLM("ghost_skill_xyz"))
    selections = router.route(
        {"description": "fetch a user by id", "inputs": {"user_id": "u-1"}}
    )
    assert selections == []


def test_large_bank_shortlists_before_llm(tmp_path: Path, monkeypatch):
    """When the ACTIVE bank exceeds router_full_bank_max, the router
    pre-filters via TF-IDF ∪ embed, deduplicates, and hands the LLM a
    shortlist rather than the full bank."""
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
        router_full_bank_max=3,
        router_tfidf_top_k=2,
        router_embed_top_k=2,
    )
    set_config(cfg)
    storage = SQLiteStorage(cfg.db_path)
    reg = SkillRegistry(storage, cfg)
    # Seed 5 ACTIVE skills.
    for i in range(5):
        reg.add_skill(
            Skill(
                id=f"skill_{i}",
                name=f"skill_{i}",
                version="0.1.0",
                description=f"handles kind {i}",
                intent=f"solve kind-{i} tasks",
                signals_match=[f"kind{i}"],
                status=SkillStatus.ACTIVE,
                embedding=[1.0 if j == i else 0.0 for j in range(5)],
            )
        )

    llm = _PickLLM("skill_2")
    router = Router(storage, cfg, llm=llm)
    selections = router.route(
        {"description": "task about kind2 things", "triggers": ["kind2"]}
    )
    assert selections and selections[0].skill.id == "skill_2"
    _, prompt = llm.calls[0]
    # Prompt must not contain all 5 — only the shortlist (at most 4).
    present = {f"skill_{i}" for i in range(5) if f"skill_{i}" in prompt}
    assert len(present) <= 4, present
    assert "skill_2" in present  # the one that matched by embedding + tfidf


def test_empty_bank_short_circuits(tmp_path: Path):
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
    )
    set_config(cfg)
    storage = SQLiteStorage(cfg.db_path)
    llm = _PickLLM("NONE")
    router = Router(storage, cfg, llm=llm)
    assert router.route({"description": "anything"}) == []
    # No LLM call when bank is empty.
    assert llm.calls == []
