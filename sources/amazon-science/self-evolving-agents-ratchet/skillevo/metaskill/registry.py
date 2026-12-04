# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MetaSkill registry: CRUD + Markdown(+frontmatter) load/save.

Files live under ``cfg.meta_skills_dir`` with ``.md`` extension. Each
file is a single Markdown document whose first block is a
``---``-fenced metadata header (id / description / suite / status).
The body below the closing ``---`` is the Synthesizer-facing text.

Single-active invariant is per-suite: one ACTIVE meta-skill per suite
bucket (``"mbpp"``, ``"swebench"``, or ``""`` for suite-agnostic).
MBPP+ skills are pattern-level, SWE-bench skills are workflow-level,
so they need different authoring advice.

On first use the registry seeds the shipped default meta-skills so
the very first skill synthesis always has a contract to follow, even
before any MetaSynthesizer pass has run.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from skillevo.core.config import Config, get_config
from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import MetaSkill, SkillStatus
from skillevo.metaskill.default import DEFAULT_METASKILLS
from skillevo.metaskill.schema import MetaSkillSchemaModel
from skillevo.storage.sqlite_store import SQLiteStorage


FRONTMATTER_DELIM = "---"


class MetaSkillRegistry:
    def __init__(self, storage: SQLiteStorage, cfg: Config | None = None):
        self.storage = storage
        self.cfg = cfg or get_config()

    # ---- disk IO -----------------------------------------------------

    def load_from_disk(self) -> list[MetaSkill]:
        out: list[MetaSkill] = []
        if not self.cfg.meta_skills_dir.exists():
            return out
        for path in sorted(self.cfg.meta_skills_dir.rglob("*.md")):
            ms = self.load_from_file(path)
            self.storage.save_metaskill(ms)
            out.append(ms)
        return out

    def load_from_file(self, path: Path) -> MetaSkill:
        text = path.read_text()
        frontmatter, body = _split_frontmatter(text)
        data = yaml.safe_load(frontmatter) or {}
        data.setdefault("id", path.stem)
        try:
            model = MetaSkillSchemaModel(**data)
        except Exception as exc:
            raise SkillValidationError(f"{path}: {exc}") from exc
        return MetaSkill(
            id=model.id,
            description=model.description,
            suite=model.suite,
            body=body.strip() + "\n",
            status=SkillStatus(model.status),
        )

    def save_to_disk(self, ms: MetaSkill, path: Path | None = None) -> Path:
        path = path or (self.cfg.meta_skills_dir / f"{ms.id}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_render_markdown(ms))
        return path

    # ---- storage -----------------------------------------------------

    def add_metaskill(self, ms: MetaSkill, persist_to_disk: bool = False) -> None:
        self.storage.save_metaskill(ms)
        if persist_to_disk:
            self.save_to_disk(ms)

    def get_metaskill(self, ms_id: str) -> Optional[MetaSkill]:
        return self.storage.get_metaskill(ms_id)

    def list_metaskills(
        self, status: Optional[SkillStatus] = None
    ) -> list[MetaSkill]:
        return self.storage.list_metaskills(status.value if status else None)

    def active_for_suite(self, suite: str) -> Optional[MetaSkill]:
        """Return the one ACTIVE meta-skill whose suite matches.
        Falls back to the suite-agnostic (``suite=""``) ACTIVE entry
        when no suite-specific one is installed. Returns None if no
        ACTIVE meta-skill is applicable."""
        actives = self.list_metaskills(SkillStatus.ACTIVE)
        exact = [m for m in actives if m.suite == suite]
        if exact:
            return max(exact, key=lambda m: m.created_at)
        generic = [m for m in actives if not m.suite]
        if generic:
            return max(generic, key=lambda m: m.created_at)
        return None

    def set_status(self, ms_id: str, status: SkillStatus, reason: str = "") -> None:
        ms = self.storage.get_metaskill(ms_id)
        if ms is None:
            raise KeyError(ms_id)
        ms.status = status
        self.storage.save_metaskill(ms)
        self.storage.append_audit(
            "metaskill_status_change",
            {
                "metaskill_id": ms_id,
                "new_status": status.value,
                "reason": reason,
                "ts": datetime.now(timezone.utc).isoformat(),
            },
        )

    # ---- default-seeding --------------------------------------------

    def ensure_default(self) -> list[MetaSkill]:
        """Install every shipped default that has no ACTIVE peer in
        its suite. Idempotent. Returns the post-seed list of ACTIVE
        meta-skills."""
        seeded: list[str] = []
        for spec in DEFAULT_METASKILLS:
            if self.active_for_suite(spec["suite"]) is not None:
                continue
            existing = self.get_metaskill(spec["id"])
            if existing is not None:
                # Previously retired — re-activate rather than create a
                # duplicate row.
                self.set_status(
                    spec["id"],
                    SkillStatus.ACTIVE,
                    reason=(
                        f"re-activate canonical default for suite="
                        f"{spec['suite'] or '(any)'}"
                    ),
                )
                seeded.append(spec["id"])
                continue
            ms = MetaSkill(
                id=spec["id"],
                description=spec["description"],
                suite=spec["suite"],
                body=spec["body"],
                status=SkillStatus.ACTIVE,
            )
            self.add_metaskill(ms, persist_to_disk=True)
            self.storage.append_audit(
                "metaskill_default_seeded",
                {"metaskill_id": ms.id, "suite": ms.suite},
            )
            seeded.append(ms.id)
        return self.list_metaskills(SkillStatus.ACTIVE)


# ---------------------------------------------------------------- helpers


def _split_frontmatter(text: str) -> tuple[str, str]:
    """Split a ``---``-delimited YAML frontmatter from the Markdown
    body. Returns (frontmatter_yaml_string, body). A file without
    frontmatter returns ("", <full text>) so legacy bodies still
    round-trip with default metadata."""
    stripped = text.lstrip("﻿")  # BOM
    if not stripped.startswith(FRONTMATTER_DELIM):
        return "", stripped
    lines = stripped.splitlines()
    for i in range(1, len(lines)):
        if lines[i].strip() == FRONTMATTER_DELIM:
            frontmatter = "\n".join(lines[1:i])
            body = "\n".join(lines[i + 1 :]).lstrip("\n")
            return frontmatter, body
    return "", stripped


def _render_markdown(ms: MetaSkill) -> str:
    data = {
        "id": ms.id,
        "description": ms.description,
        "suite": ms.suite,
        "status": ms.status.value if hasattr(ms.status, "value") else str(ms.status),
    }
    # Drop empty suite so legacy-shape files stay clean.
    if not data["suite"]:
        data.pop("suite")
    frontmatter = yaml.safe_dump(data, sort_keys=False).rstrip()
    body = (ms.body or "").rstrip() + "\n"
    return f"{FRONTMATTER_DELIM}\n{frontmatter}\n{FRONTMATTER_DELIM}\n{body}"


def metaskill_to_dict(ms: MetaSkill) -> dict:
    d = asdict(ms)
    d["status"] = ms.status.value
    return d
