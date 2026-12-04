# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Load / save skills from YAML files."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import yaml

from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import Guidance, Skill, SkillStatus
from skillevo.skill.schema import SkillSchemaModel


class SkillLoader:
    def load_from_file(self, path: Path) -> Skill:
        with open(path) as f:
            data = yaml.safe_load(f)
        return self._parse(data)

    def load_from_directory(self, directory: Path) -> list[Skill]:
        skills: list[Skill] = []
        if not directory.exists():
            return skills
        for yaml_file in sorted(directory.rglob("*.yaml")):
            # Skip files under archived/ subdir
            if "archived" in yaml_file.parts:
                continue
            try:
                skills.append(self.load_from_file(yaml_file))
            except Exception as exc:  # pragma: no cover
                raise SkillValidationError(f"{yaml_file}: {exc}") from exc
        return skills

    def save_skill(self, skill: Skill, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(skill)
        # drop datetimes; author decides when to persist
        data.pop("created_at", None)
        data.pop("updated_at", None)
        data["status"] = skill.status.value
        with open(path, "w") as f:
            yaml.safe_dump(data, f, sort_keys=False)

    def _parse(self, data: dict) -> Skill:
        try:
            model = SkillSchemaModel(**data)
        except Exception as exc:
            raise SkillValidationError(str(exc)) from exc
        return Skill(
            id=model.id,
            name=model.name,
            version=model.version,
            description=model.description,
            signals_match=model.signals_match,
            preconditions=model.preconditions,
            tags=model.tags,
            status=SkillStatus(model.status),
            author=model.author,
            intent=model.intent,
            io_schema=model.io_schema,
            guidance=Guidance(
                applies_when=model.guidance.applies_when,
                key_insight=model.guidance.key_insight,
                common_pitfalls=list(model.guidance.common_pitfalls),
                verify_before_returning=model.guidance.verify_before_returning,
            ),
            embedding=[float(x) for x in model.embedding],
            do_not_retire=bool(model.do_not_retire),
        )
