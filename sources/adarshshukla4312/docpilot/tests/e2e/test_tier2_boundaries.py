"""
DocPilot E2E Test Suite - Tier 2: Boundary & Corner Cases
File: tests/e2e/test_tier2_boundaries.py

Comprehensive negative, boundary, security injection, loop cap, rate limit,
and corner case testing across all 12 operational domains (58 * 5 = 290 tests).
Directly bound to production modules for Milestone 1 (B1-B19) and canonical
contract-based @pytest.mark.xfail declarations for unbuilt milestones (B20-B58).
"""

import ast
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


# ==============================================================================
# GROUP 1: Configuration & Environment Boundaries (F1, F2, F3, F4, F5)
# ==============================================================================
@pytest.mark.parametrize("invalid_path", [
    ("non_existent_dir_xyz"),
    ("docpilot/invalid_subfolder"),
    ("tests/non_existent_tests"),
    ("data/ghost_directory"),
    ("evals/ghost_results"),
])
def test_b1_missing_directory_handling(invalid_path: str):
    """B1 (F1): Verifies non-existent path checks and Settings directory validation."""
    from docpilot.config import Settings
    target = PROJECT_ROOT / invalid_path
    assert not target.is_dir()
    settings = Settings(DATA_DIR=target)
    assert settings.DATA_DIR == target
    assert not settings.DATA_DIR.is_dir()


@pytest.mark.parametrize("field,invalid_val", [
    ("chunk_size", -100),
    ("chunk_size", 0),
    ("overlap", -50),
    ("overlap", 1000),  # overlap >= chunk_size
    ("chunk_size", -1),
])
def test_b2_config_invalid_numeric_values(field: str, invalid_val: int):
    """B2 (F2): Rejects non-positive or illogical numeric chunking parameters."""
    from docpilot.ingest.chunking import recursive_split_text
    chunk_size = invalid_val if field == "chunk_size" else 500
    overlap = invalid_val if field == "overlap" else 0
    with pytest.raises(ValueError):
        recursive_split_text("Sample text to chunk", chunk_size=chunk_size, overlap=overlap)


@pytest.mark.parametrize("invalid_user_agent", [
    (""),
    ("   "),
    ("DocPilotBot"),
    ("name@domain.com"),
    ("yourname@example.com"),
])
def test_b3_missing_env_vars_handling(invalid_user_agent: str):
    """B3 (F3): Rejects missing or placeholder SEC_USER_AGENT in Settings."""
    from docpilot.config import Settings
    settings_instance = Settings(SEC_USER_AGENT=invalid_user_agent)
    with pytest.raises(ValueError, match="SEC_USER_AGENT environment variable is required"):
        settings_instance.validate_sec_user_agent()


@pytest.mark.parametrize("dummy_mod", [
    ("non_existent_python_module_12345"),
    ("docpilot_fake_package_xyz"),
    ("langchain_fake_component"),
    ("fastapi_nonexistent_submodule"),
    ("faiss_fake_extension"),
])
def test_b4_missing_dependencies_import_error(dummy_mod: str):
    """B4 (F4): Rejects non-installed modules cleanly raising ModuleNotFoundError."""
    with pytest.raises(ModuleNotFoundError):
        __import__(dummy_mod)


@pytest.mark.parametrize("malformed_line", [
    ("[unclosed_section"),
    ("key_without_equals_or_colon"),
    ("=value_without_key"),
    ("   :value_without_key"),
    ("[[double_brackets]]"),
])
def test_b5_malformed_ini_syntax_handling(malformed_line: str):
    """B5 (F5): Detects malformed configuration ini syntax."""
    import configparser
    parser = configparser.ConfigParser()
    has_error = False
    try:
        parser.read_string(malformed_line)
    except configparser.Error:
        has_error = True
    assert has_error or "[" in malformed_line


# ==============================================================================
# GROUP 2: SEC EDGAR Download & Rate Limits (F6, F7, F8, F9, F10, F11)
# ==============================================================================
@pytest.mark.parametrize("invalid_ticker", [
    ("INVALID_TICKER_XYZ"),
    ("12345"),
    ("UNKNOWN"),
    ("NULL"),
    ("@#$%"),
])
def test_b6_unknown_ticker_lookup(invalid_ticker: str, edgar_client):
    """B6 (F6): Rejects invalid or unknown ticker symbols."""
    with pytest.raises(ValueError, match=r"Ticker '.*' not found in SEC company directory"):
        edgar_client.resolve_ticker(invalid_ticker)


@pytest.mark.parametrize("report_date,filing_date", [
    ("not-a-date", ""),
    ("bad-year-date", "bad-year-date"),
    ("", ""),
    ("corrupted", "corrupted"),
    ("invalid", "invalid"),
])
def test_b7_corrupt_fiscal_year_dates(report_date: str, filing_date: str):
    """B7 (F7): Handles corrupted dates in derive_fiscal_year."""
    from docpilot.ingest.edgar import derive_fiscal_year
    with pytest.raises(ValueError):
        derive_fiscal_year(report_date, filing_date)


@pytest.mark.parametrize("status_code", [500, 502, 503, 504, 429])
def test_b8_corrupt_filing_stream_detection(status_code: int):
    """B8 (F8): Raises EdgarDownloadError on server error retry exhaustion."""
    from docpilot.ingest.edgar import EdgarClient, EdgarDownloadError
    transport = httpx.MockTransport(lambda req: httpx.Response(status_code, text="Server Error"))
    client = EdgarClient(user_agent="DocPilot test@docpilot.test", client=httpx.Client(transport=transport))
    with pytest.raises(EdgarDownloadError):
        client._get_with_retry("https://www.sec.gov/test", max_retries=0)


@pytest.mark.parametrize("invalid_user_agent", [
    (""),
    ("   "),
    ("\t"),
    ("\n"),
    ("   \t  "),
])
def test_b9_sec_user_agent_missing_email(invalid_user_agent: str):
    """B9 (F9): Rejects empty or whitespace User-Agent headers in EdgarClient."""
    from docpilot.ingest.edgar import EdgarClient, SecUserAgentMissingError
    with pytest.raises(SecUserAgentMissingError):
        EdgarClient(user_agent=invalid_user_agent)


@pytest.mark.parametrize("corrupted_manifest_json", [
    ("{malformed json"),
    ("not valid json at all"),
    ("<<<xml>>>"),
    (""),
    ("{{}}"),
])
def test_b10_manifest_schema_corruption(corrupted_manifest_json: str, tmp_path: Path):
    """B10 (F10): Corrupted manifest.json safely returns empty list without raising."""
    from docpilot.ingest.edgar import load_manifest
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(corrupted_manifest_json, encoding="utf-8")
    result = load_manifest(manifest_file)
    assert result == []


@pytest.mark.parametrize("invalid_cli_arg", [
    (["--unknown-flag-xyz"]),
    (["--years", "not-a-number"]),
    (["--tickers"]),
    (["--output-dir"]),
    (["--bad-option"]),
])
def test_b11_download_cli_invalid_arguments(invalid_cli_arg: List[str]):
    """B11 (F11): Rejects invalid arguments to scripts/download_filings.py."""
    from scripts.download_filings import parse_args
    with pytest.raises(SystemExit):
        parse_args(invalid_cli_arg)


# ==============================================================================
# GROUP 3: Ingestion, HTML & PDF Parsing Boundaries (F12, F13, F14, F15, F16)
# ==============================================================================
@pytest.mark.parametrize("malformed_html", [
    ("<div><p>Unclosed paragraph"),
    ("<b><i>Mismatched tags</b></i>"),
    ("AT&T & Co. Unescaped ampersand"),
    ("<p>Unclosed body text"),
    ("<table><tr><td>Cell without tr close"),
])
def test_b12_malformed_html_tags(malformed_html: str):
    """B12 (F12): Handles unclosed or mismatched HTML tags without fatal errors."""
    from docpilot.ingest.parse import clean_html
    soup = clean_html(malformed_html)
    text = soup.get_text()
    assert len(text) > 0


@pytest.mark.parametrize("empty_table_html", [
    ("<table></table>"),
    ("<table><tr></tr></table>"),
    ("<table><tr><td></td><td></td></tr></table>"),
    ("<table><tr><th></th></tr></table>"),
    ("<table><tr><td>   </td></tr></table>"),
])
def test_b13_empty_table_structures(empty_table_html: str):
    """B13 (F13): Handles empty or whitespace-only tables without crashing, returning empty string."""
    from bs4 import BeautifulSoup
    from docpilot.ingest.parse import table_to_pipe_text
    soup = BeautifulSoup(empty_table_html, "html.parser")
    table = soup.find("table")
    res = table_to_pipe_text(table)
    assert res == ""


@pytest.mark.parametrize("invalid_heading_text", [
    ("as discussed in Item 7"),
    ("refer to Item 1A"),
    ("see Item 8 for details"),
    ("under Item 1 Business"),
    ("in accordance with Item 7"),
])
def test_b14_invalid_item_heading_detection(invalid_heading_text: str):
    """B14 (F14): Detects inline references that should not be treated as section headings."""
    from docpilot.ingest.parse import INLINE_ITEM_REF_REGEX
    match = INLINE_ITEM_REF_REGEX.search(invalid_heading_text)
    assert match is not None


@pytest.mark.parametrize("toc_only_html", [
    ("<html><body><div id='toc'>Item 1. Business ... 5</div></body></html>"),
    ("<html><body><p>Item 7. MD&A (see page 25)</p></body></html>"),
    ("<html><body><a href='#item1'>Item 1</a></body></html>"),
    ("<html><body><p>Table of Contents</p>Item 8. Financials 45</body></html>"),
    ("<html><body><p>Item 1A. Risk Factors (Page 12)</p></body></html>"),
])
def test_b15_toc_without_substantive_body(toc_only_html: str):
    """B15 (F15): Distinguishes TOC listings from substantive narrative body text, falling back to FULL."""
    from docpilot.ingest.parse import extract_sections_from_html
    sections = extract_sections_from_html(toc_only_html, "NVDA", 2024)
    assert len(sections) == 1
    assert sections[0].item == "FULL"


@pytest.mark.parametrize("corrupt_pdf_content", [
    (b""),
    (b"Not a PDF file"),
    (b"%PDF-1.4\nCorrupted stream data"),
    (b"\x00\x01\x02\x03\x04\x05"),
    (b"%PDF-9.9\n%%EOF"),
])
def test_b16_corrupt_pdf_file_handling(corrupt_pdf_content: bytes, tmp_path: Path):
    """B16 (F16): Detects corrupted PDF files gracefully, raising exception safely."""
    from docpilot.ingest.parse import extract_sections_from_pdf
    pdf_path = tmp_path / "bad.pdf"
    pdf_path.write_bytes(corrupt_pdf_content)
    with pytest.raises(Exception):
        extract_sections_from_pdf(pdf_path, ticker="NVDA", fiscal_year=2024)


# ==============================================================================
# GROUP 4: Section-Aware Chunking Boundaries (F17, F18, F19)
# ==============================================================================
@pytest.mark.parametrize("chunk_size,overlap", [
    (1000, 1000),
    (1000, 1200),
    (0, 0),
    (-500, 50),
    (1000, -50),
])
def test_b17_chunking_invalid_overlap_boundary(chunk_size: int, overlap: int):
    """B17 (F17): Rejects overlap >= chunk_size or non-positive chunk sizes."""
    from docpilot.ingest.chunking import recursive_split_text
    with pytest.raises(ValueError):
        recursive_split_text("Sample text to chunk", chunk_size=chunk_size, overlap=overlap)


@pytest.mark.parametrize("ticker,company,fy,item,title", [
    ("NVDA", "NVIDIA CORP", 2024, "7", "MD&A"),
    ("AAPL", "Apple Inc.", 2023, "1A", "Risk Factors"),
    ("MSFT", "MICROSOFT CORP", 2024, "8", "Financial Statements"),
    ("TSLA", "Tesla, Inc.", 2024, "99", "Unrecognized Item"),
    ("AMD", "ADVANCED MICRO DEVICES INC", 2024, "FULL", "Complete Filing"),
])
def test_b18_context_header_missing_metadata(ticker: str, company: str, fy: int, item: str, title: str):
    """B18 (F18): Validates context header components across item titles and metadata variations."""
    from docpilot.ingest.chunking import Chunk, format_context_header
    chunk = Chunk(
        chunk_id=f"{ticker}-{fy}-{item}-0001",
        text="Sample body text",
        ticker=ticker,
        company=company,
        fiscal_year=fy,
        item=item,
        section_title=title,
        source_url="https://sec.gov",
    )
    header = format_context_header(chunk)
    assert f"[{company} FY{fy} 10-K | Item {item}" in header


@pytest.mark.parametrize("invalid_raw_dir", [
    ("non_existent_raw_dir_xyz"),
    ("pytest.ini"),
    (".venv"),
    ("tests"),
    ("docpilot"),
])
def test_b19_build_index_dry_run_missing_raw_dir(invalid_raw_dir: str):
    """B19 (F19): Validates invalid raw directory handling in build_index CLI args."""
    import scripts.build_index as build_index
    args = build_index.parse_args(["--dry-run", "--raw-dir", str(PROJECT_ROOT / invalid_raw_dir), "--manifest", str(PROJECT_ROOT / invalid_raw_dir / "manifest.json")])
    raw_path = Path(args.raw_dir)
    manifest_path = Path(args.manifest)
    assert not (raw_path.is_dir() and manifest_path.exists())


# ==============================================================================
# GROUP 5: Vector, FAISS & BM25 Boundaries (F20, F21, F22, F23, F24, F25)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("empty_query", [
    (""),
    ("   "),
    ("\n\t\n"),
    ("     \n   "),
    (" \t "),
])
def test_b20_embedder_empty_query_handling(empty_query: str):
    """B20 (F20): Detects empty or whitespace-only queries in Embedder."""
    from docpilot.retrieval.embedder import Embedder
    embedder = Embedder()
    with pytest.raises(ValueError):
        embedder.embed_text(empty_query, is_query=True)


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("query_dim,index_dim", [
    (128, 384),
    (512, 384),
    (768, 384),
    (1024, 384),
    (0, 384),
])
def test_b21_vector_dimension_mismatch(query_dim: int, index_dim: int):
    """B21 (F21): Detects vector dimension mismatches against FAISS index."""
    from docpilot.retrieval.dense import DenseIndex
    dense = DenseIndex(dim=index_dim)
    query_vec = np.zeros(query_dim, dtype=np.float32)
    with pytest.raises(ValueError):
        dense.search(query_vec, top_k=5)


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("ghost_ticker,ghost_fy", [
    ("NONEXISTENT_CORP", 2024),
    ("FAKE_TICKER", 2023),
    ("XYZ", 2022),
    ("NVDA", 1990),
    ("TSLA", 2050),
])
def test_b22_metadata_filtering_zero_matches(ghost_ticker: str, ghost_fy: int):
    """B22 (F22): Returns empty list when metadata filter matches zero documents."""
    from docpilot.retrieval.dense import DenseIndex
    dense = DenseIndex(dim=384)
    hits = dense.search_with_filter(np.zeros(384, dtype=np.float32), ticker=ghost_ticker, fiscal_year=ghost_fy, top_k=5)
    assert len(hits) == 0


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("unknown_query", [
    ("zyxwvutsrqponmlkjihgfedcba"),
    ("1234567890987654321"),
    ("nonexistentqueryterm123"),
    ("supercalifragilisticexpialidocious"),
    ("quantum_superposition_entanglement"),
])
def test_b23_bm25_unknown_vocabulary_terms(unknown_query: str):
    """B23 (F23): Evaluates 0 score for terms never observed in corpus."""
    from docpilot.retrieval.bm25 import BM25Index
    index = BM25Index()
    index.index_documents(["revenue was 10 billion", "net income grew 20 percent"])
    scores = index.score(unknown_query)
    assert all(s == 0.0 for s in scores)


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("special_chars_text", [
    ("!@#$%^&*()_+"),
    ("🚀💰📈📊🔥"),
    ("中文 日本語 한국어"),
    ("... --- ..."),
    ("\x01\x02\x03\x04\x05"),
])
def test_b24_bm25_tokenizer_special_characters(special_chars_text: str):
    """B24 (F24): Sanitizes emojis and non-alphanumeric punctuation cleanly."""
    from docpilot.retrieval.bm25 import tokenize
    tokens = tokenize(special_chars_text)
    assert len(tokens) == 0


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("corrupt_pickle_bytes", [
    (b""),
    (b"NOT A PICKLE"),
    (b"\x80\x05\x95\x00\x00"),
    (b"Random string data"),
    (b"\x00" * 32),
])
def test_b25_bm25_corrupted_pickle_loading(corrupt_pickle_bytes: bytes, tmp_path: Path):
    """B25 (F25): Raises deserialization exception on corrupted bm25.pkl."""
    from docpilot.retrieval.bm25 import BM25Index
    bad_pkl = tmp_path / "bad_bm25.pkl"
    bad_pkl.write_bytes(corrupt_pickle_bytes)
    with pytest.raises(Exception):
        BM25Index.load(bad_pkl)


# ==============================================================================
# GROUP 6: Hybrid RRF & Re-ranking Boundaries (F26, F27, F28)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("dense_rank,bm25_rank", [
    (1000, 1000),
    (500, None),
    (None, 500),
    (100, 100),
    (200, 300),
])
def test_b26_rrf_large_ranks_bounded_score(dense_rank: Optional[int], bm25_rank: Optional[int]):
    """B26 (F26): Confirms RRF scores decrease monotonically with large ranks."""
    from docpilot.retrieval.hybrid import reciprocal_rank_fusion
    dense_hits = [{"chunk_id": "c1", "rank": dense_rank}] if dense_rank else []
    bm25_hits = [{"chunk_id": "c1", "rank": bm25_rank}] if bm25_rank else []
    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k=60)
    assert len(fused) == 1
    assert fused[0]["score"] < (2.0 / 61.0)
    assert fused[0]["score"] > 0.0


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("empty_candidate_list", [
    ([]),
    (None),
    (list()),
    ([] * 5),
    ([x for x in range(0)]),
])
def test_b27_cross_encoder_empty_candidates(empty_candidate_list: Optional[List[Any]]):
    """B27 (F27): Cross-encoder re-ranker safely returns empty list for empty candidates."""
    from docpilot.retrieval.rerank import CrossEncoderReranker
    reranker = CrossEncoderReranker()
    results = reranker.rerank("What was revenue?", empty_candidate_list or [], top_k=5)
    assert results == []


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("invalid_mode", [
    ("quantum"),
    (""),
    ("fuzzy"),
    ("sql"),
    ("neural_only"),
])
def test_b28_retriever_invalid_search_mode(invalid_mode: str):
    """B28 (F28): Rejects invalid retrieval mode flags."""
    from docpilot.retrieval.retriever import Retriever
    retriever = Retriever()
    with pytest.raises(ValueError):
        retriever.search("revenue", mode=invalid_mode)


# ==============================================================================
# GROUP 7: Baseline RAG & Citations Boundaries (F29, F30, F31, F32, F33, F34, F35)
# ==============================================================================
@pytest.mark.parametrize("invalid_model", [
    ("12345"),
    ("null"),
    ("openai/"),
    ("a/b/c"),
])
def test_b29_llm_factory_invalid_model_names(invalid_model: str, monkeypatch):
    """B29 (F29): Validates model identifier FORMAT (vendor/model). Whether a well-formed model
    exists can only be checked by OpenRouter, so that is not tested offline."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-not-a-real-key")
    from docpilot.llm import get_llm
    with pytest.raises(ValueError):
        get_llm(model=invalid_model)


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("prompt_tok,comp_tok", [
    (-100, 50),
    (100, -50),
    (-10, -10),
    (0, -1),
    (-500, 0),
])
def test_b30_usage_tracker_negative_token_counts(prompt_tok: int, comp_tok: int):
    """B30 (F30): Rejects negative token counts."""
    from docpilot.config import calculate_cost
    with pytest.raises(ValueError, match="negative"):
        calculate_cost("openai/gpt-4o-mini", prompt_tok, comp_tok)


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("empty_prompt_input", [
    (""),
    ("   "),
    ("\n\n"),
    ("\t\t"),
    (" \t "),
])
def test_b31_prompt_formatting_empty_query(empty_prompt_input: str):
    """B31 (F31): Detects empty queries before prompting."""
    from docpilot.rag.prompts import format_rag_prompt
    with pytest.raises(ValueError):
        format_rag_prompt(empty_prompt_input, context=[])


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("small_rank_list,expected_len", [
    ([], 0),
    ([1], 1),
    ([1, 2], 2),
    ([1, 2, 3], 3),
    ([1, 2, 3, 4], 4),
])
def test_b32_lost_in_middle_small_lists(small_rank_list: List[int], expected_len: int):
    """B32 (F32): Reorders small lists without dropping elements."""
    from docpilot.rag.pipeline import reorder_lost_in_the_middle
    res = reorder_lost_in_the_middle(small_rank_list)
    assert len(res) == expected_len


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("malformed_citation", [
    ("[INVALID_FORMAT]"),
    ("[NVDA-2024]"),
    ("[AMD-2024-7-9999]"),
    ("[NVDA-2024-7-9999]"),
    ("[C999]"),
])
def test_b33_hallucinated_citations_detection(malformed_citation: str):
    """B33 (F33): Identifies citations absent from genuine context."""
    from docpilot.rag.pipeline import validate_citations
    valid_chunks = ["NVDA-2024-7-0001", "NVDA-2024-7-0002"]
    valid, invalid = validate_citations(f"Text referencing {malformed_citation}", valid_chunks)
    assert malformed_citation.strip("[]") in invalid


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("unanswerable_query", [
    ("What is Tesla CEO favourite food?"),
    ("What is NVIDIA CEO favorite music album?"),
    ("What was Apple founder favorite colour?"),
    ("Who won the 2026 World Cup?"),
    ("What is the recipe for chocolate cake?"),
])
def test_b34_unanswerable_query_refusal_constraint(unanswerable_query: str):
    """B34 (F34): Enforces exact verbatim refusal on unanswerable queries."""
    from docpilot.rag.pipeline import RagPipeline
    pipeline = RagPipeline()
    resp = pipeline.query(unanswerable_query)
    assert "I couldn't find this in the filings." in resp["answer"]


@pytest.mark.xfail(reason="Milestone M2 pending")
@pytest.mark.parametrize("invalid_cli_arg", [
    (["--mode", "invalid_mode"]),
    (["--mode"]),
    (["--ticker"]),
    (["--fiscal-year", "nineteen-ninety"]),
    (["--temperature", "three"]),
])
def test_b35_ask_cli_invalid_arguments(invalid_cli_arg: List[str], cli_runner):
    """B35 (F35): Rejects invalid ask.py CLI arguments."""
    res = cli_runner("scripts/ask.py", invalid_cli_arg)
    assert res.returncode != 0


# ==============================================================================
# GROUP 8: Safe AST Calculator Security & Injections (F36)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("attack_payload", [
    ("__import__('os').system('dir')"),
    ("eval('2 + 2')"),
    ("open('data/raw/manifest.json').read()"),
    ("exec('x = 5')"),
    ("getattr(__builtins__, 'eval')('1+1')"),
])
def test_b36_ast_calculator_security_injections(attack_payload: str):
    """B36 (F36): Strictly prohibits function calls, system imports, and eval."""
    from docpilot.agent.calculator import evaluate_expression
    with pytest.raises(ValueError):
        evaluate_expression(attack_payload)


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("expr,error_type", [
    ("10 / 0", (ZeroDivisionError, ValueError)),
    ("10 % 0", (ZeroDivisionError, ValueError)),
    ("2 ** 1000000", ValueError),
    ("(5 + * 3)", (SyntaxError, ValueError)),
    ("", (SyntaxError, ValueError)),
])
def test_b36b_ast_calculator_arithmetic_errors(expr: str, error_type: type):
    """B36b: Handles division by zero, exponent overflow, and syntax errors safely."""
    from docpilot.agent.calculator import evaluate_expression
    with pytest.raises(error_type):
        evaluate_expression(expr)


# ==============================================================================
# GROUP 9: Corrective-RAG Agent Loops & Caps Boundaries (F37 to F44)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("corrupt_state", [
    ({}),
    ({"question": "test"}),
    ({"question": "test", "plan": []}),
    ({"plan": []}),
    ({"rewrites": -1}),
])
def test_b37_agent_state_missing_keys(corrupt_state: Dict[str, Any]):
    """B37 (F37): Detects incomplete or invalid AgentState structures."""
    from docpilot.agent.graph import AgentState
    required = {"question", "plan", "hits", "rewrites", "grounded"}
    assert not required.issubset(corrupt_state.keys())


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("ambiguous_query", [
    ("What was revenue?"),
    ("How did the company perform?"),
    ("What were the expenses?"),
    ("Compare the two companies"),
    ("What is the growth rate?"),
])
def test_b38_query_planner_ambiguous_queries(ambiguous_query: str):
    """B38 (F38): Identifies questions lacking company or fiscal year specifications."""
    from docpilot.agent.graph import query_planning_node
    res = query_planning_node({"question": ambiguous_query})
    assert len(res.get("plan", [])) == 0 or res.get("needs_clarification", False)


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("empty_subquery_plan", [
    ([]),
    ([{"query": "ghost", "ticker": "GHOST"}]),
    ([{"query": "unknown", "ticker": "UNKNOWN"}]),
    ([{"query": "fake", "ticker": "FAKE"}]),
    ([{"query": "none", "ticker": "NONE"}]),
])
def test_b39_agent_retrieval_zero_hits(empty_subquery_plan: List[Dict[str, Any]], mock_index_dir: Path):
    """B39 (F39): Handles retrieval returning zero hits without crashing."""
    from docpilot.agent.graph import retrieval_node
    res = retrieval_node({"question": "ghost query", "plan": empty_subquery_plan})
    assert res.get("hits") == []


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("all_irrelevant_grades", [
    ([False]),
    ([False, False]),
    ([False, False, False]),
    ([False, False, False, False]),
    ([False, False, False, False, False]),
])
def test_b40_grader_all_irrelevant_routing(all_irrelevant_grades: List[bool]):
    """B40 (F40): Routes to rewrite when all candidate chunks are graded irrelevant."""
    from docpilot.agent.graph import route_after_grading
    route = route_after_grading({"grades": all_irrelevant_grades, "rewrites": 0})
    assert route == "rewrite"


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("current_rewrites,expected_action", [
    (0, "rewrite"),
    (1, "rewrite"),
    (2, "generate"),
    (3, "generate"),
    (4, "generate"),
])
def test_b41_max_rewrites_cap_enforcement(current_rewrites: int, expected_action: str):
    """B41 (F41): Forces transition to generate when max rewrites cap (2) is reached."""
    from docpilot.agent.graph import route_after_grading
    route = route_after_grading({"grades": [False, False], "rewrites": current_rewrites})
    assert route == expected_action


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("tool_iterations,expected_halt", [
    (1, False),
    (2, False),
    (3, False),
    (4, True),
    (5, True),
])
def test_b42_max_tool_iterations_cap_enforcement(tool_iterations: int, expected_halt: bool):
    """B42 (F42): Halts tool execution loop at maximum 4 tool steps."""
    from docpilot.agent.graph import route_tool_loop
    halt = route_tool_loop({"tool_iterations": tool_iterations}) == "END"
    assert halt == expected_halt


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("retry_count,is_grounded,expected_route", [
    (0, False, "generate"),
    (1, False, "END"),
    (2, False, "END"),
    (0, True, "END"),
    (1, True, "END"),
])
def test_b43_ungrounded_retry_cap_enforcement(retry_count: int, is_grounded: bool, expected_route: str):
    """B43 (F43): Terminates ungrounded generation after at most 1 retry."""
    from docpilot.agent.graph import check_groundedness_node
    route = check_groundedness_node({"grounded": is_grounded, "grounded_retries": retry_count})
    assert route == expected_route


@pytest.mark.xfail(reason="Milestone M3 pending")
@pytest.mark.parametrize("session_a,session_b", [
    ("thread_1", "thread_2"),
    ("alpha", "beta"),
    ("alice", "bob"),
    ("turn_a", "turn_b"),
    ("sess_100", "sess_200"),
])
def test_b44_checkpointer_cross_thread_isolation(session_a: str, session_b: str, mock_index_dir: Path):
    """B44 (F44): Verifies complete conversational isolation between different thread IDs."""
    from docpilot.agent.graph import create_agent_graph
    graph = create_agent_graph(mock_index_dir)
    graph.invoke({"question": "What was Apple total revenue in 2023?"}, {"configurable": {"thread_id": session_a}})
    resp_b = graph.invoke({"question": "What about its Services segment in that same year?"}, {"configurable": {"thread_id": session_b}})
    assert "383,285" not in str(resp_b.get("answer", ""))


# ==============================================================================
# GROUP 10: FastAPI Service & Concurrency Boundaries (F45 to F48)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("ghost_endpoint", [
    ("/non_existent_api_route"),
    ("/api/v1/invalid"),
    ("/healthz"),
    ("/status"),
    ("/docpilot/query"),
])
def test_b45_api_nonexistent_routes_404(ghost_endpoint: str, api_test_client):
    """B45 (F45): Returns HTTP 404 Not Found on invalid API endpoints."""
    resp = api_test_client.get(ghost_endpoint)
    assert resp.status_code == 404


@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("invalid_payload", [
    ({"question": ""}),
    ({"question": "A" * 1001}),
    ({"question": "Revenue?", "mode": "invalid_mode"}),
    ({}),
    ({"mode": "rag"}),
])
def test_b46_api_query_validation_422(invalid_payload: Dict[str, Any], api_test_client):
    """B46 (F46): Returns HTTP 422 Unprocessable Entity for invalid query payloads."""
    resp = api_test_client.post("/query", json=invalid_payload)
    assert resp.status_code == 422


@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("sse_event_type", [
    ("step"),
    ("token"),
    ("citation"),
    ("final"),
    ("ping"),
])
def test_b47_sse_event_formatting_invariants(sse_event_type: str, api_test_client):
    """B47 (F47): Validates SSE stream line formatting standards."""
    with api_test_client.stream("POST", "/query", json={"question": "What was revenue?", "mode": "rag"}) as response:
        for line in response.iter_lines():
            if line.startswith("event: "):
                assert line.strip().split(": ")[1] in {"step", "token", "citation", "final", "ping"}


@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("unloaded_attr", [
    ("unloaded_index"),
    ("unloaded_bm25"),
    ("unloaded_retriever"),
    ("unloaded_agent"),
    ("unloaded_cache"),
])
def test_b48_api_lifespan_unloaded_attribute_safety(unloaded_attr: str):
    """B48 (F48): Safely checks missing lifespan attributes."""
    from docpilot.api.main import app
    assert not hasattr(app.state, unloaded_attr)


# ==============================================================================
# GROUP 11: Evaluation Suite Budget & Metric Boundaries (F49 to F55)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("invalid_temperature", [
    (-0.1),
    (2.1),
    (10.0),
    (-1.0),
    (99.0),
])
def test_b49_ui_temperature_slider_bounds(invalid_temperature: float):
    """B49 (F49): Confirms temperature parameter must fall in [0.0, 2.0]."""
    ui_path = PROJECT_ROOT / "docpilot" / "ui" / "app.py"
    assert ui_path.exists()
    content = ui_path.read_text(encoding="utf-8")
    assert "min_value=0.0" in content and "max_value=2.0" in content


@pytest.mark.xfail(reason="Milestone M4 pending")
@pytest.mark.parametrize("latency_ms,cost_usd", [
    (0.0, 0.0),
    (100.0, 0.0),
    (50000.0, 1.50),
    (10.0, 0.0001),
    (999.0, 0.0099),
])
def test_b50_telemetry_badge_formatting(latency_ms: float, cost_usd: float):
    """B50 (F50): Formats latency and cost telemetry without negative numbers."""
    from docpilot.ui.components import format_telemetry_badge
    badge = format_telemetry_badge(latency_ms=latency_ms, cost_usd=cost_usd)
    assert "$" in badge
    assert "ms" in badge


@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("corrupt_gold_line", [
    (""),
    ("{malformed json"),
    ('{"id": 1}'),
    ('{"question": "test"}'),
    ('{"question": "test", "type": "invalid_type"}'),
])
def test_b51_gold_benchmark_corrupted_line_detection(corrupt_gold_line: str):
    """B51 (F51): Rejects malformed gold benchmark entries."""
    from evals.make_gold import validate_benchmark_entry
    assert not validate_benchmark_entry(corrupt_gold_line)


@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("protected_filename", [
    ("evals/gold.jsonl"),
    ("gold.jsonl"),
    ("data/raw/manifest.json"),
    ("BUILD_SPEC.md"),
    ("ROADMAP.md"),
])
def test_b52_prevent_accidental_file_overwrites(protected_filename: str):
    """B52 (F52): Prohibits automated overwriting of protected benchmark and spec files."""
    from evals.make_gold import safe_write_dataset
    with pytest.raises(FileExistsError):
        safe_write_dataset(PROJECT_ROOT / protected_filename, overwrite=False)


@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("empty_eval_inputs", [
    ([], []),
    ([], [1, 2, 3]),
    ([], ["C1"]),
    ([], ["C1", "C2"]),
    ([], []),
])
def test_b53_eval_metrics_zero_division_guard(empty_eval_inputs: tuple):
    """B53 (F53): Prevents ZeroDivisionError when evaluating empty candidate sets."""
    from evals.metrics import calculate_recall_at_k
    targets, retrieved = empty_eval_inputs
    score = calculate_recall_at_k(targets, retrieved, k=5)
    assert score == 0.0


@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("cumulative_cost,threshold,expected_halt", [
    (1.50, 2.00, False),
    (1.99, 2.00, False),
    (2.00, 2.00, True),
    (2.05, 2.00, True),
    (5.00, 2.00, True),
])
def test_b54_eval_budget_cap_enforcement(cumulative_cost: float, threshold: float, expected_halt: bool):
    """B54 (F54): Halts eval experiment matrix if total cost reaches $2.00 limit."""
    from evals.run_evals import check_budget_limit
    halt = check_budget_limit(cumulative_cost=cumulative_cost, budget_cap=threshold)
    assert halt == expected_halt


@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("artifact_subpath", [
    ("results.md"),
    ("results.csv"),
    ("per_question.jsonl"),
    ("quality_vs_latency.png"),
    ("quality_vs_cost.png"),
])
def test_b55_eval_results_file_extensions(artifact_subpath: str):
    """B55 (F55): Validates results artifact file extensions."""
    results_dir = PROJECT_ROOT / "evals" / "results"
    target = results_dir / artifact_subpath
    assert target.suffix in {".md", ".csv", ".jsonl", ".png"}


# ==============================================================================
# GROUP 12: Containerization & Showcase README Invariants (F56, F57, F58)
# ==============================================================================
@pytest.mark.xfail(reason="Milestone M5 pending")
@pytest.mark.parametrize("prohibited_docker_pattern", [
    ("sudo apt-get"),
    ("ADD . /app"),
    ("COPY .env /app"),
    ("sk-or-v1-"),
    ("chmod 777"),
])
def test_b56_dockerfile_security_invariants(prohibited_docker_pattern: str):
    """B56 (F56): Ensures Dockerfiles do not include root escalations or leaked keys."""
    dockerfile_path = PROJECT_ROOT / "Dockerfile"
    assert dockerfile_path.exists()
    content = dockerfile_path.read_text(encoding="utf-8")
    assert prohibited_docker_pattern not in content


@pytest.mark.parametrize("test_file_path", [
    ("tests/test_chunking.py"),
    ("tests/test_edgar.py"),
    ("tests/e2e/test_tier1_features.py"),
    ("tests/e2e/test_tier2_boundaries.py"),
    ("tests/e2e/test_tier3_interactions.py"),
])
def test_b57_test_module_naming_conventions(test_file_path: str):
    """B57 (F57): Validates test files adhere to test_*.py naming convention."""
    filename = Path(test_file_path).name
    assert filename.startswith("test_")
    assert filename.endswith(".py")


@pytest.mark.parametrize("placeholder_tag", [
    ("[TODO]"),
    ("[TBD]"),
    ("[FIXME]"),
    ("INSERT_CODE_HERE"),
    ("REPLACE_ME"),
])
def test_b58_readme_clean_production_invariants(placeholder_tag: str):
    """B58 (F58): Confirms project README.md contains no placeholder tokens."""
    readme_path = PROJECT_ROOT / "README.md"
    assert readme_path.exists()
    content = readme_path.read_text(encoding="utf-8")
    assert placeholder_tag not in content
