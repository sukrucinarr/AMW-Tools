"""Unit Tests for Unified Retriever Facade.

Verifies retrieval modes (hybrid, dense, bm25), reranking toggle,
metadata filtering, timing telemetry recording, and invalid mode rejection.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from docpilot.ingest.chunking import Chunk
from docpilot.retrieval.bm25 import BM25Index
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.rerank import CrossEncoderReranker
from docpilot.retrieval.retriever import Hit, Retriever


def _build_test_chunks() -> list[Chunk]:
    return [
        Chunk(
            chunk_id="NVDA-2024-7-0001",
            text="Total revenue was $60,922 million, up 126%. Data Center revenue reached $47,525 million.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/nvda",
        ),
        Chunk(
            chunk_id="NVDA-2024-7-0002",
            text="Gaming revenue was $10,447 million in fiscal 2024. Gross margin reached 72.7%.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/nvda",
        ),
        Chunk(
            chunk_id="AMD-2024-7-0001",
            text="AMD Data Center revenue was $11,540 million in 2024. R&D spending was $5,819 million.",
            ticker="AMD",
            company="ADVANCED MICRO DEVICES",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/amd",
        ),
        Chunk(
            chunk_id="MSFT-2024-7-0001",
            text="Microsoft Intelligent Cloud revenue grew 20% to $105,362 million.",
            ticker="MSFT",
            company="MICROSOFT CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/msft",
        ),
        Chunk(
            chunk_id="TSLA-2023-7-0001",
            text="Total automotive revenues were $82,419 million in fiscal 2023.",
            ticker="TSLA",
            company="TESLA, INC.",
            fiscal_year=2023,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/tsla",
        ),
    ]


@pytest.fixture
def test_retriever():
    """Builds an in-memory Retriever with mocked embedding and reranker models."""
    chunks = _build_test_chunks()

    # 1. BM25
    bm25 = BM25Index(k1=1.5, b=0.75)
    bm25.fit([c.text for c in chunks], chunk_ids=[c.chunk_id for c in chunks])

    # 2. Mock Embedder
    mock_embedder = MagicMock(spec=Embedder)
    # Return normalized mock vector
    rng = np.random.RandomState(42)
    mock_vec = rng.randn(1, 384).astype(np.float32)
    mock_vec /= np.linalg.norm(mock_vec)
    mock_embedder.embed_query.return_value = mock_vec

    # 3. DenseIndex with synthetic vectors
    dense_vecs = rng.randn(len(chunks), 384).astype(np.float32)
    dense_vecs /= np.linalg.norm(dense_vecs, axis=1, keepdims=True)
    import faiss
    faiss_idx = faiss.IndexFlatIP(384)
    faiss_idx.add(dense_vecs)
    dense = DenseIndex(index=faiss_idx, chunks=chunks)

    # 4. Mock Reranker
    mock_reranker = MagicMock(spec=CrossEncoderReranker)
    # Simple pass-through returning top-k
    def _mock_rerank(query, hits, top_k=5):
        # Sort descending by text length as a deterministic proxy
        sorted_hits = sorted(hits, key=lambda h: len(h.chunk.text), reverse=True)
        return [
            Hit(chunk=h.chunk, score=0.99 - i * 0.1, retrievers=h.retrievers)
            for i, h in enumerate(sorted_hits[:top_k])
        ]
    mock_reranker.rerank.side_effect = _mock_rerank

    return Retriever(
        dense_index=dense,
        bm25_index=bm25,
        reranker=mock_reranker,
        embedder=mock_embedder,
        auto_load=False,
    )


# ==============================================================================
# MODE DISPATCH TESTS
# ==============================================================================

def test_retriever_hybrid_mode(test_retriever):
    """Verifies hybrid mode executes both dense and BM25 search, fusing results via RRF."""
    hits = test_retriever.search("NVIDIA Data Center revenue", k=3, mode="hybrid", rerank=True)
    assert len(hits) <= 3
    assert len(hits) > 0
    assert all(isinstance(h, Hit) for h in hits)

    # Check that provenance reflects retrieval
    assert any("dense" in h.retrievers or "bm25" in h.retrievers for h in hits)

    # Verify telemetry populated
    telem = test_retriever.last_telemetry
    assert telem["dense_ms"] >= 0.0
    assert telem["bm25_ms"] >= 0.0
    assert telem["rrf_ms"] >= 0.0
    assert telem["rerank_ms"] >= 0.0
    assert telem["total_ms"] > 0.0


def test_retriever_dense_only_mode(test_retriever):
    """Verifies dense-only mode queries FAISS and sets retrievers=['dense']."""
    hits = test_retriever.search("revenue", k=2, mode="dense", rerank=False)
    assert len(hits) <= 2
    assert all(h.retrievers == ["dense"] for h in hits)


def test_retriever_bm25_only_mode(test_retriever):
    """Verifies bm25-only mode queries BM25 and sets retrievers=['bm25']."""
    hits = test_retriever.search("Intelligent Cloud", k=2, mode="bm25", rerank=False)
    assert len(hits) <= 2
    assert any(h.chunk.ticker == "MSFT" for h in hits)
    assert all(h.retrievers == ["bm25"] for h in hits)


def test_retriever_invalid_mode_raises_value_error(test_retriever):
    """Verifies unknown retrieval mode raises ValueError."""
    with pytest.raises(ValueError, match="Invalid mode 'quantum'"):
        test_retriever.search("query", mode="quantum")


# ==============================================================================
# METADATA FILTERING TESTS
# ==============================================================================

def test_retriever_metadata_filtering_ticker(test_retriever):
    """Verifies retriever strictly respects ticker symbol filtering."""
    hits = test_retriever.search("revenue", k=5, mode="hybrid", ticker="NVDA")
    assert len(hits) > 0
    assert all(h.chunk.ticker == "NVDA" for h in hits)


def test_retriever_metadata_filtering_fiscal_year(test_retriever):
    """Verifies retriever strictly respects fiscal year filtering."""
    hits = test_retriever.search("automotive revenue", k=5, mode="hybrid", fiscal_year=2023)
    assert len(hits) > 0
    assert all(h.chunk.fiscal_year == 2023 for h in hits)


def test_retriever_metadata_filtering_zero_matches(test_retriever):
    """Verifies retriever returns empty list when metadata filter matches zero chunks."""
    hits = test_retriever.search("revenue", k=5, ticker="NONEXISTENT_TICKER")
    assert hits == []


# ==============================================================================
# RERANK TOGGLE & TELEMETRY TESTS
# ==============================================================================

def test_retriever_rerank_disabled(test_retriever):
    """Verifies rerank=False bypasses neural cross-encoder and sets rerank_ms=0.0."""
    hits = test_retriever.search("Data Center", k=3, rerank=False)
    assert len(hits) <= 3
    assert test_retriever.last_telemetry["rerank_ms"] == 0.0


def test_retriever_empty_query_returns_empty(test_retriever):
    """Verifies empty or whitespace-only query returns empty list without error."""
    assert test_retriever.search("") == []
    assert test_retriever.search("   \n\t  ") == []
    assert test_retriever.search("query", k=0) == []
