# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Skill bank registry: CRUD + status transitions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from skillevo.core.config import Config, get_config
from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import Skill, SkillStatus
from skillevo.skill.loader import SkillLoader
from skillevo.storage.sqlite_store import SQLiteStorage


class SkillRegistry:
    def __init__(self, storage: SQLiteStorage, cfg: Config | None = None):
        self.storage = storage
        self.cfg = cfg or get_config()
        self.loader = SkillLoader()

    def load_from_disk(self) -> list[Skill]:
        skills = self.loader.load_from_directory(self.cfg.skills_dir)
        for s in skills:
            self.storage.save_skill(s)
        return skills

    def add_skill(self, skill: Skill, persist_to_disk: bool = False) -> None:
        if not skill.id:
            raise SkillValidationError("skill missing id")
        self.storage.save_skill(skill)
        if persist_to_disk:
            path = self.cfg.skills_dir / "user" / f"{skill.id}.yaml"
            self.loader.save_skill(skill, path)

    def get_skill(self, skill_id: str) -> Optional[Skill]:
        return self.storage.get_skill(skill_id)

    def list_skills(self, status: Optional[SkillStatus] = None) -> list[Skill]:
        return self.storage.list_skills(status.value if status else None)

    def set_status(self, skill_id: str, status: SkillStatus, reason: str = "") -> None:
        """Transition a skill's status. The skill row and its full
        evidence log (capsules + verdicts) are NEVER deleted — DEPRECATED
        is terminal and no on-disk YAML is moved or unlinked."""
        skill = self.storage.get_skill(skill_id)
        if skill is None:
            raise KeyError(skill_id)
        skill.status = status
        skill.updated_at = datetime.now(timezone.utc)
        self.storage.save_skill(skill)
        self.storage.append_audit(
            "skill_status_change",
            {"skill_id": skill_id, "new_status": status.value, "reason": reason},
        )
