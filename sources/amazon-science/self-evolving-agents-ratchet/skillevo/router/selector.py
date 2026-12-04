# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Combine retrieval score + skill score."""

from __future__ import annotations

from dataclasses import dataclass

from skillevo.core.types import Skill, SkillStats
from skillevo.router.retriever import RetrievalHit


@dataclass
class Selection:
    skill: Skill
    final_score: float
    retrieval_score: float
    skill_score: float


class SkillSelector:
    def __init__(
        self,
        max_skills: int = 1,
        retrieval_weight: float = 0.5,
        skill_score_weight: float = 0.5,
    ):
        self.max_skills = max_skills
        self.retrieval_weight = retrieval_weight
        self.skill_score_weight = skill_score_weight

    def select(
        self,
        hits: list[RetrievalHit],
        stats_by_id: dict[str, SkillStats],
    ) -> list[Selection]:
        out: list[Selection] = []
        for h in hits:
            sid = h.skill.id
            stats = stats_by_id.get(sid)
            skill_score = stats.score if stats else 0.5
            final = (
                self.retrieval_weight * h.score
                + self.skill_score_weight * skill_score
            )
            out.append(
                Selection(
                    skill=h.skill,
                    final_score=final,
                    retrieval_score=h.score,
                    skill_score=skill_score,
                )
            )
        out.sort(key=lambda s: s.final_score, reverse=True)
        return out[: self.max_skills]
