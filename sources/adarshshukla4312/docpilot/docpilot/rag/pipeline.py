"""Baseline RAG Generation Pipeline for DocPilot.

Implements query validation, hybrid retrieval, anti-lost-in-the-middle context reordering,
OpenRouter LLM generation with usage tracking, and citation validation with hallucination stripping.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk
from docpilot.llm import UsageTracker, get_llm
from docpilot.rag.prompts import (
    REFUSAL_TEXT,
    SYSTEM_PROMPT,
    USER_PROMPT_TEMPLATE,
    format_context_blocks,
)

logger = logging.getLogger("docpilot.rag.pipeline")

CITATION_REGEX = re.compile(r"\[([A-Za-z0-9_\-]+)\]")


@dataclass
class Citation:
    """Represents a validated citation linking to an SEC 10-K filing chunk."""

    chunk_id: str
    ticker: str
    fiscal_year: int
    item: str
    snippet: str
    source_url: str
    # Full text of the cited chunk. `snippet` is only a 200-character preview.
    text: str = ""


@dataclass
class RAGResponse:
    """Container holding answer, citations, hits, usage, and stage latencies."""

    question: str
    answer: str
    citations: list[Citation]
    hits: list[Any]
    usage: dict[str, Any]
    latency_ms_by_stage: dict[str, float]
    hallucinated_citations_count: int = 0


def reorder_lost_in_the_middle(items: list[Any]) -> list[Any]:
    """Reorders items so that highest-ranked candidates sit at the beginning and end of context.

    Cognitive Phenomenon (Liu et al. 2023):
        Language models attend disproportionately to the beginning (primacy effect) and
        end (recency effect) of long context windows, while information in the middle
        is frequently overlooked ("lost in the middle").
        This function alternates even-indexed items into the front list and odd-indexed
        items into the back list, then concatenates: front + list(reversed(back)).

    Examples:
        [1, 2, 3, 4, 5] -> [1, 3, 5, 4, 2]
        [1, 2, 3, 4]    -> [1, 3, 4, 2]
        [1, 2, 3]       -> [1, 3, 2]
        [1, 2]          -> [1, 2]

    Args:
        items: List of ranked candidate chunks or hits (1st to Nth).

    Returns:
        Reordered list of items.
    """
    if len(items) <= 2:
        return list(items)

    front = items[0::2]
    back = items[1::2]
    return front + list(reversed(back))


def extract_citations(answer_text: str) -> list[str]:
    """Extracts all [chunk_id] citation markers from text."""
    return CITATION_REGEX.findall(answer_text)


def validate_citations(found_citations: list[str], context_chunk_ids: list[str]) -> tuple[list[str], list[str]]:
    """Validates extracted citations against genuine context chunk IDs.

    Args:
        found_citations: List of chunk ID strings found in generated text.
        context_chunk_ids: List of genuine chunk IDs present in retrieval context.

    Returns:
        Tuple of (valid_citations, hallucinated_citations).
    """
    valid = [cid for cid in found_citations if cid in context_chunk_ids]
    hallucinated = [cid for cid in found_citations if cid not in context_chunk_ids]
    return valid, hallucinated


def extract_and_validate_citations(
    raw_answer: str,
    context_chunks: list[Any],
) -> tuple[str, list[Citation], int]:
    """Extracts bracketed chunk citations, validates against context, and strips hallucinations.

    Args:
        raw_answer: Raw text response produced by LLM.
        context_chunks: List of genuine Chunk objects present in prompt context.

    Returns:
        Tuple of (cleaned_answer_text, list_of_valid_citations, hallucinated_count).
    """
    clean_text = raw_answer.strip()
    # Normalize curly apostrophes/quotes for robust refusal matching
    normalized_refusal = clean_text.replace("\u2019", "'").replace("`", "'")

    # Exact refusal invariant: if unanswerable, emit refusal without citations
    if normalized_refusal == REFUSAL_TEXT or REFUSAL_TEXT in normalized_refusal:
        return REFUSAL_TEXT, [], 0

    chunk_map: dict[str, Any] = {}
    for c in context_chunks:
        chk = c.chunk if hasattr(c, "chunk") else c
        cid = getattr(chk, "chunk_id", None) or (chk.get("chunk_id") if isinstance(chk, dict) else str(chk))
        chunk_map[cid] = chk

    found_cids = extract_citations(raw_answer)
    valid_cids, hallucinated_cids = validate_citations(found_cids, list(chunk_map.keys()))

    # Strip hallucinated citations from text
    cleaned_answer = raw_answer
    for fake_id in hallucinated_cids:
        cleaned_answer = cleaned_answer.replace(f"[{fake_id}]", "")

    # Normalize whitespace
    cleaned_answer = re.sub(r" +", " ", cleaned_answer).strip()

    # Construct unique Citation objects preserving first-occurrence order
    seen_ids: set[str] = set()
    citations: list[Citation] = []
    for cid in valid_cids:
        if cid not in seen_ids:
            seen_ids.add(cid)
            chk = chunk_map[cid]
            ticker = getattr(chk, "ticker", "") or (chk.get("ticker", "") if isinstance(chk, dict) else "")
            fy = getattr(chk, "fiscal_year", 0) or (chk.get("fiscal_year", 0) if isinstance(chk, dict) else 0)
            item = getattr(chk, "item", "") or (chk.get("item", "") if isinstance(chk, dict) else "")
            body = getattr(chk, "text", "") or (chk.get("text", "") if isinstance(chk, dict) else "")
            source = getattr(chk, "source_url", "") or (chk.get("source_url", "") if isinstance(chk, dict) else "")

            citations.append(
                Citation(
                    chunk_id=cid,
                    ticker=ticker,
                    fiscal_year=int(fy),
                    item=str(item),
                    snippet=body[:200].strip(),
                    source_url=source,
                    text=body.strip(),
                )
            )

    return cleaned_answer, citations, len(hallucinated_cids)


class BaselineRAGPipeline:
    """Baseline RAG Pipeline for question answering over SEC 10-K filings."""

    def __init__(
        self,
        retriever: Optional[Any] = None,
        llm: Optional[Any] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        index_dir: Optional[Path | str] = None,
    ) -> None:
        """Initializes the Baseline RAG pipeline.

        Args:
            retriever: Optional Retriever instance.
            llm: Optional LangChain ChatOpenAI instance.
            model: Optional model identifier string.
            temperature: Sampling temperature (default: 0.0).
            index_dir: Optional path to index directory if retriever not supplied.
        """
        self.index_dir = index_dir
        self._retriever = retriever
        self.model_name = model or settings.OPENROUTER_MODEL
        self.temperature = temperature
        self._llm = llm

    @property
    def retriever(self) -> Any:
        if self._retriever is None:
            from docpilot.retrieval.retriever import Retriever
            self._retriever = Retriever(index_dir=self.index_dir)
        return self._retriever

    @property
    def llm(self) -> Any:
        if self._llm is None:
            self._llm = get_llm(model=self.model_name, temperature=self.temperature)
        return self._llm

    def run(
        self,
        query: str,
        k: int = 5,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
        mode: str = "hybrid",
        rerank: bool = True,
        hits: Optional[list[Any]] = None,
    ) -> RAGResponse:
        """Executes synchronous baseline RAG pipeline.

        Args:
            query: Financial question string.
            k: Number of chunks to retrieve for prompt context (default: 5).
            ticker: Optional ticker symbol filter (e.g. 'NVDA').
            fiscal_year: Optional fiscal year filter (e.g. 2024).
            mode: Retrieval mode ('hybrid', 'dense', 'bm25').
            rerank: Whether to apply cross-encoder reranking.
            hits: Optional pre-retrieved hits to reuse.

        Returns:
            RAGResponse object.

        Raises:
            ValueError: If query is empty or whitespace-only.
        """
        if not query or not query.strip():
            raise ValueError("Query string cannot be empty or whitespace.")

        clean_query = query.strip()
        t_start = time.perf_counter()
        latencies: dict[str, float] = {}

        # Stage 1: Retrieval
        t_ret_start = time.perf_counter()
        if hits is None:
            # No try/except here on purpose: a broken index must surface as an error (the API maps
            # it to 503), never as "I couldn't find this in the filings", which would look like a
            # correct refusal and inflate the eval's refusal accuracy.
            hits = self.retriever.search(
                query=clean_query,
                k=k,
                mode=mode,
                rerank=rerank,
                ticker=ticker,
                fiscal_year=fiscal_year,
            )
        ret_ms = (time.perf_counter() - t_ret_start) * 1000.0
        latencies["retrieve_ms"] = round(ret_ms, 2)

        # Handle zero hits immediately with refusal
        if not hits:
            total_ms = (time.perf_counter() - t_start) * 1000.0
            latencies["llm_ms"] = 0.0
            latencies["total_ms"] = round(total_ms, 2)
            return RAGResponse(
                question=clean_query,
                answer=REFUSAL_TEXT,
                citations=[],
                hits=[],
                usage={"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost_usd": 0.0},
                latency_ms_by_stage=latencies,
                hallucinated_citations_count=0,
            )

        # Stage 2: Anti-Lost-in-the-Middle context formatting
        reordered_hits = reorder_lost_in_the_middle(hits)
        context_text = format_context_blocks(reordered_hits)
        user_prompt = USER_PROMPT_TEMPLATE.format(context=context_text, question=clean_query)

        # Stage 3: LLM generation with usage tracking
        tracker = UsageTracker(model=self.model_name)
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        t_llm_start = time.perf_counter()
        response = self.llm.invoke(messages, config={"callbacks": [tracker]})
        llm_ms = (time.perf_counter() - t_llm_start) * 1000.0
        latencies["llm_ms"] = round(llm_ms, 2)

        raw_answer = response.content if hasattr(response, "content") else str(response)

        # Stage 4: Citation validation and hallucination stripping
        context_chunks = [h.chunk if hasattr(h, "chunk") else h for h in hits]
        cleaned_answer, citations, fake_count = extract_and_validate_citations(raw_answer, context_chunks)

        total_ms = (time.perf_counter() - t_start) * 1000.0
        latencies["total_ms"] = round(total_ms, 2)

        return RAGResponse(
            question=clean_query,
            answer=cleaned_answer,
            citations=citations,
            hits=hits,
            usage=tracker.to_dict(),
            latency_ms_by_stage=latencies,
            hallucinated_citations_count=fake_count,
        )

    def query(
        self,
        question: str,
        k: int = 5,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
    ) -> RAGResponse:
        """Alias for run() matching test contracts."""
        return self.run(query=question, k=k, ticker=ticker, fiscal_year=fiscal_year)

    async def arun(
        self,
        query: str,
        k: int = 5,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
    ) -> RAGResponse:
        """Asynchronous execution for FastAPI and web UI integrations."""
        return await asyncio.to_thread(self.run, query, k, ticker, fiscal_year)


# Alias matching test contracts
RagPipeline = BaselineRAGPipeline
