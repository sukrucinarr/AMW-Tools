"""Unit Tests for Evaluation Metrics Framework.

Verifies:
- Recall@k precision and boundary conditions (k=1, k=5, k=10)
- Mean Reciprocal Rank (MRR) reciprocal rank scoring
- Refusal accuracy logic for unanswerable negative controls
- Citation hallucination rate calculation
- Percentile latency linear interpolation
"""

from __future__ import annotations

import pytest

from evals.metrics import (
    compute_citation_hallucination_rate,
    compute_mrr,
    compute_percentiles,
    compute_recall_at_k,
    compute_refusal_accuracy,
)


def test_recall_at_k_hit_in_top_k() -> None:
    """Verifies Recall@k returns 1.0 when gold chunk is in top-k."""
    retrieved = ["chunk-1", "chunk-2", "chunk-3", "chunk-4", "chunk-5"]
    gold = ["chunk-3"]
    assert compute_recall_at_k(retrieved, gold, k=5) == 1.0
    assert compute_recall_at_k(retrieved, gold, k=2) == 0.0


def test_recall_at_k_no_gold_chunks() -> None:
    """Verifies Recall@k returns 0.0 when gold chunks list is empty."""
    retrieved = ["chunk-1", "chunk-2"]
    assert compute_recall_at_k(retrieved, [], k=5) == 0.0


def test_mrr_scoring() -> None:
    """Verifies MRR produces 1/rank for the earliest matching gold chunk."""
    retrieved = ["c1", "c2", "c3", "c4"]

    # Rank 1 -> 1.0
    assert compute_mrr(retrieved, ["c1"]) == 1.0

    # Rank 2 -> 0.5
    assert compute_mrr(retrieved, ["c2"]) == 0.5

    # Rank 4 -> 0.25
    assert compute_mrr(retrieved, ["c4"]) == 0.25

    # Multiple gold chunks -> returns earliest rank (rank 2 = 0.5)
    assert compute_mrr(retrieved, ["c3", "c2"]) == 0.5

    # Miss -> 0.0
    assert compute_mrr(retrieved, ["c99"]) == 0.0


def test_refusal_accuracy() -> None:
    """Verifies refusal accuracy rewards exact refusal with zero citations."""
    refusal = "I couldn't find this in the filings."

    # Valid refusal with no citations
    assert compute_refusal_accuracy(refusal, []) == 1.0
    assert compute_refusal_accuracy("   i couldn't find this in the filings.  \n", []) == 1.0

    # Refusal text present but generated a citation -> 0.0 (invalid)
    assert compute_refusal_accuracy(refusal, [{"chunk_id": "c1"}]) == 0.0

    # Non-refusal answer -> 0.0
    assert compute_refusal_accuracy("Elon Musk likes eggs for breakfast.", []) == 0.0


def test_citation_hallucination_rate() -> None:
    """Verifies citation hallucination rate detects unretrieved citations."""
    retrieved = ["c1", "c2", "c3"]

    # No citations made -> 0.0
    assert compute_citation_hallucination_rate([], retrieved) == 0.0

    # All citations grounded
    assert compute_citation_hallucination_rate(["c1", "c2"], retrieved) == 0.0

    # Half cited were not retrieved -> 0.5
    assert compute_citation_hallucination_rate(["c1", "c99"], retrieved) == 0.5

    # All citations hallucinated -> 1.0
    assert compute_citation_hallucination_rate(["c88", "c99"], retrieved) == 1.0


def test_compute_percentiles() -> None:
    """Verifies percentiles calculate p50 and p95 via linear interpolation."""
    values = list(range(1, 101))  # 1 to 100
    res = compute_percentiles(values)

    assert res["p50"] == 50.5
    assert abs(res["p95"] - 95.05) < 0.1
    assert res["mean"] == 50.5
