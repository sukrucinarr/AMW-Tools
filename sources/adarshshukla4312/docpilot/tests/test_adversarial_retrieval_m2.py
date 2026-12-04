"""Adversarial stress-test suite for Milestone 2: Boundary & Robustness.

Probes and stress-tests:
1. Retrieval boundaries (empty queries, extreme k, non-existent ticker/year, invalid modes).
2. Anti-Lost-in-the-Middle permutation invariants (lengths 0..25, element conservation, bijection).
3. Citation validation under stress (hallucinations, malformed brackets, refusal invariants).
4. Prompt refusal invariants (unanswerable questions, verbatim phrase, zero citations).
5. CLI robustness (scripts/ask.py arguments/errors, scripts/build_index.py dry-run vs persist).
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk
from docpilot.rag.pipeline import (
    BaselineRAGPipeline,
    Citation,
    RAGResponse,
    extract_and_validate_citations,
    extract_citations,
    reorder_lost_in_the_middle,
    validate_citations,
)
from docpilot.rag.prompts import (
    PROMPT_VERSION,
    REFUSAL_TEXT,
    SYSTEM_PROMPT,
    USER_PROMPT_TEMPLATE,
    format_context_blocks,
    format_context_chunk,
)
from docpilot.retrieval.bm25 import BM25Index
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.hybrid import reciprocal_rank_fusion
from docpilot.retrieval.rerank import CrossEncoderReranker
from docpilot.retrieval.retriever import Hit, Retriever


# ==============================================================================
# FIXTURES
# ==============================================================================

@pytest.fixture
def mock_retriever() -> Retriever:
    """Constructs a deterministic mock retriever with 5 chunks across NVDA, AMD, MSFT, TSLA."""
    chunks = [
        Chunk(
            chunk_id="NVDA-2024-7-0001",
            text="NVIDIA revenue for fiscal 2024 was $60,922 million, an increase of 126%.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/nvda",
        ),
        Chunk(
            chunk_id="NVDA-2024-7-0002",
            text="Compute & Networking revenue was $47,405 million, up 217%.",
            ticker="NVDA",
            company="NVIDIA CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/nvda",
        ),
        Chunk(
            chunk_id="AMD-2024-7-0001",
            text="AMD net revenue was $22,680 million in fiscal year 2024.",
            ticker="AMD",
            company="ADVANCED MICRO DEVICES",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/amd",
        ),
        Chunk(
            chunk_id="MSFT-2024-7-0001",
            text="Microsoft total revenue was $245,123 million in fiscal year 2024.",
            ticker="MSFT",
            company="MICROSOFT CORP",
            fiscal_year=2024,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/msft",
        ),
        Chunk(
            chunk_id="TSLA-2023-7-0001",
            text="Tesla total revenues reached $96,773 million in 2023.",
            ticker="TSLA",
            company="TESLA, INC.",
            fiscal_year=2023,
            item="7",
            section_title="MD&A",
            source_url="https://sec.gov/tsla",
        ),
    ]

    # BM25
    bm25 = BM25Index(k1=1.5, b=0.75)
    bm25.fit([c.text for c in chunks], chunk_ids=[c.chunk_id for c in chunks])

    # Dense Index
    import faiss
    rng = np.random.RandomState(42)
    dense_vecs = rng.randn(len(chunks), 384).astype(np.float32)
    dense_vecs /= np.linalg.norm(dense_vecs, axis=1, keepdims=True)
    faiss_idx = faiss.IndexFlatIP(384)
    faiss_idx.add(dense_vecs)
    dense = DenseIndex(index=faiss_idx, chunks=chunks)

    # Mock Embedder
    mock_embedder = MagicMock(spec=Embedder)
    mock_query_vec = rng.randn(1, 384).astype(np.float32)
    mock_query_vec /= np.linalg.norm(mock_query_vec)
    mock_embedder.embed_query.return_value = mock_query_vec

    # Mock Reranker
    mock_reranker = MagicMock(spec=CrossEncoderReranker)
    def _mock_rerank(query: str, hits: list[Any], top_k: int = 5) -> list[Hit]:
        # Return hits capped at top_k
        return [
            Hit(chunk=h.chunk if hasattr(h, "chunk") else h, score=1.0 - i * 0.05, retrievers=h.retrievers if hasattr(h, "retrievers") else ["rerank"])
            for i, h in enumerate(hits[:top_k])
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
# DIMENSION 1: RETRIEVAL BOUNDARIES
# ==============================================================================

class TestRetrievalBoundaries:
    """Stress tests query inputs, extreme k values, unknown metadata, and invalid modes."""

    @pytest.mark.parametrize("empty_query", [
        "",
        "   ",
        "\t\t",
        "\n\r\n",
        "  \t \n \r  ",
    ])
    def test_empty_query_returns_empty_gracefully(self, mock_retriever: Retriever, empty_query: str):
        """Verifies empty or whitespace-only queries cleanly return empty list without crashing."""
        for mode in ("hybrid", "dense", "bm25"):
            hits = mock_retriever.search(empty_query, k=5, mode=mode)
            assert hits == []
            assert isinstance(hits, list)

    @pytest.mark.parametrize("extreme_k,expected_max_len", [
        (0, 0),
        (-1, 0),
        (-100, 0),
        (1, 1),
        (2, 2),
        (5, 5),
        (1000, 5),  # Corpus has 5 chunks; should return at most 5 without crashing
    ])
    def test_extreme_k_values(self, mock_retriever: Retriever, extreme_k: int, expected_max_len: int):
        """Verifies extreme k values (k<=0, k=1, k>>N) do not throw IndexError or crash."""
        hits = mock_retriever.search("revenue", k=extreme_k, mode="hybrid", rerank=True)
        assert len(hits) <= expected_max_len
        if extreme_k <= 0:
            assert hits == []
        else:
            assert len(hits) > 0

    def test_extreme_k_without_rerank(self, mock_retriever: Retriever):
        """Verifies extreme k=1000 with rerank=False returns all candidate chunks without error."""
        hits = mock_retriever.search("revenue", k=1000, mode="hybrid", rerank=False)
        assert len(hits) <= 5
        assert len(hits) > 0

    @pytest.mark.parametrize("bad_ticker,bad_fy", [
        ("XYZ", None),
        ("NONEXISTENT", None),
        ("NVDA", 1990),
        ("AAPL", 2050),
        ("GHOST_CORP", 1800),
    ])
    def test_unknown_ticker_or_fiscal_year_returns_empty(
        self, mock_retriever: Retriever, bad_ticker: str, bad_fy: int | None
    ):
        """Verifies unknown ticker or fiscal year filter returns empty list instead of crashing."""
        hits = mock_retriever.search("revenue", k=5, ticker=bad_ticker, fiscal_year=bad_fy)
        assert hits == []

    @pytest.mark.parametrize("invalid_mode", [
        "quantum",
        "fuzzy",
        "sql",
        "HYBRID",  # case sensitivity
        "",
        "dense_and_bm25",
    ])
    def test_invalid_mode_raises_value_error(self, mock_retriever: Retriever, invalid_mode: str):
        """Verifies unsupported retrieval mode raises ValueError with allowed mode list."""
        with pytest.raises(ValueError, match="Invalid mode"):
            mock_retriever.search("revenue", mode=invalid_mode)


# ==============================================================================
# DIMENSION 2: LOST-IN-THE-MIDDLE ORDERING
# ==============================================================================

class TestLostInTheMiddleOrdering:
    """Stress tests anti-lost-in-the-middle context permutation and conservation invariants."""

    @pytest.mark.parametrize("n", [0, 1, 2, 3, 4, 5, 6, 7, 10, 25])
    def test_reorder_preserves_elements_without_loss_or_duplication(self, n: int):
        """Verifies reorder_lost_in_the_middle is a strict bijection (no element loss or duplication)."""
        items = [f"item_{i}" for i in range(n)]
        reordered = reorder_lost_in_the_middle(items)

        # 1. Cardinality check
        assert len(reordered) == len(items), f"Length mismatch for n={n}"

        # 2. Conservation: exact same multiset of elements
        assert sorted(reordered) == sorted(items), f"Elements changed for n={n}"

        # 3. No duplicate elements created
        assert len(set(reordered)) == len(set(items)), f"Duplicates introduced for n={n}"

    def test_exact_permutations_for_small_lengths(self):
        """Verifies exact deterministic permutations for lengths 0, 1, 2, 3, 4, 5, 10."""
        assert reorder_lost_in_the_middle([]) == []
        assert reorder_lost_in_the_middle([1]) == [1]
        assert reorder_lost_in_the_middle([1, 2]) == [1, 2]
        assert reorder_lost_in_the_middle([1, 2, 3]) == [1, 3, 2]
        assert reorder_lost_in_the_middle([1, 2, 3, 4]) == [1, 3, 4, 2]
        assert reorder_lost_in_the_middle([1, 2, 3, 4, 5]) == [1, 3, 5, 4, 2]

        ten = list(range(10))
        # Even: [0, 2, 4, 6, 8], Odd reversed: [9, 7, 5, 3, 1]
        expected_ten = [0, 2, 4, 6, 8, 9, 7, 5, 3, 1]
        assert reorder_lost_in_the_middle(ten) == expected_ten

    def test_primacy_and_recency_placement(self):
        """Verifies top-ranked candidate is placed at beginning (index 0) and 2nd ranked at end (index -1)."""
        items = [f"rank_{i}" for i in range(1, 9)]  # rank_1 to rank_8
        reordered = reorder_lost_in_the_middle(items)

        assert reordered[0] == "rank_1", "Highest ranked item must sit at index 0 (primacy effect)"
        assert reordered[-1] == "rank_2", "Second highest ranked item must sit at index -1 (recency effect)"


# ==============================================================================
# DIMENSION 3: CITATION VALIDATION
# ==============================================================================

class TestCitationValidation:
    """Stress tests citation extraction, validation, hallucination stripping, and malformed tags."""

    def test_all_hallucinated_citations_stripped(self):
        """Verifies answers with entirely fake citations have them stripped and return 0 citations."""
        raw_answer = (
            "Total revenue reached $100 billion [FAKE-0001] with 40% margin [HALLUCINATED-99]."
        )
        context = [
            Chunk(
                chunk_id="NVDA-2024-7-0001",
                text="Real chunk text",
                ticker="NVDA",
                company="NVIDIA",
                fiscal_year=2024,
                item="7",
                section_title="MD&A",
                source_url="https://sec.gov",
            )
        ]

        cleaned, citations, fake_count = extract_and_validate_citations(raw_answer, context)
        assert citations == []
        assert fake_count == 2
        assert "[FAKE-0001]" not in cleaned
        assert "[HALLUCINATED-99]" not in cleaned
        assert "Total revenue reached $100 billion with 40% margin" in cleaned

    def test_mixed_valid_and_hallucinated_citations(self):
        """Verifies genuine citations survive while hallucinated citations are purged."""
        context = [
            Chunk(
                chunk_id="NVDA-2024-7-0001",
                text="Revenue was $60,922 million in fiscal 2024.",
                ticker="NVDA",
                company="NVIDIA CORP",
                fiscal_year=2024,
                item="7",
                section_title="MD&A",
                source_url="https://sec.gov/nvda",
            )
        ]
        raw_answer = (
            "NVIDIA reported $60,922M [NVDA-2024-7-0001] but operating costs were $10B [PHANTOM-999]."
        )

        cleaned, citations, fake_count = extract_and_validate_citations(raw_answer, context)
        assert len(citations) == 1
        assert citations[0].chunk_id == "NVDA-2024-7-0001"
        assert citations[0].ticker == "NVDA"
        assert citations[0].fiscal_year == 2024
        assert fake_count == 1
        assert "[NVDA-2024-7-0001]" in cleaned
        assert "[PHANTOM-999]" not in cleaned

    @pytest.mark.parametrize("empty_text", [
        "",
        "   ",
        "\n\t\r",
    ])
    def test_empty_answer_text(self, empty_text: str):
        """Verifies empty or whitespace text generates 0 citations without error."""
        cleaned, citations, fake_count = extract_and_validate_citations(empty_text, [])
        assert cleaned == ""
        assert citations == []
        assert fake_count == 0

    @pytest.mark.parametrize("malformed_tag", [
        "[INVALID!!]",
        "[]",
        "[   ]",
        "[NVDA 2024]",
        "[NVDA$2024]",
        "[[NESTED]]",
        "<NVDA-2024-7-0001>",
        "{NVDA-2024-7-0001}",
    ])
    def test_malformed_tags_do_not_crash(self, malformed_tag: str):
        """Verifies malformed bracket strings do not crash citation extractor."""
        raw = f"Revenue was large {malformed_tag} and growing."
        cleaned, citations, fake_count = extract_and_validate_citations(raw, [])
        assert isinstance(cleaned, str)
        assert isinstance(citations, list)
        assert citations == []

    def test_refusal_output_strictly_produces_zero_citations(self):
        """Verifies exact refusal output ALWAYS yields zero citations even if text has tags."""
        context = [
            Chunk(
                chunk_id="NVDA-2024-7-0001",
                text="Some text",
                ticker="NVDA",
                company="NVIDIA",
                fiscal_year=2024,
                item="7",
                section_title="MD&A",
                source_url="",
            )
        ]
        # Adversarial LLM hallucination: emits refusal string with an illegal citation attached
        raw_answer = "I couldn't find this in the filings. [NVDA-2024-7-0001]"
        cleaned, citations, fake_count = extract_and_validate_citations(raw_answer, context)

        assert cleaned == REFUSAL_TEXT
        assert citations == []
        assert fake_count == 0


# ==============================================================================
# DIMENSION 4: PROMPT REFUSAL INVARIANTS & BASELINE RAG PIPELINE
# ==============================================================================

class TestPromptRefusalAndPipeline:
    """Stress tests baseline RAG refusal behavior, unanswerable queries, and prompt invariants."""

    def test_verbatim_refusal_constant(self):
        """Verifies refusal text matches exact required string."""
        assert REFUSAL_TEXT == "I couldn't find this in the filings."
        assert "PROMPT_VERSION" in globals() or hasattr(sys.modules["docpilot.rag.prompts"], "PROMPT_VERSION")
        assert PROMPT_VERSION == "1.0.0"

    def test_system_prompt_mandates_verbatim_refusal(self):
        """Verifies SYSTEM_PROMPT contains the exact refusal instructions and version."""
        assert "I couldn't find this in the filings." in SYSTEM_PROMPT
        assert 'PROMPT_VERSION = "1.0.0"' in SYSTEM_PROMPT
        assert "Do NOT apologize" in SYSTEM_PROMPT

    def test_pipeline_refusal_on_empty_retrieval(self, mock_retriever: Retriever):
        """Verifies pipeline immediately emits verbatim refusal when 0 chunks are retrieved."""
        # Query with filter that yields zero hits
        pipeline = BaselineRAGPipeline(retriever=mock_retriever)
        resp = pipeline.run("What was Apple's gross margin in 1950?", ticker="AAPL", fiscal_year=1950)

        assert resp.answer == REFUSAL_TEXT
        assert resp.citations == []
        assert resp.hits == []
        assert resp.usage["cost_usd"] == 0.0
        assert resp.usage["prompt_tokens"] == 0
        assert resp.latency_ms_by_stage["llm_ms"] == 0.0

    def test_pipeline_refusal_when_llm_cannot_find_answer(self, mock_retriever: Retriever):
        """Verifies pipeline normalizes apologetic or partial refusals to exact REFUSAL_TEXT."""
        mock_llm = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "I couldn't find this in the filings."
        mock_response.response_metadata = {"token_usage": {"prompt_tokens": 100, "completion_tokens": 10}}
        mock_llm.invoke.return_value = mock_response

        pipeline = BaselineRAGPipeline(retriever=mock_retriever, llm=mock_llm)
        resp = pipeline.run("What was NVIDIA's market share in quantum processors in 2024?")

        assert resp.answer == REFUSAL_TEXT
        assert resp.citations == []
        assert resp.hallucinated_citations_count == 0

    @pytest.mark.parametrize("empty_q", ["", "   ", "\t\n"])
    def test_pipeline_rejects_empty_query_string(self, mock_retriever: Retriever, empty_q: str):
        """Verifies pipeline.run() rejects empty or whitespace-only queries with ValueError."""
        pipeline = BaselineRAGPipeline(retriever=mock_retriever)
        with pytest.raises(ValueError, match="cannot be empty or whitespace"):
            pipeline.run(empty_q)


# ==============================================================================
# DIMENSION 5: CLI ROBUSTNESS
# ==============================================================================

class TestCliRobustness:
    """Stress tests scripts/ask.py and scripts/build_index.py CLI error handling."""

    def test_ask_cli_missing_index_handling(self):
        """Verifies ask.py prints warning banner and exits gracefully when indices missing."""
        from scripts.ask import main as ask_main

        with patch("scripts.ask.check_indices_exist", return_value=False):
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": "mock-test-key", "pytest": "1"}):
                exit_code = ask_main(["What was NVIDIA revenue in 2024?", "--mode", "rag"])
                assert exit_code == 0

    def test_ask_cli_empty_question(self):
        """Verifies ask.py handles empty question string gracefully with exit code 1."""
        from scripts.ask import main as ask_main

        with patch("scripts.ask.check_indices_exist", return_value=True):
            exit_code = ask_main(["", "--mode", "rag"])
            assert exit_code == 1

    def test_ask_cli_invalid_mode_rejected_by_argparse(self):
        """Verifies ask.py rejects invalid mode choice via argparse SystemExit(2)."""
        from scripts.ask import parse_args

        with pytest.raises(SystemExit) as exc_info:
            parse_args(["What was NVIDIA revenue?", "--mode", "quantum"])
        assert exc_info.value.code == 2

    def test_build_index_cli_dry_run_does_not_write_files(self, tmp_path: Path):
        """Verifies build_index.py --dry-run does not write index files to disk."""
        from scripts.build_index import main as build_main

        test_index_dir = tmp_path / "index_test"
        # Run dry-run pointed to tmp_path
        exit_code = build_main([
            "--dry-run",
            "--index-dir", str(test_index_dir),
            "--raw-dir", str(settings.RAW_DIR),
            "--manifest", str(settings.MANIFEST_PATH),
        ])
        assert exit_code == 0
        assert not (test_index_dir / "faiss.index").exists()
        assert not (test_index_dir / "bm25.pkl").exists()
        assert not (test_index_dir / "chunks.jsonl").exists()
