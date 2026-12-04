# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Skill YAML schema validation using Pydantic.

A skill is routing metadata + prompt-augmenting guidance. No executable
code. The engine renders the skill's guidance into an LLM prompt when
the skill is the selected top-1 retrieval hit; the LLM writes the code
each invocation, informed by the guidance.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class GuidanceSchemaModel(BaseModel):
    applies_when: str = ""
    key_insight: str = ""
    common_pitfalls: list[str] = Field(default_factory=list)
    verify_before_returning: str = ""


class SkillSchemaModel(BaseModel):
    id: str
    name: str
    version: str
    description: str = ""
    signals_match: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    status: str = "candidate"
    author: str = "auto"
    intent: str = ""
    io_schema: dict = Field(default_factory=dict)
    guidance: GuidanceSchemaModel = Field(default_factory=GuidanceSchemaModel)
    embedding: list[float] = Field(default_factory=list)
    do_not_retire: bool = False

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str) -> str:
        if v not in {"candidate", "active", "deprecated", "archived"}:
            raise ValueError(f"invalid status: {v}")
        return v
