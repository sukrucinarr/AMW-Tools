"""Unit Tests for Hybrid Retrieval (Reciprocal Rank Fusion & Cross-Encoder Reranker).

Verifies 1-based RRF ranking formula precision, dual-retriever consensus bonus,
provenance tracking, deduplication, and cross-encoder re-ranking edge cases.
"""

from __future__ import annotations

import math
from unittest.mock import MagicMock

import pytest

from docpilot.ingest.chunking import Chunk
from docpilot.retrieval.hybrid import reciprocal_rank_fusion
from docpilot.retrieval.rerank import CrossEncoderReranker
from docpilot.retrieval.retriever import Hit


def _make_mock_chunk(chunk_id: str, text: str = "Sample financial chunk") -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        text=text,
        ticker="NVDA",
        company="NVIDIA CORP",
        fiscal_year=2024,
        item="7",
        section_title="MD&A",
        source_url="https://sec.gov",
    )


# ==============================================================================
# RECIPROCAL RANK FUSION TESTS
# ==============================================================================

def test_rrf_scoring_numerical_precision():
    """Verifies RRF computes 1-based rank fusion scores with mathematical exactness."""
    c1 = _make_mock_chunk("C1")
    c2 = _make_mock_chunk("C2")
    c3 = _make_mock_chunk("C3")

    dense_hits = [
        Hit(chunk=c1, score=0.95, retrievers=["dense"]),  # rank 1
        Hit(chunk=c2, score=0.85, retrievers=["dense"]),  # rank 2
    ]
    bm25_hits = [
        Hit(chunk=c1, score=15.0, retrievers=["bm25"]),   # rank 1
        Hit(chunk=c3, score=10.0, retrievers=["bm25"]),   # rank 2
    ]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60, top_n=10)

    assert len(fused) == 3
    # C1 is rank 1 in both: 1/61 + 1/61 = 2/61 ~ 0.0327869
    assert fused[0].chunk.chunk_id == "C1"
    assert math.isclose(fused[0].score, 2.0 / 61.0, rel_tol=1e-5)
    assert set(fused[0].retrievers) == {"dense", "bm25"}

    # C2 is rank 2 in dense only: 1/62 ~ 0.016129
    # C3 is rank 2 in BM25 only: 1/62 ~ 0.016129
    c2_hit = next(h for h in fused if h.chunk.chunk_id == "C2")
    assert math.isclose(c2_hit.score, 1.0 / 62.0, rel_tol=1e-5)
    assert c2_hit.retrievers == ["dense"]


def test_rrf_consensus_bonus_over_single_retriever_top_hit():
    """Verifies a chunk appearing at moderate ranks in BOTH systems outranks rank 1 in only one."""
    c_consensus = _make_mock_chunk("C_CONSENSUS")
    c_single_top = _make_mock_chunk("C_SINGLE_TOP")

    # c_single_top is #1 in dense, absent in BM25 -> 1/61 ~ 0.01639
    # c_consensus is #2 in dense and #3 in BM25 -> 1/62 + 1/63 ~ 0.03200
    dense_hits = [
        Hit(chunk=c_single_top, score=0.99, retrievers=["dense"]),
        Hit(chunk=c_consensus, score=0.88, retrievers=["dense"]),
    ]
    bm25_hits = [
        Hit(chunk=_make_mock_chunk("C_OTHER_1"), score=20.0, retrievers=["bm25"]),
        Hit(chunk=_make_mock_chunk("C_OTHER_2"), score=18.0, retrievers=["bm25"]),
        Hit(chunk=c_consensus, score=15.0, retrievers=["bm25"]),
    ]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60, top_n=5)

    # c_consensus must rank higher than c_single_top due to dual-system agreement
    c_consensus_hit = next(h for h in fused if h.chunk.chunk_id == "C_CONSENSUS")
    c_single_top_hit = next(h for h in fused if h.chunk.chunk_id == "C_SINGLE_TOP")
    assert c_consensus_hit.score > c_single_top_hit.score
    assert fused.index(c_consensus_hit) < fused.index(c_single_top_hit)


def test_rrf_provenance_tracking():
    """Verifies that Hit.retrievers accurately records originating systems."""
    c_dense_only = _make_mock_chunk("D1")
    c_bm25_only = _make_mock_chunk("B1")
    c_both = _make_mock_chunk("BOTH")

    dense_hits = [Hit(chunk=c_both, score=0.9, retrievers=["dense"]), Hit(chunk=c_dense_only, score=0.8, retrievers=["dense"])]
    bm25_hits = [Hit(chunk=c_both, score=12.0, retrievers=["bm25"]), Hit(chunk=c_bm25_only, score=10.0, retrievers=["bm25"])]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60)

    prov_map = {h.chunk.chunk_id: h.retrievers for h in fused}
    assert set(prov_map["BOTH"]) == {"dense", "bm25"}
    assert prov_map["D1"] == ["dense"]
    assert prov_map["B1"] == ["bm25"]


def test_rrf_invalid_parameters():
    """Verifies that k_rrf <= 0 raises ValueError and top_n <= 0 returns empty list."""
    hits = [Hit(chunk=_make_mock_chunk("C1"), score=1.0, retrievers=["dense"])]
    with pytest.raises(ValueError, match="k_rrf must be positive"):
        reciprocal_rank_fusion(hits, hits, k_rrf=0)

    assert reciprocal_rank_fusion(hits, hits, top_n=0) == []
    assert reciprocal_rank_fusion([], []) == []


# ==============================================================================
# CROSS-ENCODER RERANKER TESTS
# ==============================================================================

def test_cross_encoder_reranker_empty_inputs():
    """Verifies reranker returns empty list on empty candidates or empty query."""
    reranker = CrossEncoderReranker.__new__(CrossEncoderReranker)
    reranker.model_name = "mock"
    reranker.batch_size = 32
    reranker.device = "cpu"
    reranker._model = MagicMock()

    # Empty candidate list
    assert reranker.rerank("What was revenue?", []) == []
    # Empty query string
    assert reranker.rerank("", [Hit(chunk=_make_mock_chunk("C1"), score=0.5, retrievers=["dense"])]) == []
    # top_k <= 0
    assert reranker.rerank("Query", [Hit(chunk=_make_mock_chunk("C1"), score=0.5, retrievers=["dense"])], top_k=0) == []


def test_cross_encoder_rerank_scoring_order():
    """Verifies cross-encoder scores candidates and sorts strictly descending."""
    reranker = CrossEncoderReranker.__new__(CrossEncoderReranker)
    reranker.model_name = "mock"
    reranker.batch_size = 32
    reranker.device = "cpu"

    mock_model = MagicMock()
    # Return mock scores where C2 scores highest, C1 middle, C3 lowest
    mock_model.predict.return_value = [0.25, 0.95, -0.10]
    reranker._model = mock_model

    c1 = _make_mock_chunk("C1", "General narrative on market conditions")
    c2 = _make_mock_chunk("C2", "Total revenue was $60,922 million in fiscal 2024")
    c3 = _make_mock_chunk("C3", "Corporate office lease commitments")

    candidate_hits = [
        Hit(chunk=c1, score=0.03, retrievers=["dense"]),
        Hit(chunk=c2, score=0.02, retrievers=["bm25"]),
        Hit(chunk=c3, score=0.01, retrievers=["dense", "bm25"]),
    ]

    reranked = reranker.rerank("What was NVIDIA total revenue in 2024?", candidate_hits, top_k=2)

    assert len(reranked) == 2
    assert reranked[0].chunk.chunk_id == "C2"
    assert reranked[0].score == pytest.approx(0.95, abs=1e-4)
    assert reranked[0].retrievers == ["bm25"]
    assert reranked[1].chunk.chunk_id == "C1"
    assert reranked[1].score == pytest.approx(0.25, abs=1e-4)
