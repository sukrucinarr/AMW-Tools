# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""MetaSkill frontmatter schema.

A meta-skill on disk is a Markdown file with a YAML frontmatter block.
This module validates the frontmatter; the Markdown body is opaque to
the schema (it's what the Synthesizer ingests verbatim).

Frontmatter fields (all optional except ``id``):
  * ``id``          — stable identifier
  * ``description`` — one-line summary
  * ``status``      — candidate / active / deprecated / archived
"""

from __future__ import annotations

from pydantic import BaseModel, field_validator


class MetaSkillSchemaModel(BaseModel):
    id: str
    description: str = ""
    suite: str = ""
    status: str = "active"

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str) -> str:
        if v not in {"candidate", "active", "deprecated", "archived"}:
            raise ValueError(f"invalid status: {v}")
        return v
