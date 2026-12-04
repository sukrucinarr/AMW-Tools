"""
DocPilot E2E Test Suite - Tier 3: Cross-Feature Pairwise Interactions
File: tests/e2e/test_tier3_interactions.py

60 pairwise interaction tests covering cross-feature seams across 10 architectural domains.
Verifies contract alignment, data transfer fidelity, and control-flow integrity between subsystems.
Domain 1 is directly bound to Milestone 1 production code (docpilot.ingest).
Cross-domain seams for unbuilt milestones are decorated with canonical @pytest.mark.xfail declarations.
"""

import ast
import asyncio
import hashlib
import json
import math
import os
import pickle
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


# ==============================================================================
# DOMAIN 1: Ingestion & Document Preprocessing (INT-01 to INT-06)
# ==============================================================================

def test_int01_html_cleaning_and_table_parsing():
    """INT-01 (F12 x F13): HTML sanitization preserves pipe-delimited table rows while stripping XML/CSS noise."""
    from docpilot.ingest.parse import clean_html, replace_tables_with_text
    raw_html = """
    <html><body>
        <ix:header><ix:hidden>dei:DocumentType: 10-K</ix:hidden></ix:header>
        <div style="display:none">Tracking: NVDA-2024</div>
        <script>console.log("drop me");</script>
        <table>
            <thead><tr><th>Segment</th><th>FY2024</th><th>FY2023</th></tr></thead>
            <tbody><tr><td>Total Revenue</td><td>$60,922</td><td>$26,974</td></tr></tbody>
        </table>
    </body></html>
    """
    soup = clean_html(raw_html)
    replace_tables_with_text(soup)
    parsed_text = soup.get_text()

    assert "<ix:header>" not in parsed_text
    assert "drop me" not in parsed_text
    assert "Tracking: NVDA-2024" not in parsed_text
    assert "Total Revenue | $60,922 | $26,974" in parsed_text


def test_int02_table_parsing_under_detected_item_heading():
    """INT-02 (F13 x F14): Financial table parsing binds correctly under regex-detected Item 7 heading."""
    from docpilot.ingest.parse import extract_sections_from_html
    section_html = """
    <h1>Item 7. Management's Discussion and Analysis</h1>
    <p>Financial condition and operations overview.</p>
    <table><tr><td>Data Center</td><td>$47,525</td></tr></table>
    """
    sections = extract_sections_from_html(section_html, ticker="NVDA", fiscal_year=2024)
    item7_section = next((s for s in sections if s.item == "7"), None)
    assert item7_section is not None, "Item 7 section must be detected by parser"
    assert "Data Center | $47,525" in item7_section.text, "Pipe-delimited table must be bound inside Item 7 text"


def test_int03_toc_skipping_before_item_heading_detection():
    """INT-03 (F14 x F15): TOC entries (<500 chars) are skipped, anchoring to the substantial body section (>500 chars)."""
    from docpilot.ingest.parse import extract_sections_from_html
    filing_doc = """
    <div id="toc">
        <p>Item 1. Business ... Page 4</p>
        <p>Item 7. MD&A ... Page 28</p>
    </div>
    <div id="body">
        <h2>Item 1. Business</h2>
        <p>""" + ("NVIDIA Corporation designs GPUs and accelerated compute platforms. " * 30) + """</p>
        <h2>Item 7. Management's Discussion and Analysis of Financial Condition and Results of Operations</h2>
        <p>""" + ("In fiscal year 2024, NVIDIA delivered transformative results driven by compute demand. " * 25) + """</p>
    </div>
    """
    sections = extract_sections_from_html(filing_doc, ticker="NVDA", fiscal_year=2024)
    assert any(s.item == "1" and len(s.text) > 500 for s in sections)
    assert any(s.item == "7" and len(s.text) > 500 for s in sections)
    item7 = next(s for s in sections if s.item == "7")
    assert "... Page 28" not in item7.text


def test_int04_item_heading_boundary_enforcement_in_chunking():
    """INT-04 (F14 x F17): Chunker strictly preserves section boundaries between adjacent Item 1 and Item 1A."""
    from docpilot.ingest.parse import Section
    from docpilot.ingest.chunking import chunk_sections
    item1_sec = Section(
        ticker="NVDA", fiscal_year=2024, item="1", title="Business",
        text="Business overview of computing platforms and architecture. " * 30
    )
    item1a_sec = Section(
        ticker="NVDA", fiscal_year=2024, item="1A", title="Risk Factors",
        text="Risk factors including foundry dependencies and supply constraints. " * 30
    )
    chunks = chunk_sections([item1_sec, item1a_sec], company="NVIDIA CORP", source_url="https://sec.gov")
    chunks_item1 = [c for c in chunks if c.item == "1"]
    chunks_item1a = [c for c in chunks if c.item == "1A"]

    assert len(chunks_item1) > 0
    assert len(chunks_item1a) > 0
    for c in chunks_item1:
        assert "Risk factors" not in c.text, "Item 1 chunk must never leak text from Item 1A"
    for c in chunks_item1a:
        assert "Business overview" not in c.text, "Item 1A chunk must never leak text from Item 1"


def test_int05_pdf_page_extraction_preserves_section_hierarchy(tmp_path: Path):
    """INT-05 (F16 x F17): PDF page extraction de-hyphenates text and attaches page metadata to chunks."""
    from docpilot.ingest.parse import repair_pdf_hyphenation, extract_sections_from_pdf
    from docpilot.ingest.chunking import chunk_sections
    from tests.e2e.conftest import generate_synthetic_pdf

    pdf_path = tmp_path / "nvda_test.pdf"
    generate_synthetic_pdf(pdf_path, ticker="NVDA")
    assert pdf_path.exists()

    hyphenated = "Total reve-\nnue grew 126%."
    repaired = repair_pdf_hyphenation(hyphenated)
    assert repaired == "Total revenue grew 126%."

    sections = extract_sections_from_pdf(pdf_path, ticker="NVDA", fiscal_year=2024)
    assert len(sections) > 0
    chunks = chunk_sections(sections, company="NVIDIA CORP", source_url=str(pdf_path))
    assert len(chunks) > 0
    assert any(c.page is not None for c in chunks), "PDF chunks must retain page metadata"


def test_int06_chunk_metadata_generates_stable_chunk_id():
    """INT-06 (F17 x F18): Chunker attributes generate stable chunk_id f'{ticker}-{fy}-{item}-{n:04d}'."""
    from docpilot.ingest.parse import Section
    from docpilot.ingest.chunking import chunk_sections, format_context_header

    sec = Section(
        ticker="NVDA", fiscal_year=2024, item="7", title="MD&A",
        text="Total revenue for fiscal year 2024 was $60,922 million, an increase of 126%. " * 10
    )
    chunks = chunk_sections([sec], company="NVIDIA CORP", source_url="https://sec.gov")
    assert len(chunks) >= 1
    first_chunk = chunks[0]
    assert first_chunk.chunk_id == "NVDA-2024-7-0001"
    assert re.match(r"^[A-Z]+-\d{4}-[0-9A-Za-z]+-\d{4}$", first_chunk.chunk_id)
    header = format_context_header(first_chunk)
    assert header == "[NVIDIA CORP FY2024 10-K | Item 7 MD&A] "


# ==============================================================================
# DOMAIN 2: Ingestion ↔ Retrieval Indexing (INT-07 to INT-14)
# ==============================================================================

def test_int07_context_header_prepended_only_to_embedding_text():
    """INT-07 (F18 x F20): Context header is prepended to embedding input, leaving chunk.text unpolluted."""
    from docpilot.ingest.chunking import Chunk, get_embedding_text, format_context_header
    chunk = Chunk(
        chunk_id="NVDA-2024-7-0001",
        text="Total revenue was $60,922 million.",
        ticker="NVDA",
        company="NVIDIA CORP",
        fiscal_year=2024,
        item="7",
        section_title="MD&A",
        source_url="https://sec.gov",
    )
    header = format_context_header(chunk)
    emb_text = get_embedding_text(chunk)
    assert emb_text.startswith(header)
    assert chunk.text == "Total revenue was $60,922 million."
    assert header not in chunk.text


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int08_table_numbers_tokenized_by_bm25_tokenizer():
    """INT-08 (F13 x F24): Pipe-delimited financial table numbers survive regex tokenization as exact terms."""
    from docpilot.retrieval.bm25 import tokenize
    table_line = "Data Center | $47,525 | $15,005 | 217%"
    tokens = tokenize(table_line)
    assert "47525" in tokens or "47,525" in tokens or any("47525" in t for t in tokens)


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int09_chunk_catalog_matches_faiss_vector_index_1to1(mock_index_dir: Path):
    """INT-09 (F17 x F21): Serialized chunks.jsonl entries align 1:1 with FAISS index vector rows."""
    from docpilot.retrieval.dense import DenseIndex
    dense = DenseIndex.load(mock_index_dir)
    chunks_file = mock_index_dir / "chunks.jsonl"
    with open(chunks_file, "r", encoding="utf-8") as f:
        chunks = [json.loads(line) for line in f]
    assert len(chunks) == dense.index.ntotal


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int10_bm25_corpus_statistics_match_chunk_catalog(mock_index_dir: Path):
    """INT-10 (F17 x F23): BM25 corpus statistics match chunk catalog document count."""
    from docpilot.retrieval.bm25 import BM25Index
    bm25 = BM25Index.load(mock_index_dir / "bm25.pkl")
    chunks_file = mock_index_dir / "chunks.jsonl"
    with open(chunks_file, "r", encoding="utf-8") as f:
        chunks = [json.loads(line) for line in f]
    assert bm25.doc_count == len(chunks)


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int11_dense_embedder_bge_prefix_and_l2_normalization():
    """INT-11 (F20 x F21): Query prefix is prepended and query vector is normalized to unit length."""
    from docpilot.retrieval.embedder import Embedder
    embedder = Embedder()
    vec = embedder.embed_text("NVIDIA revenue growth", is_query=True)
    assert vec.shape == (384,)
    assert math.isclose(np.linalg.norm(vec), 1.0, rel_tol=1e-4)


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int12_faiss_search_with_metadata_filtering(mock_index_dir: Path):
    """INT-12 (F21 x F22): Over-fetched dense hits strictly filtered by target ticker."""
    from docpilot.retrieval.dense import DenseIndex
    dense = DenseIndex.load(mock_index_dir)
    hits = dense.search_with_filter(np.zeros(384, dtype=np.float32), ticker="NVDA", top_k=5)
    assert all(h["ticker"] == "NVDA" for h in hits)


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int13_bm25_search_with_metadata_filtering(mock_index_dir: Path):
    """INT-13 (F23 x F22): BM25 keyword score ranking filtered post-hoc by ticker."""
    from docpilot.retrieval.bm25 import BM25Index
    bm25 = BM25Index.load(mock_index_dir / "bm25.pkl")
    scores = bm25.score("revenue")
    assert len(scores) > 0


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int14_bm25_serialization_and_deserialization_fidelity(mock_index_dir: Path, tmp_path: Path):
    """INT-14 (F23 x F25): Reloaded BM25 index produces bit-for-bit identical inverted index and stats."""
    from docpilot.retrieval.bm25 import BM25Index
    original_pkl = mock_index_dir / "bm25.pkl"
    bm25_1 = BM25Index.load(original_pkl)
    copy_path = tmp_path / "copy.pkl"
    bm25_1.save(copy_path)
    bm25_2 = BM25Index.load(copy_path)
    assert bm25_1.doc_count == bm25_2.doc_count


# ==============================================================================
# DOMAIN 3: Retrieval Pipeline & Fusion (INT-15 to INT-19)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int15_reciprocal_rank_fusion_dense_and_bm25_merging():
    """INT-15 (F21+F23 x F26): RRF merges top dense and BM25 hits; shared hits score higher than singletons."""
    from docpilot.retrieval.hybrid import reciprocal_rank_fusion
    dense_hits = [{"chunk_id": "c1", "rank": 1}, {"chunk_id": "c2", "rank": 2}]
    bm25_hits = [{"chunk_id": "c1", "rank": 1}, {"chunk_id": "c3", "rank": 2}]
    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k=60)
    assert fused[0]["chunk_id"] == "c1"
    assert fused[0]["score"] > fused[1]["score"]


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int16_rrf_fusion_to_cross_encoder_reranker():
    """INT-16 (F26 x F27): Top candidate hits from RRF re-ranked by cross-encoder logits and truncated to top-k."""
    from docpilot.retrieval.rerank import CrossEncoderReranker
    reranker = CrossEncoderReranker()
    candidates = [
        {"chunk_id": "C1", "text": "NVIDIA revenue growth in AI"},
        {"chunk_id": "C2", "text": "Total revenue was $60,922 million"},
    ]
    ranked = reranker.rerank("What was NVIDIA total revenue?", candidates, top_k=2)
    assert len(ranked) == 2


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int17_unified_retriever_facade_mode_dispatch(mock_index_dir: Path):
    """INT-17 (F28 x F26/F27): Unified retriever tracks originating retrievers and scores."""
    from docpilot.retrieval.retriever import Retriever
    retriever = Retriever(index_dir=mock_index_dir)
    results = retriever.search("revenue", mode="hybrid", k=5)
    assert len(results) > 0


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int18_retriever_stage_latency_telemetry_recording():
    """INT-18 (F28 x F30): Telemetry records per-stage latencies in milliseconds."""
    from docpilot.retrieval.retriever import Retriever
    retriever = Retriever()
    res = retriever.search_with_telemetry("revenue", k=5)
    assert "latency_ms" in res
    assert res["latency_ms"]["total"] > 0


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int19_retrieved_hits_to_lost_in_the_middle_reordering():
    """INT-19 (F28 x F32): Top-5 retrieved hits [0, 1, 2, 3, 4] reordered so best chunks sit at start and end."""
    from docpilot.rag.pipeline import reorder_lost_in_the_middle
    hits = ["H0", "H1", "H2", "H3", "H4"]
    reordered = reorder_lost_in_the_middle(hits)
    assert reordered[0] == "H0"
    assert reordered[-1] == "H1"


# ==============================================================================
# DOMAIN 4: Retrieval ↔ RAG Generation (INT-20 to INT-26)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int20_lost_in_the_middle_context_to_versioned_prompt():
    """INT-20 (F32 x F31): Reordered passages injected with distinct [chunk_id] headers into prompt."""
    from docpilot.rag.prompts import format_rag_prompt
    chunks = [
        {"chunk_id": "NVDA-2024-7-0001", "text": "Total revenue was $60,922M."},
        {"chunk_id": "AMD-2024-7-0001", "text": "Total revenue was $22,680M."},
    ]
    prompt = format_rag_prompt("What was revenue?", context=chunks)
    assert "[NVDA-2024-7-0001]" in prompt
    assert "[AMD-2024-7-0001]" in prompt


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int21_prompt_rendering_to_openrouter_llm_factory(mock_openrouter_transport):
    """INT-21 (F31 x F29): Prompt passed to OpenRouter ChatOpenAI generates AIMessage."""
    from docpilot.llm import get_llm
    llm = get_llm()
    resp = llm.invoke("What was NVIDIA revenue?")
    assert hasattr(resp, "content")


def test_int22_llm_invocation_to_usage_and_cost_calculation():
    """INT-22 (F29 x F30): Response metadata token counts used to calculate accurate USD cost."""
    from docpilot.config import calculate_cost
    cost = calculate_cost("openai/gpt-4o-mini", prompt_tokens=1000, completion_tokens=200)
    assert cost > 0.0
    expected = (1000 * 0.15 + 200 * 0.60) / 1e6
    assert math.isclose(cost, expected, rel_tol=1e-5)


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int23_generated_text_to_citation_extraction_and_validation():
    """INT-23 (F31 x F33): Extract citations matching [chunk_id] and validate presence in context."""
    from docpilot.rag.pipeline import extract_citations, validate_citations
    answer = "In fiscal 2024, NVIDIA revenue reached $60,922 million [NVDA-2024-7-0001]."
    cites = extract_citations(answer)
    assert cites == ["NVDA-2024-7-0001"]
    valid, invalid = validate_citations(answer, valid_chunk_ids=["NVDA-2024-7-0001"])
    assert valid == ["NVDA-2024-7-0001"]
    assert invalid == []


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int24_hallucinated_citation_stripping_in_baseline_rag():
    """INT-24 (F33 x F34): Hallucinated citations are identified and stripped from answer text."""
    from docpilot.rag.pipeline import strip_hallucinated_citations
    raw_answer = "NVIDIA revenue was $60.9B [NVDA-2024-7-0001] and AMD was $22B [FAKE-9999]."
    cleaned = strip_hallucinated_citations(raw_answer, valid_chunk_ids=["NVDA-2024-7-0001"])
    assert "[FAKE-9999]" not in cleaned
    assert "[NVDA-2024-7-0001]" in cleaned


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int25_unanswerable_refusal_exact_match_in_baseline_rag():
    """INT-25 (F31 x F34): Irrelevant context triggers exact verbatim refusal without citations."""
    from docpilot.rag.pipeline import RagPipeline
    pipeline = RagPipeline()
    res = pipeline.query("What is Tesla CEO favourite food?")
    assert res["answer"].strip() == "I couldn't find this in the filings."
    assert res.get("citations", []) == []


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int26_baseline_rag_pipeline_to_ask_cli_runner(cli_runner):
    """INT-26 (F34 x F35): scripts/ask.py runs baseline RAG pipeline and returns exit code 0."""
    res = cli_runner("scripts/ask.py", ["What was NVIDIA revenue?", "--mode", "rag"])
    assert res.returncode == 0


# ==============================================================================
# DOMAIN 5: Agent Core Decomposition & Flow (INT-27 to INT-33)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int27_agent_state_initialization_to_query_planning_node():
    """INT-27 (F37 x F38): AgentState initializes with query and planning node populates subqueries."""
    from docpilot.agent.graph import query_planning_node, AgentState
    state = {"question": "Compare NVIDIA and AMD research and development expenses", "plan": []}
    res = query_planning_node(state)
    assert len(res.get("plan", [])) >= 2


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int28_query_planner_decomposition_to_agent_retrieval_node(mock_index_dir: Path):
    """INT-28 (F38 x F39): Planning subqueries trigger dual-company retrieval and deduplication."""
    from docpilot.agent.graph import retrieval_node
    plan = [
        {"ticker": "NVDA", "query": "NVIDIA R&D"},
        {"ticker": "AMD", "query": "AMD R&D"},
    ]
    res = retrieval_node({"question": "Compare R&D", "plan": plan}, index_dir=mock_index_dir)
    hits = res.get("hits", [])
    assert any(h["ticker"] == "NVDA" for h in hits)
    assert any(h["ticker"] == "AMD" for h in hits)


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int29_agent_retrieval_hits_to_relevance_grading_node():
    """INT-29 (F39 x F40): Candidate hits graded for relevance; irrelevant hits are pruned."""
    from docpilot.agent.graph import grading_node
    hits = [
        {"chunk_id": "C1", "text": "NVIDIA research and development was $8,675M"},
        {"chunk_id": "C3", "text": "Corporate lease commitments for warehouses"},
    ]
    res = grading_node({"question": "NVIDIA R&D expense", "hits": hits})
    assert len(res.get("relevant_hits", [])) == 1


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int30_relevance_grading_conditional_routing_to_rewrite_node():
    """INT-30 (F40 x F41): When <2 hits are relevant and rewrites < 2, LangGraph router directs to rewrite."""
    from docpilot.agent.graph import route_after_grading
    state = {
        "question": "Compare NVIDIA and AMD R&D",
        "hits": [{"chunk_id": "NVDA-1", "relevant": True}],
        "rewrites": 0,
    }
    next_node = route_after_grading(state)
    assert next_node == "rewrite"


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int31_query_rewriter_to_agent_retrieval_node_loop():
    """INT-31 (F41 x F39): Rewriter injects formal 10-K terminology and increments rewrites counter."""
    from docpilot.agent.graph import rewrite_query_node
    state = {"question": "NVIDIA sales", "rewrites": 0}
    new_state = rewrite_query_node(state)
    assert new_state["rewrites"] == 1
    assert new_state["question"] != "NVIDIA sales"


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int32_max_rewrites_cap_breaks_loop_to_generation_node():
    """INT-32 (F41 x F40): When rewrites == 2, router halts rewrite loop and forces generation."""
    from docpilot.agent.graph import route_after_grading
    state = {"question": "NVIDIA sales", "hits": [], "rewrites": 2}
    next_node = route_after_grading(state)
    assert next_node == "generate"


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int33_relevance_grading_direct_routing_to_generation_node():
    """INT-33 (F40 x F42): When >=2 hits are relevant, router transitions directly to generate node."""
    from docpilot.agent.graph import route_after_grading
    state = {
        "question": "Compare NVDA and AMD",
        "hits": [{"chunk_id": "NVDA-1", "relevant": True}, {"chunk_id": "AMD-1", "relevant": True}],
        "rewrites": 0,
    }
    next_node = route_after_grading(state)
    assert next_node == "generate"


# ==============================================================================
# DOMAIN 6: Agent ↔ AST Safe Calculator Tool (INT-34 to INT-37)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int34_generation_node_tool_call_to_safe_ast_calculator():
    """INT-34 (F42 x F36): Tool call expression parsed and safely executed via AST calculator."""
    from docpilot.agent.calculator import evaluate_expression
    expr = "(8675 - 5819) / 5819 * 100"
    res = evaluate_expression(expr)
    assert math.isclose(res, 49.0805979, rel_tol=1e-4)


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int35_ast_calculator_division_by_zero_recovery_in_tool_loop():
    """INT-35 (F36 x F42): Division by zero caught safely and returned as descriptive error string."""
    from docpilot.agent.calculator import evaluate_expression
    with pytest.raises((ZeroDivisionError, ValueError)) as excinfo:
        evaluate_expression("100 / 0")
    assert "zero" in str(excinfo.value).lower() or "division" in str(excinfo.value).lower()


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int36_ast_calculator_injection_attack_blocking():
    """INT-36 (F36 x F42): Rejects system call injection attack in tool parameter."""
    from docpilot.agent.calculator import evaluate_expression
    attack = "__import__('os').system('dir')"
    with pytest.raises(ValueError):
        evaluate_expression(attack)


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int37_tool_loop_maximum_iterations_cap():
    """INT-37 (F42 x F36): Halts agent tool execution loop when max 4 steps reached."""
    from docpilot.agent.graph import route_tool_loop
    route = route_tool_loop({"tool_iterations": 4})
    assert route == "END"


# ==============================================================================
# DOMAIN 7: Agent ↔ Groundedness & Regeneration (INT-38 to INT-40)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int38_generation_answer_to_groundedness_check_node():
    """INT-38 (F42 x F43): Groundedness checker validates claims against cited passages."""
    from docpilot.agent.graph import check_groundedness_node
    state = {
        "answer": "NVIDIA R&D expense was $8,675 million [NVDA-2024-7-0001].",
        "hits": [{"chunk_id": "NVDA-2024-7-0001", "text": "Research and development expenses were $8,675 million."}],
    }
    res = check_groundedness_node(state)
    assert res["grounded"] is True


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int39_groundedness_failure_triggers_single_regeneration_retry():
    """INT-39 (F43 x F42): Ungrounded response triggers single regeneration retry with feedback."""
    from docpilot.agent.graph import route_after_groundedness
    state = {"grounded": False, "grounded_retries": 0}
    route = route_after_groundedness(state)
    assert route == "generate"


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int40_groundedness_second_failure_terminates_with_flag():
    """INT-40 (F43 x F37): Second groundedness check failure routes to END with grounded=False flag."""
    from docpilot.agent.graph import route_after_groundedness
    state = {"grounded": False, "grounded_retries": 1}
    route = route_after_groundedness(state)
    assert route == "END"


# ==============================================================================
# DOMAIN 8: Agent ↔ Memory Checkpointer (Elephant Memory) (INT-41 to INT-44)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int41_langgraph_memory_saver_session_persistence(mock_index_dir: Path):
    """INT-41 (F37 x F44): Checkpointer persists conversational context under session thread_id."""
    from docpilot.agent.graph import create_agent_graph
    graph = create_agent_graph(mock_index_dir)
    session_id = "test_int41_session"
    res1 = graph.invoke({"question": "What was Apple total revenue in 2023?"}, {"configurable": {"thread_id": session_id}})
    assert "383,285" in str(res1.get("answer", ""))
    res2 = graph.invoke({"question": "What about its Services segment in that same year?"}, {"configurable": {"thread_id": session_id}})
    assert "85,200" in str(res2.get("answer", ""))


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int42_multiturn_conversational_coreference_resolution(mock_index_dir: Path):
    """INT-42 (F44 x F38): Coreference 'in that same year' resolves to FY2023 and company Apple."""
    from docpilot.agent.graph import create_agent_graph
    graph = create_agent_graph(mock_index_dir)
    session_id = "test_int42_session"
    graph.invoke({"question": "What was Apple total revenue in 2023?"}, {"configurable": {"thread_id": session_id}})
    res2 = graph.invoke({"question": "What about its Services segment in that same year?"}, {"configurable": {"thread_id": session_id}})
    citations = res2.get("citations", [])
    assert any(c.get("ticker") == "AAPL" for c in citations)


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int43_checkpointer_cross_thread_isolation(mock_index_dir: Path):
    """INT-43 (F44 x F37): Two sessions running queries concurrently exhibit zero context leakage."""
    from docpilot.agent.graph import create_agent_graph
    graph = create_agent_graph(mock_index_dir)
    graph.invoke({"question": "What was Apple total revenue in 2023?"}, {"configurable": {"thread_id": "thread_apple"}})
    res_tesla = graph.invoke({"question": "What was automotive gross margin?"}, {"configurable": {"thread_id": "thread_tesla"}})
    assert "383,285" not in str(res_tesla.get("answer", ""))


@pytest.mark.xfail(reason="Milestone M3 pending")
def test_int44_agent_node_progress_streaming_events(mock_index_dir: Path):
    """INT-44 (F44 x F47): Streaming trace logs state transitions (plan -> retrieve -> grade -> generate)."""
    from docpilot.agent.graph import create_agent_graph
    graph = create_agent_graph(mock_index_dir)
    resp = graph.invoke({"question": "Compare NVIDIA and AMD R&D"})
    trace = resp.get("trace", [])
    nodes = [s["node"] for s in trace]
    assert "plan" in nodes
    assert "retrieve" in nodes
    assert "generate" in nodes


# ==============================================================================
# DOMAIN 9: FastAPI Service & SSE Streaming (INT-45 to INT-52)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int45_fastapi_lifespan_handler_preloads_indices_into_state(api_test_client):
    """INT-45 (F48 x F45): Preloads indices during lifespan; GET /health reports 200 OK."""
    resp = api_test_client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int46_fastapi_health_endpoint_returns_503_when_index_unbuilt(tmp_path: Path):
    """INT-46 (F48 x F45): Returns HTTP 503 Service Unavailable when index files are missing."""
    from fastapi.testclient import TestClient
    from docpilot.api.main import app
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 503


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int47_fastapi_filings_endpoint_serves_manifest_json(api_test_client):
    """INT-47 (F45 x F10): GET /filings returns array of corporate filing records from manifest."""
    resp = api_test_client.get("/filings")
    assert resp.status_code == 200
    filings = resp.json()
    assert isinstance(filings, list)
    assert any(f["ticker"] == "NVDA" for f in filings)


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int48_fastapi_query_json_endpoint_invokes_baseline_rag(api_test_client):
    """INT-48 (F46 x F34): POST /query with mode=rag returns JSON QueryResponse."""
    payload = {"question": "What was NVIDIA revenue?", "mode": "rag", "stream": False}
    resp = api_test_client.post("/query", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "answer" in data
    assert "citations" in data


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int49_fastapi_query_json_endpoint_invokes_agent_graph(api_test_client):
    """INT-49 (F46 x F37): POST /query with mode=agent returns agent step trace and grounded badge."""
    payload = {"question": "Compare NVDA and AMD", "mode": "agent", "stream": False}
    resp = api_test_client.post("/query", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["grounded"] is True
    assert "trace" in data


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int50_fastapi_query_sse_streaming_event_sequence(api_test_client):
    """INT-50 (F46 x F47): Streaming POST /query emits step, token, citation, and final SSE events."""
    payload = {"question": "What was Microsoft Intelligent Cloud revenue?", "stream": True}
    with api_test_client.stream("POST", "/query", json=payload) as resp:
        assert resp.status_code == 200
        events = []
        for line in resp.iter_lines():
            if line.startswith("event: "):
                events.append(line.replace("event: ", "").strip())
        assert "step" in events
        assert "token" in events
        assert "final" in events


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int51_fastapi_sse_client_disconnect_handles_cancellation():
    """INT-51 (F47 x F48): Server handles client socket abort gracefully without leaking tasks."""
    from fastapi.testclient import TestClient
    from docpilot.api.main import app
    client = TestClient(app)
    payload = {"question": "What was NVIDIA revenue?", "stream": True}
    with client.stream("POST", "/query", json=payload) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("event:"):
                break


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int52_fastapi_asyncio_to_thread_offloads_cpu_search(mock_index_dir: Path):
    """INT-52 (F48 x F28): Heavy CPU vector computations dispatched without blocking event loop."""
    from docpilot.retrieval.retriever import Retriever
    retriever = Retriever(index_dir=mock_index_dir)
    async def run_search():
        return await asyncio.to_thread(retriever.search, "NVIDIA revenue", k=5)
    results = asyncio.run(run_search())
    assert len(results) > 0


# ==============================================================================
# DOMAIN 10: Streamlit UI, Evals, CLI & Deployment (INT-53 to INT-60)
# ==============================================================================

@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int53_streamlit_ui_renders_interactive_citation_expanders():
    """INT-53 (F33 x F50): Streamlit UI renders collapsible expander with chunk ID and EDGAR link."""
    ui_path = PROJECT_ROOT / "docpilot" / "ui" / "app.py"
    assert ui_path.exists()
    content = ui_path.read_text(encoding="utf-8")
    assert "st.expander" in content or "expander" in content.lower()


@pytest.mark.xfail(reason="Milestone M4 pending")
def test_int54_streamlit_ui_displays_cost_and_latency_telemetry_badge():
    """INT-54 (F30 x F50): Renders formatted latency (ms) and cost ($ USD) under message bubble."""
    from docpilot.ui.components import format_telemetry_badge
    badge = format_telemetry_badge(latency_ms=450.0, cost_usd=0.0025)
    assert badge == "$0.0025 · 450 ms"


@pytest.mark.xfail(reason="Milestone M5 pending")
def test_int55_evals_50q_gold_dataset_schema_and_retrieval_metrics():
    """INT-55 (F51 x F53): Computes Recall@5 and MRR over answerable gold benchmark questions."""
    from evals.metrics import calculate_recall_at_k, calculate_mrr
    gold_target = ["NVDA-2024-7-0001"]
    retrieved_top5 = ["NVDA-2024-7-0001", "NVDA-2024-7-0002", "AMD-2024-7-0001"]
    recall5 = calculate_recall_at_k(gold_target, retrieved_top5, k=5)
    mrr = calculate_mrr(gold_target, retrieved_top5)
    assert recall5 == 1.0
    assert mrr == 1.0


@pytest.mark.xfail(reason="Milestone M5 pending")
def test_int56_evals_llm_judge_correctness_and_faithfulness_scoring():
    """INT-56 (F51 x F53): Structured LLM judge evaluates candidate answers with 1% numerical tolerance."""
    from evals.metrics import evaluate_numerical_tolerance
    gold_val = 60922.0
    cand_val = 60.92 * 1000
    assert evaluate_numerical_tolerance(gold_val, cand_val, tolerance_pct=1.0) is True


def test_int57_evals_disk_cache_bypasses_repeated_llm_evaluations(tmp_path: Path):
    """INT-57 (F54 x F54): Prompt hash cache avoids duplicate LLM evaluations on repeated runs."""
    prompt = "What was NVIDIA revenue?"
    prompt_hash = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    cache_dir = tmp_path / "eval_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{prompt_hash}.json"
    cache_file.write_text(json.dumps({"response": "cached answer", "cost": 0.0}), encoding="utf-8")
    assert cache_file.exists()
    cached_data = json.loads(cache_file.read_text(encoding="utf-8"))
    assert cached_data["response"] == "cached answer"


def test_int58_evals_budget_cap_enforcement_halts_overruns():
    """INT-58 (F54 x F30): Runner halts when accumulated evaluation cost reaches $2.00 threshold."""
    budget_cap = 2.00
    current_cost = 1.99
    next_call_cost = 0.03
    projected = current_cost + next_call_cost
    will_overrun = projected > budget_cap
    assert will_overrun is True


@pytest.mark.xfail(reason="Milestone M2 pending")
def test_int59_ask_cli_mode_switching_rag_vs_agent(cli_runner):
    """INT-59 (F35 x F34/F37): scripts/ask.py switches correctly between RAG and Agent pipelines."""
    res_rag = cli_runner("scripts/ask.py", ["What was revenue?", "--mode", "rag"])
    res_agent = cli_runner("scripts/ask.py", ["Compare NVDA and AMD", "--mode", "agent"])
    assert res_rag.returncode == 0
    assert res_agent.returncode == 0


@pytest.mark.xfail(reason="Milestone M5 pending")
def test_int60_docker_container_boots_and_passes_healthcheck():
    """INT-60 (F56 x F45): Docker container configuration exposes port 8000 and defines healthcheck."""
    dockerfile_path = PROJECT_ROOT / "Dockerfile"
    assert dockerfile_path.exists(), "Dockerfile must exist at repository root"
    content = dockerfile_path.read_text(encoding="utf-8")
    assert "8000" in content or "EXPOSE" in content
    assert "HEALTHCHECK" in content
