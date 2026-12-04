"""Versioned Prompt Templates and Refusal Constraints for DocPilot Baseline RAG.

This module houses the system prompt, user prompt templates, formatting helpers,
and strict refusal constants for the baseline RAG generation pipeline.
"""

from __future__ import annotations

from typing import Any

PROMPT_VERSION: str = "1.0.0"

REFUSAL_TEXT: str = "I couldn't find this in the filings."

SYSTEM_PROMPT: str = """You are DocPilot, an expert financial analysis assistant specializing in SEC 10-K annual reports.
PROMPT_VERSION = "1.0.0"

Core Operating Instructions:
1. Strict Context Grounding: You must answer the user's question solely and exclusively based on the provided Filing Context excerpts. Do NOT extrapolate, speculate, or introduce external knowledge.
2. Mandatory Citations: Every single factual statement, figure, percentage, or assertion must be cited immediately with its corresponding chunk ID in brackets, formatted exactly as [chunk_id] (for example: [NVDA-2024-7-0012]).
3. Explicit Arithmetic Formulas: If an answer requires arithmetic or calculation (such as percentage change, growth rate, or profit margin), you must explicitly write out the arithmetic formula and the exact numeric values used from the context before providing the calculated result.
4. Verbatim Refusal Invariant: If the provided filing context does not contain sufficient factual evidence to answer the question, or if the question asks for information not present in the filings, you must reply with EXACTLY this string and nothing else:
I couldn't find this in the filings.
Do NOT apologize, do NOT provide partial guesses, and do NOT include any citations or introductory phrases when refusing.
"""

USER_PROMPT_TEMPLATE: str = """Filing Context:
---
{context}
---

Question: {question}

Provide a direct, factual answer with exact [chunk_id] citations for every claim:"""


def format_context_chunk(chunk_or_hit: Any) -> str:
    """Formats an individual chunk or Hit with its chunk_id header for LLM context injection.

    Matches test_int20: f"[{c['chunk_id']}]\n{c['text']}"
    """
    if hasattr(chunk_or_hit, "chunk"):
        chk = chunk_or_hit.chunk
    else:
        chk = chunk_or_hit

    cid = getattr(chk, "chunk_id", None) or (chk.get("chunk_id") if isinstance(chk, dict) else str(chk))
    text = getattr(chk, "text", None) or (chk.get("text") if isinstance(chk, dict) else str(chk))
    return f"[{cid}]\n{text.strip()}"


def format_context_blocks(chunks: list[Any]) -> str:
    """Combines a list of reordered chunks or hits into a unified context block."""
    return "\n\n".join(format_context_chunk(c) for c in chunks)
