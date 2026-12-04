# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for Synthesizer._cluster_by_pattern.

Two-pass clustering: Evidence (verdict pattern) first, then error-head
backfill for un-judged failures. Verifies the Verbal-RL "Evidence
drives creation" split is actually wired — verdicts, not just
capsules, are the primary signal.
"""

from __future__ import annotations

from skillevo.core.types import (
    Attribution,
    Capsule,
    Confidence,
    Outcome,
    Verdict,
)
from skillevo.synthesizer.skill_synth import _cluster_by_pattern


def _cap(task_id: str, skill_id: str, outcome: Outcome, error: str = "") -> Capsule:
    return Capsule(
        task_id=task_id,
        skill_id=skill_id,
        outcome=outcome,
        error=error,
    )


def _v(
    task_id: str,
    skill_id: str,
    attribution: Attribution,
    pattern: str,
) -> Verdict:
    return Verdict(
        task_id=task_id,
        skill_id=skill_id,
        round_idx=0,
        outcome=Outcome.FAIL,
        attribution=attribution,
        confidence=Confidence.MEDIUM,
        pattern=pattern,
    )


def test_pattern_cluster_groups_hurt_and_neutral_across_skills():
    # Two different skills fail on similar pattern → should share a cluster
    # because the critic labelled them the same pattern.
    caps = [
        _cap("t1", "skillA", Outcome.FAIL, "err A"),
        _cap("t2", "skillB", Outcome.FAIL, "err B"),
    ]
    verdicts = [
        _v("t1", "skillA", Attribution.HURT, "off-by-one"),
        _v("t2", "skillB", Attribution.NEUTRAL, "off-by-one"),
    ]
    clusters = _cluster_by_pattern(verdicts, caps).clusters
    assert "pattern::off-by-one" in clusters
    assert len(clusters["pattern::off-by-one"]) == 2


def test_helped_and_inapplicable_verdicts_do_not_seed_clusters():
    caps = [
        _cap("t1", "skillA", Outcome.FAIL, "err A"),
        _cap("t2", "skillA", Outcome.FAIL, "err B"),
    ]
    verdicts = [
        _v("t1", "skillA", Attribution.HELPED, "good-guidance"),
        _v("t2", "skillA", Attribution.INAPPLICABLE, "bad-routing"),
    ]
    clusters = _cluster_by_pattern(verdicts, caps).clusters
    # Neither should produce a pattern cluster; both tasks fall through
    # to the error-head backfill path because they weren't "covered"
    # by an evidence attribution.
    assert not any(k.startswith("pattern::") for k in clusters)
    assert all(k.startswith("err::") for k in clusters)


def test_error_head_backfill_for_unjudged_failures():
    # Capsule with no verdict → must still be clustered via error_head.
    caps = [_cap("t1", "skillA", Outcome.FAIL, "IndexError: list index out of range")]
    clusters = _cluster_by_pattern(verdicts=[], capsules=caps).clusters
    assert len(clusters) == 1
    key = next(iter(clusters))
    assert key.startswith("err::skillA::")


def test_pattern_covered_tasks_excluded_from_backfill():
    # Same task has both a HURT verdict AND a FAIL capsule — must appear
    # only once, in the pattern cluster.
    caps = [_cap("t1", "skillA", Outcome.FAIL, "TypeError: foo")]
    verdicts = [_v("t1", "skillA", Attribution.HURT, "type-confusion")]
    clusters = _cluster_by_pattern(verdicts, caps).clusters
    assert "pattern::type-confusion" in clusters
    assert not any(k.startswith("err::") for k in clusters)


def test_critic_unavailable_verdicts_fall_through_to_backfill():
    # critic-unavailable pattern marks fallback verdicts from LLM outages.
    # Must not seed a pattern cluster — the verdict carries no signal.
    caps = [_cap("t1", "skillA", Outcome.FAIL, "ValueError: v")]
    verdicts = [_v("t1", "skillA", Attribution.NEUTRAL, "critic-unavailable")]
    clusters = _cluster_by_pattern(verdicts, caps).clusters
    assert not any(k.startswith("pattern::") for k in clusters)
    assert any(k.startswith("err::") for k in clusters)


def test_parse_error_and_unlabeled_patterns_are_filtered():
    """The Critic's YAML-parse fallback emits pattern='parse-error' and
    'unlabeled'. Those must be skipped, not clustered."""
    caps = [
        _cap("t1", "s1", Outcome.FAIL, "e1"),
        _cap("t2", "s2", Outcome.FAIL, "e2"),
        _cap("t3", "s3", Outcome.FAIL, "e3"),
    ]
    verdicts = [
        _v("t1", "s1", Attribution.HURT, "parse-error"),
        _v("t2", "s2", Attribution.HURT, "unlabeled"),
        _v("t3", "s3", Attribution.HURT, ""),  # empty string
    ]
    clusters = _cluster_by_pattern(verdicts, caps).clusters
    # None of these seed a pattern cluster; all three tasks fall
    # through to the err-head backfill path.
    assert not any(k.startswith("pattern::") for k in clusters)
    assert sum(1 for k in clusters if k.startswith("err::")) == 3


def test_near_duplicate_patterns_canonicalize_into_one_cluster():
    """With an embedder injected, near-duplicate critic labels collapse
    into one cluster instead of splitting."""

    class _Stub:
        dim = 2

        def __init__(self):
            self.mapping = {
                "function naming mismatch": [1.0, 0.0],
                "function-name mismatch": [0.99, 0.1],  # near parallel
                "off-by-one": [0.0, 1.0],
            }

        def embed(self, t):
            return self.mapping[t]

        def embed_batch(self, ts):
            return [self.mapping[t] for t in ts]

    caps = [
        _cap("t1", "sA", Outcome.FAIL, "e"),
        _cap("t2", "sB", Outcome.FAIL, "e"),
        _cap("t3", "sC", Outcome.FAIL, "e"),
    ]
    verdicts = [
        _v("t1", "sA", Attribution.HURT, "function naming mismatch"),
        _v("t2", "sB", Attribution.HURT, "function-name mismatch"),
        _v("t3", "sC", Attribution.HURT, "off-by-one"),
    ]
    clusters = _cluster_by_pattern(verdicts, caps, embedder=_Stub()).clusters
    pattern_keys = [k for k in clusters if k.startswith("pattern::")]
    # Expected: 2 pattern clusters — naming (two members merged) and
    # off-by-one (standalone). WITHOUT canonicalisation we'd get 3.
    assert len(pattern_keys) == 2
    # The merged cluster has 2 capsules; off-by-one has 1.
    sizes = sorted(len(clusters[k]) for k in pattern_keys)
    assert sizes == [1, 2]
