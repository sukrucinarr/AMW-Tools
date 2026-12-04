# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the pattern-canonicalization module."""

from __future__ import annotations

from skillevo.synthesizer.pattern_canon import canonicalize


class _StubEmbedder:
    """Deterministic stub: maps each pattern word-stem to a fixed
    vector direction so we can construct equivalence classes
    explicitly in tests."""

    dim = 2

    def __init__(self, mapping: dict[str, list[float]]):
        self.mapping = mapping

    def embed(self, text: str) -> list[float]:
        return self.mapping[text]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.mapping[t] for t in texts]


def test_empty_input_returns_empty_maps():
    stub = _StubEmbedder({})
    canon_map, canon_vecs = canonicalize([], stub)
    assert canon_map == {}
    assert canon_vecs == {}


def test_single_pattern_is_its_own_canonical():
    stub = _StubEmbedder({"foo": [1.0, 0.0]})
    canon_map, canon_vecs = canonicalize(["foo"], stub)
    assert canon_map == {"foo": "foo"}
    assert "foo" in canon_vecs
    # Returned vec is unit-normalised.
    v = canon_vecs["foo"]
    assert abs(sum(x * x for x in v) - 1.0) < 1e-9


def test_near_duplicates_collapse_to_one_class():
    # Two near-parallel vectors → cosine ~ 1 → same class.
    # One orthogonal vector → separate class.
    stub = _StubEmbedder({
        "naming mismatch":      [1.0, 0.0],
        "name-mismatch":        [0.98, 0.2],   # cosine ~ 0.98
        "off-by-one in slice":  [0.0, 1.0],    # orthogonal
    })
    canon_map, canon_vecs = canonicalize(
        ["naming mismatch", "name-mismatch", "off-by-one in slice"],
        stub,
    )
    assert canon_map["naming mismatch"] == canon_map["name-mismatch"]
    assert canon_map["off-by-one in slice"] != canon_map["naming mismatch"]
    # Two equivalence classes → two canonical vectors.
    assert len(canon_vecs) == 2


def test_canonical_is_the_most_frequent_member():
    # Three patterns in one class; the one with highest frequency wins.
    stub = _StubEmbedder({
        "rare form":   [1.0, 0.0],
        "common form": [1.0, 0.0],   # identical vector → same class
        "another":     [1.0, 0.0],
    })
    canon_map, canon_vecs = canonicalize(
        ["rare form", "common form", "common form", "common form", "another"],
        stub,
    )
    # All three collapse to one class. The canonical label is the
    # most-frequent input string.
    assert set(canon_map.values()) == {"common form"}
    assert "common form" in canon_vecs


def test_below_threshold_stays_separate():
    # Two patterns with cosine below the threshold — should NOT merge.
    stub = _StubEmbedder({
        "alpha": [1.0, 0.0],
        "beta":  [0.5, 0.5],    # cosine ~ 0.707, below default 0.85
    })
    canon_map, _ = canonicalize(["alpha", "beta"], stub)
    assert canon_map["alpha"] == "alpha"
    assert canon_map["beta"] == "beta"


def test_custom_threshold_controls_merge_tightness():
    # Same input as above — with a permissive 0.7 threshold, they DO merge.
    stub = _StubEmbedder({
        "alpha": [1.0, 0.0],
        "beta":  [0.5, 0.5],
    })
    canon_map, _ = canonicalize(["alpha", "beta"], stub, threshold=0.7)
    assert canon_map["alpha"] == canon_map["beta"]
