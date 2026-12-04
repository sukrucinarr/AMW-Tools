# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Rank skills by textual similarity to a task context.

The MVP uses a cheap bag-of-words overlap between the task description /
triggers and each skill's (name + description + tags + signals_match).
The interface matches a dense retriever so we can swap in the Bedrock
Cohere embed-v4 embedder later without changing callers.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from skillevo.core.types import Skill, SkillStatus


_TOKEN_RE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]+")


@dataclass
class RetrievalHit:
    skill: Skill
    score: float


class SkillRetriever:
    def __init__(self, top_k: int = 5):
        self.top_k = top_k

    def retrieve(
        self,
        query_text: str,
        skills: list[Skill],
        *,
        include_deprecated: bool = False,
        include_candidates: bool = False,
    ) -> list[RetrievalHit]:
        pool = [
            s
            for s in skills
            if s.status == SkillStatus.ACTIVE
            or (include_deprecated and s.status == SkillStatus.DEPRECATED)
            or (include_candidates and s.status == SkillStatus.CANDIDATE)
        ]
        q_tokens = _tokens(query_text)
        if not q_tokens:
            return []
        df = _doc_freq(pool)
        hits: list[RetrievalHit] = []
        for s in pool:
            doc = _tokens(_describe(s))
            score = _tfidf_cosine(q_tokens, doc, df, len(pool))
            if score > 0:
                hits.append(RetrievalHit(skill=s, score=score))
        hits.sort(key=lambda h: -h.score)
        return hits[: self.top_k]


# ------------------------------------------------------------------ helpers


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


def _describe(s: Skill) -> str:
    """Concatenate the fields the retriever matches on.

    Intent + signals_match are weighted higher (repeated 3x) than name
    / description / tags because they are the SSL-aligned Scheduling
    surface — short, dense, and written specifically to be matched
    against an incoming task description. Empty fields are skipped so
    pre-SSL skills without `intent` still retrieve via the original
    surfaces.

    Benchmark / language identifiers (``mbpp``, ``python``, ``swebench``)
    are stripped from signals and tags before tokenisation. A skill
    declaring ``signals_match=["mbpp"]`` should not win retrieval on
    every MBPP task just because both strings contain "mbpp"; matching
    must come from task-shape keywords, not the suite name.
    """
    # Local import to avoid circular dependency with router.router.
    from skillevo.router.router import _filter_suite_tags

    intent = (s.intent + " ") * 3 if s.intent else ""
    filtered_signals = _filter_suite_tags(s.signals_match)
    signals = (" ".join(filtered_signals) + " ") * 3 if filtered_signals else ""
    filtered_tags = _filter_suite_tags(s.tags)
    parts = [intent, signals, s.name, s.description, " ".join(filtered_tags)]
    return " ".join(p for p in parts if p).strip()


def _doc_freq(skills: list[Skill]) -> dict[str, int]:
    df: dict[str, int] = {}
    for s in skills:
        for tok in set(_tokens(_describe(s))):
            df[tok] = df.get(tok, 0) + 1
    return df


def _tfidf_cosine(
    q: list[str], d: list[str], df: dict[str, int], n_docs: int
) -> float:
    if not q or not d:
        return 0.0
    q_vec = _tfidf(q, df, n_docs)
    d_vec = _tfidf(d, df, n_docs)
    num = sum(q_vec.get(k, 0.0) * d_vec.get(k, 0.0) for k in q_vec)
    if num == 0:
        return 0.0
    qn = math.sqrt(sum(v * v for v in q_vec.values()))
    dn = math.sqrt(sum(v * v for v in d_vec.values()))
    return num / (qn * dn + 1e-9)


def _tfidf(tokens: list[str], df: dict[str, int], n_docs: int) -> dict[str, float]:
    tf: dict[str, int] = {}
    for t in tokens:
        tf[t] = tf.get(t, 0) + 1
    vec: dict[str, float] = {}
    for t, c in tf.items():
        idf = math.log((1 + n_docs) / (1 + df.get(t, 0))) + 1
        vec[t] = c * idf
    return vec
