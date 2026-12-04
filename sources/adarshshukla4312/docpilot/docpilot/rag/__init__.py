"""Baseline RAG Subsystem for DocPilot.

Includes versioned prompt templates, strict refusal invariants, anti-lost-in-the-middle
context reordering, and citation validation with hallucination stripping.
"""

from docpilot.rag.pipeline import (
    BaselineRAGPipeline,
    Citation,
    RAGResponse,
    extract_and_validate_citations,
    reorder_lost_in_the_middle,
)
from docpilot.rag.prompts import (
    PROMPT_VERSION,
    REFUSAL_TEXT,
    SYSTEM_PROMPT,
    USER_PROMPT_TEMPLATE,
    format_context_blocks,
    format_context_chunk,
)

__all__ = [
    "BaselineRAGPipeline",
    "Citation",
    "RAGResponse",
    "extract_and_validate_citations",
    "reorder_lost_in_the_middle",
    "PROMPT_VERSION",
    "REFUSAL_TEXT",
    "SYSTEM_PROMPT",
    "USER_PROMPT_TEMPLATE",
    "format_context_blocks",
    "format_context_chunk",
]
