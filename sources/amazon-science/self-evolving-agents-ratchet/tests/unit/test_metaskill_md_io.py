# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MetaSkill Markdown(+YAML frontmatter) IO + per-suite default seeding."""

from __future__ import annotations

from pathlib import Path

import pytest

from skillevo.core.config import Config, set_config
from skillevo.core.types import MetaSkill, SkillStatus
from skillevo.metaskill.default import DEFAULT_METASKILLS
from skillevo.metaskill.registry import MetaSkillRegistry, _split_frontmatter
from skillevo.storage.sqlite_store import SQLiteStorage


@pytest.fixture()
def reg(tmp_path: Path):
    cfg = Config(
        repo_root=tmp_path,
        skills_dir=tmp_path / "skills",
        meta_skills_dir=tmp_path / "meta_skills",
        db_path=tmp_path / "skillevo.db",
    )
    set_config(cfg)
    storage = SQLiteStorage(cfg.db_path)
    return MetaSkillRegistry(storage, cfg), cfg


def test_split_frontmatter_happy_path():
    text = "---\nid: x\n---\n# hi\n- body\n"
    fm, body = _split_frontmatter(text)
    assert fm.strip() == "id: x"
    assert body.startswith("# hi")


def test_split_frontmatter_no_header_returns_body():
    text = "# hi\njust body\n"
    fm, body = _split_frontmatter(text)
    assert fm == ""
    assert body == text


def test_save_and_load_roundtrip(reg):
    registry, cfg = reg
    ms = MetaSkill(
        id="demo",
        description="one-liner",
        suite="mbpp",
        body="## Do\n- stay terse\n## Don't\n- restate problem\n",
        status=SkillStatus.ACTIVE,
    )
    path = registry.save_to_disk(ms)
    assert path.suffix == ".md"
    loaded = registry.load_from_file(path)
    assert loaded.id == "demo"
    assert loaded.description == "one-liner"
    assert loaded.suite == "mbpp"
    assert "## Do" in loaded.body
    assert loaded.status == SkillStatus.ACTIVE


def test_load_from_file_rejects_invalid_status(reg):
    registry, cfg = reg
    path = cfg.meta_skills_dir / "bad.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\nid: bad\nstatus: not_a_real_status\n---\n# body\n")
    with pytest.raises(Exception):
        registry.load_from_file(path)


def test_ensure_default_installs_every_shipped_seed(reg):
    """Each DEFAULT_METASKILLS entry becomes an ACTIVE row in its
    suite bucket, with the body on disk."""
    registry, cfg = reg
    actives = registry.ensure_default()
    assert {m.suite for m in actives} == {spec["suite"] for spec in DEFAULT_METASKILLS}
    for spec in DEFAULT_METASKILLS:
        ms = registry.get_metaskill(spec["id"])
        assert ms is not None
        assert ms.status == SkillStatus.ACTIVE
        assert ms.suite == spec["suite"]
        # Body matches the shipped default (may end with an extra \n).
        assert ms.body.strip() == spec["body"].strip()
        disk = cfg.meta_skills_dir / f"{spec['id']}.md"
        assert disk.exists()


def test_ensure_default_is_idempotent(reg):
    registry, cfg = reg
    registry.ensure_default()
    first_ids = sorted(m.id for m in registry.list_metaskills(SkillStatus.ACTIVE))
    registry.ensure_default()
    second_ids = sorted(m.id for m in registry.list_metaskills(SkillStatus.ACTIVE))
    assert first_ids == second_ids


def test_active_for_suite_returns_matching_entry(reg):
    registry, cfg = reg
    registry.ensure_default()
    mbpp = registry.active_for_suite("mbpp")
    swebench = registry.active_for_suite("swebench")
    assert mbpp is not None and mbpp.suite == "mbpp"
    assert swebench is not None and swebench.suite == "swebench"
    assert mbpp.id != swebench.id


def test_active_for_suite_falls_back_to_generic(reg):
    registry, cfg = reg
    registry.add_metaskill(
        MetaSkill(
            id="generic",
            description="agnostic",
            suite="",
            body="## Do\n- be terse\n",
            status=SkillStatus.ACTIVE,
        )
    )
    assert registry.active_for_suite("mbpp").id == "generic"
    assert registry.active_for_suite("anything-else").id == "generic"


def test_ensure_default_reactivates_prior_deprecated(reg):
    """If a canonical default row exists but is DEPRECATED and no
    other ACTIVE for that suite is present, ensure_default flips it
    back on rather than creating a duplicate row."""
    registry, cfg = reg
    registry.ensure_default()
    target_id = DEFAULT_METASKILLS[0]["id"]
    registry.set_status(target_id, SkillStatus.DEPRECATED, reason="test")
    assert registry.get_metaskill(target_id).status == SkillStatus.DEPRECATED

    registry.ensure_default()
    assert registry.get_metaskill(target_id).status == SkillStatus.ACTIVE
    # Still exactly one row per canonical id.
    all_ids = [m.id for m in registry.list_metaskills()]
    for spec in DEFAULT_METASKILLS:
        assert all_ids.count(spec["id"]) == 1


def test_ensure_default_noop_when_suite_already_has_active(reg):
    """If the user already installed an ACTIVE meta-skill for a
    suite, ensure_default leaves that suite bucket alone."""
    registry, cfg = reg
    registry.add_metaskill(
        MetaSkill(
            id="user_mbpp",
            description="user's own",
            suite="mbpp",
            body="## Do\n- ours\n",
            status=SkillStatus.ACTIVE,
        )
    )
    registry.ensure_default()
    # User's row is still the active for mbpp.
    mbpp = registry.active_for_suite("mbpp")
    assert mbpp.id == "user_mbpp"
    # Canonical mbpp default was NOT seeded.
    mbpp_default_id = next(
        spec["id"] for spec in DEFAULT_METASKILLS if spec["suite"] == "mbpp"
    )
    assert registry.get_metaskill(mbpp_default_id) is None
    # Other suites' defaults are still seeded.
    swebench_default_id = next(
        spec["id"] for spec in DEFAULT_METASKILLS if spec["suite"] == "swebench"
    )
    assert registry.get_metaskill(swebench_default_id) is not None


def test_load_from_disk_reads_all_md_files(reg):
    registry, cfg = reg
    cfg.meta_skills_dir.mkdir(parents=True, exist_ok=True)
    (cfg.meta_skills_dir / "a.md").write_text(
        "---\nid: a\ndescription: A\nsuite: mbpp\nstatus: active\n---\n# hi\n"
    )
    (cfg.meta_skills_dir / "b.md").write_text(
        "---\nid: b\ndescription: B\nsuite: swebench\nstatus: candidate\n---\n# hi\n"
    )
    loaded = registry.load_from_disk()
    ids = sorted(m.id for m in loaded)
    assert ids == ["a", "b"]
    assert {m.suite for m in loaded} == {"mbpp", "swebench"}


def test_all_default_bodies_under_char_budget():
    """The shipped defaults must fit the cfg.metaskill_max_chars cap
    (default 1000) — otherwise the MetaSynthesizer would reject a
    re-synth that wanted to produce an identical body."""
    from skillevo.core.config import Config

    cap = Config().metaskill_max_chars
    for spec in DEFAULT_METASKILLS:
        assert len(spec["body"]) <= cap, (
            spec["id"],
            len(spec["body"]),
            cap,
        )
