# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Detect overlapping skills.

The curator flags two kinds of conflicts (never auto-resolves; rank by
overlap so the caller can pick which duplicate to demote):
  - skills that share >= ``overlap_threshold`` of their signals_match tokens;
  - skills whose (name + description) embeddings are cosine-close —
    catches "mbpp_dispatcher" vs. "mbpp_dispatcher_v2" style churn where
    signals_match diverges but semantics don't.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from skillevo.core.types import Skill, SkillStatus
from skillevo.llm.embedding import Embedder, get_embedder


@dataclass
class SkillConflict:
    a: str
    b: str
    overlap: float
    reason: str


class ConflictDetector:
    def __init__(
        self,
        overlap_threshold: float = 0.6,
        embedding_threshold: float = 0.9,
        embedder: Embedder | None = None,
    ):
        self.overlap_threshold = overlap_threshold
        self.embedding_threshold = embedding_threshold
        self._embedder = embedder

    def find_skill_conflicts(self, skills: list[Skill]) -> list[SkillConflict]:
        active = [s for s in skills if s.status == SkillStatus.ACTIVE]
        out: list[SkillConflict] = []
        # Pre-embed once per skill so O(N²) comparisons don't re-embed.
        vectors: dict[str, list[float]] = {}
        if self.embedding_threshold < 1.0 and len(active) >= 2:
            emb = self._embedder or get_embedder()
            for s in active:
                text = f"{s.name}. {s.description}"
                try:
                    vectors[s.id] = emb.embed(text)
                except Exception:
                    pass  # embedding failure shouldn't block lifecycle
        for i, a in enumerate(active):
            for b in active[i + 1 :]:
                if a.id == b.id:
                    continue
                overlap = _jaccard(a.signals_match, b.signals_match)
                if overlap >= self.overlap_threshold:
                    out.append(
                        SkillConflict(
                            a=a.id,
                            b=b.id,
                            overlap=overlap,
                            reason=f"signals overlap {overlap:.2f}",
                        )
                    )
                    continue
                va, vb = vectors.get(a.id), vectors.get(b.id)
                if va is not None and vb is not None:
                    sim = _cosine(va, vb)
                    if sim >= self.embedding_threshold:
                        out.append(
                            SkillConflict(
                                a=a.id,
                                b=b.id,
                                overlap=sim,
                                reason=f"embedding cosine {sim:.2f}",
                            )
                        )
        return out


def _jaccard(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    num = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return num / (na * nb)
