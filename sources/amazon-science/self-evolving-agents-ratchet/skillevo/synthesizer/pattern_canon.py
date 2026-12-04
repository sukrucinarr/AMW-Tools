# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Canonicalize near-duplicate pattern strings into equivalence classes.

The verbal Critic invents a free-form ``pattern`` label on every
task (e.g. "function naming mismatch unrelated to algorithmic
guidance" vs "function-name mismatch unrelated to algorithmic
guidance"). Exact-string clustering treats these as different and
both fall below the Synthesizer's ``min_cluster_size`` threshold, so
evidence-driven synthesis starves: labels fragment into thousands of
singletons and almost none seed a cluster.

This module:
  1. Embeds each distinct pattern string (one Bedrock batch call).
  2. Builds union-find equivalence classes on cosine ≥ threshold.
  3. Returns a map ``raw_pattern → canonical_pattern`` where the
     canonical form is the most-frequent member of its class.

Downstream, the Synthesizer re-keys every verdict's ``pattern`` via
this map before bucketing for `_cluster_by_pattern`. Near-duplicate
labels collapse and clusters actually form.

One batch Bedrock call per synth invocation is cheap (~50ms for
300 strings). Caller is expected to filter out noise patterns
(``parse-error``, ``critic-unavailable``, ``no-skill``) before
passing to :func:`canonicalize`.
"""

from __future__ import annotations

import math
from collections import Counter

from skillevo.llm.embedding import Embedder


def canonicalize(
    patterns: list[str], embedder: Embedder, *, threshold: float = 0.85
) -> tuple[dict[str, str], dict[str, list[float]]]:
    """Group near-duplicate pattern strings into equivalence classes.

    Args:
        patterns: raw pattern strings (duplicates allowed; frequency
            determines which member becomes the canonical label).
        embedder: Cohere embed-v4 or test-double with ``embed_batch``.
        threshold: cosine similarity >= this → same equivalence class.
            Default 0.85 matches ``cfg.skill_dup_similarity_threshold``
            for consistency with the skill-synth dedup check.

    Returns:
        Two dicts:

        * ``canon_map`` — raw pattern → canonical pattern string.
          Inputs not in the dict stayed as their own singleton class
          (identity map).
        * ``canon_vecs`` — canonical pattern string → unit-normalised
          embedding. Downstream callers can reuse these vectors for
          further cosine checks (e.g. already-covered guard) without
          re-embedding.
    """
    if not patterns:
        return {}, {}

    # Frequency-weighted so the canonical label is the most-common one.
    freq = Counter(patterns)
    distinct = list(freq.keys())
    if len(distinct) == 1:
        only = distinct[0]
        vec = _unit(embedder.embed_batch([only])[0])
        return {only: only}, {only: vec}

    vecs = embedder.embed_batch(distinct)
    # Normalise once so cosine is just a dot product.
    vecs = [_unit(v) for v in vecs]

    # Union-find over the distinct pattern indexes.
    parent = list(range(len(distinct)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]  # path compression
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # Pairwise O(n²), adequate while n stays in the hundreds. For
    # thousands of distinct patterns, switch to locality-sensitive
    # hashing or an approximate-nearest-neighbour index.
    n = len(distinct)
    for i in range(n):
        for j in range(i + 1, n):
            if _dot(vecs[i], vecs[j]) >= threshold:
                union(i, j)

    # For each class, pick the highest-frequency member as canonical.
    classes: dict[int, list[int]] = {}
    for idx in range(n):
        classes.setdefault(find(idx), []).append(idx)
    canon_map: dict[str, str] = {}
    canon_vecs: dict[str, list[float]] = {}
    for members in classes.values():
        best_idx = max(members, key=lambda m: (freq[distinct[m]], -m))
        chosen = distinct[best_idx]
        canon_vecs[chosen] = vecs[best_idx]
        for m in members:
            canon_map[distinct[m]] = chosen
    return canon_map, canon_vecs


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v))
    if n == 0:
        return v
    return [x / n for x in v]


def _dot(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))
