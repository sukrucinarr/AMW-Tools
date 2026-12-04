# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Dense retrieval over skill embeddings.

Companion to ``SkillRetriever`` (TF-IDF). Given a task description,
embed it once with the same embedder the Synthesizer uses, then rank
ACTIVE skills by cosine against their stored ``skill.embedding``. Used
in the large-bank path where we union with the TF-IDF shortlist before
handing the LLM selector a deduplicated candidate set.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from skillevo.core.types import Skill, SkillStatus
from skillevo.llm.embedding import Embedder


@dataclass
class EmbedHit:
    skill: Skill
    score: float  # cosine in [-1, 1]


class SkillEmbedRetriever:
    def __init__(self, embedder: Embedder, top_k: int = 10):
        self.embedder = embedder
        self.top_k = top_k

    def retrieve(
        self,
        query_text: str,
        skills: list[Skill],
        *,
        include_candidates: bool = False,
    ) -> list[EmbedHit]:
        pool = [
            s
            for s in skills
            if s.status == SkillStatus.ACTIVE
            or (include_candidates and s.status == SkillStatus.CANDIDATE)
        ]
        # Skills without an embedding are skipped — the Synthesizer
        # backfills them lazily on the next synth pass. Empty query
        # returns nothing.
        pool = [s for s in pool if s.embedding]
        if not pool or not (query_text or "").strip():
            return []
        q_vec = self.embedder.embed(query_text)
        hits: list[EmbedHit] = []
        for s in pool:
            sim = _cosine(q_vec, s.embedding)
            if sim > 0:
                hits.append(EmbedHit(skill=s, score=sim))
        hits.sort(key=lambda h: -h.score)
        return hits[: self.top_k]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    num = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return num / (na * nb)
