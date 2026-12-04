#!/usr/bin/env python3
"""DocPilot CLI: Interactive Financial Question Answering.

Executes baseline RAG or agentic retrieval over SEC 10-K filings and formats
cited responses with telemetry and source attribution.

Usage:
    python scripts/ask.py "What was NVIDIA revenue in fiscal 2024?" --mode rag
    python scripts/ask.py "Compare NVDA and AMD R&D" --mode agent
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Any

# Ensure repository root is on sys.path
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from docpilot.config import settings


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parses command line arguments for ask.py."""
    parser = argparse.ArgumentParser(
        prog="ask.py",
        description="Query SEC 10-K filings using DocPilot Baseline RAG or LangGraph Agent.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "question",
        type=str,
        help="Financial question to query against SEC 10-K filings.",
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=["rag", "agent"],
        default="rag",
        help="Query pipeline mode: 'rag' (Baseline RAG) or 'agent' (LangGraph Corrective-RAG).",
    )
    parser.add_argument(
        "--ticker",
        type=str,
        default=None,
        help="Optional company ticker symbol filter (e.g. NVDA, AMD, AAPL, MSFT, TSLA).",
    )
    parser.add_argument(
        "--fiscal-year",
        "--year",
        dest="fiscal_year",
        type=int,
        default=None,
        help="Optional fiscal year filter (e.g. 2024, 2023).",
    )
    parser.add_argument(
        "--top-k",
        "-k",
        dest="top_k",
        type=int,
        default=5,
        help="Number of chunks to retrieve for context window.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.0,
        help="LLM sampling temperature (0.0 to 2.0).",
    )
    return parser.parse_args(argv)


def check_indices_exist() -> bool:
    """Checks whether the required index files exist in data/index/."""
    faiss_path = settings.FAISS_INDEX_PATH
    bm25_path = settings.BM25_PATH
    chunks_path = settings.CHUNKS_PATH

    return faiss_path.is_file() and bm25_path.is_file() and chunks_path.is_file()


def print_missing_index_banner() -> None:
    """Prints clear instructions when retrieval indices are missing."""
    print("=" * 80)
    print("[WARNING] DocPilot retrieval indices not found in data/index/.")
    print("To build the FAISS dense index and handwritten BM25 inverted index, run:")
    print("    python scripts/build_index.py")
    print("=" * 80)


def format_cli_output(response: Any, mode: str) -> None:
    """Renders formatted response with citations and telemetry."""
    print("\n" + "=" * 80)
    print(f"DocPilot Answer (Mode: {mode.upper()})")
    print("=" * 80)

    # Support both object attributes and dict responses
    if isinstance(response, dict):
        answer = response.get("answer", "")
        citations = response.get("citations", [])
        trace = response.get("trace", [])
        telemetry = response.get("latency_ms_by_stage", {})
        usage = response.get("usage", {})
        grounded = response.get("grounded", None)
    else:
        answer = getattr(response, "answer", str(response))
        citations = getattr(response, "citations", [])
        trace = getattr(response, "trace", [])
        telemetry = getattr(response, "latency_ms_by_stage", {})
        usage = getattr(response, "usage", {})
        grounded = getattr(response, "grounded", None)

    print(answer)
    print("-" * 80)

    if trace:
        print("Agent Reasoning Trace:")
        for step in trace:
            print(f"  • {step}")
        print("-" * 80)

    if citations:
        print(f"Citations ({len(citations)}):")
        for i, c in enumerate(citations, start=1):
            if isinstance(c, dict):
                source = c.get("source_url", "") or "SEC EDGAR"
                cid = c.get("chunk_id", "N/A")
                ticker = c.get("ticker", "")
                fy = c.get("fiscal_year", "")
                item = c.get("item", "")
                snippet = c.get("snippet", "")
            else:
                source = getattr(c, "source_url", "") or "SEC EDGAR"
                cid = getattr(c, "chunk_id", "N/A")
                ticker = getattr(c, "ticker", "")
                fy = getattr(c, "fiscal_year", "")
                item = getattr(c, "item", "")
                snippet = getattr(c, "snippet", "")

            print(f"  [{i}] [{cid}] {ticker} (FY{fy}, Item {item})")
            if snippet:
                print(f"      Snippet: {snippet[:140]}...")
            print(f"      Source:  {source}")
    else:
        print("Citations: None (Answer refused or ungrounded)")

    print("-" * 80)
    tot_lat = telemetry.get("total_ms", 0.0)
    ret_lat = telemetry.get("retrieve_ms", 0.0)
    llm_lat = telemetry.get("llm_ms", 0.0)

    print(f"Telemetry: Latency = {tot_lat:.1f}ms (Retrieve: {ret_lat:.1f}ms | LLM: {llm_lat:.1f}ms)")
    p_tok = usage.get("prompt_tokens", 0)
    c_tok = usage.get("completion_tokens", 0)
    cost = usage.get("cost_usd", 0.0)
    if grounded is not None:
        print(f"Safety:    Grounded = {grounded}")
    print(f"Usage:     Tokens = {p_tok} in + {c_tok} out ({p_tok + c_tok} total) | Cost = ${cost:.6f} USD")
    print("=" * 80 + "\n")


def main(argv: list[str] | None = None) -> int:
    """CLI execution entrypoint."""
    args = parse_args(argv)

    # Check for index readiness
    if not check_indices_exist():
        print_missing_index_banner()
        return 0

    try:
        if args.mode == "rag":
            from docpilot.rag.pipeline import BaselineRAGPipeline
            pipeline = BaselineRAGPipeline(temperature=args.temperature)
            resp = pipeline.run(
                query=args.question,
                k=args.top_k,
                ticker=args.ticker,
                fiscal_year=args.fiscal_year,
            )
            format_cli_output(resp, mode="rag")
            return 0
        elif args.mode == "agent":
            try:
                from docpilot.agent.graph import run_agent
                resp = run_agent(question=args.question)
                format_cli_output(resp, mode="agent")
                return 0
            except (ImportError, ModuleNotFoundError, AttributeError):
                print("[INFO] LangGraph Agent is scheduled for Milestone 3. Executing Baseline RAG:")
                from docpilot.rag.pipeline import BaselineRAGPipeline
                pipeline = BaselineRAGPipeline(temperature=args.temperature)
                resp = pipeline.run(
                    query=args.question,
                    k=args.top_k,
                    ticker=args.ticker,
                    fiscal_year=args.fiscal_year,
                )
                format_cli_output(resp, mode="rag")
                return 0
    except Exception as exc:
        print(f"[ERROR] Query execution failed: {exc}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
