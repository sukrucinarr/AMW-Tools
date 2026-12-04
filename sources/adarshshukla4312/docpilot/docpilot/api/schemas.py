"""Pydantic Request and Response Schemas for DocPilot FastAPI Service.

Defines API data models for:
- QueryRequest: User questions with optional filters and streaming flags
- QueryResponse: Structured financial answers with citations and telemetry
- HealthResponse: System readiness and chunk inventory statistics
- FilingRecord: SEC 10-K metadata from raw manifest
"""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class CitationModel(BaseModel):
    """Citation metadata identifying a specific SEC 10-K excerpt."""
    chunk_id: str = Field(description="Unique stable chunk identifier e.g. 'NVDA-2024-7-0012'")
    ticker: str = Field(description="Company ticker symbol e.g. NVDA, AMD, AAPL, MSFT, TSLA")
    fiscal_year: int = Field(description="Fiscal year of the filing")
    item: str = Field(description="10-K section item e.g. '7', '1A', '8'")
    snippet: str = Field(description="Short text excerpt from the filing chunk")
    source_url: str = Field(description="Direct URL to filing on SEC EDGAR")
    text: str = Field(default="", description="Full text of the cited chunk, so clients never have to show a cut-off excerpt")


class QueryRequest(BaseModel):
    """Incoming query payload for DocPilot."""
    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Financial inquiry to answer from SEC 10-K filings",
    )
    mode: Literal["auto", "rag", "agent"] = Field(
        default="agent",
        description="Execution mode: 'auto' (TypeSafe Jev router), 'rag' (Baseline RAG), or 'agent' (LangGraph Corrective-RAG)",
    )
    ticker: Optional[str] = Field(
        default=None,
        description="Optional filter by company ticker (e.g. 'NVDA')",
    )
    fiscal_year: Optional[int] = Field(
        default=None,
        description="Optional filter by fiscal year (e.g. 2024)",
    )
    thread_id: Optional[str] = Field(
        default=None,
        description="Session identifier for multi-turn conversation memory",
    )
    stream: bool = Field(
        default=False,
        description="If True, streams Server-Sent Events (SSE); if False, returns JSON",
    )


class QueryResponse(BaseModel):
    """Complete response payload for a query."""
    question: str
    mode: str
    answer: str
    citations: list[CitationModel] = Field(default_factory=list)
    grounded: bool = Field(default=True)
    latency_ms: float = Field(description="Total end-to-end latency in milliseconds")
    cost_usd: float = Field(description="Total estimated USD cost of OpenRouter API calls")
    trace: list[str] = Field(default_factory=list, description="Execution step trace")
    thread_id: Optional[str] = None


class HealthResponse(BaseModel):
    """Service health and model readiness payload."""
    status: Literal["ok", "degraded", "not_ready"]
    index_chunks: int = Field(description="Total number of chunks loaded in retrieval index")
    model: str = Field(description="Active OpenRouter generation model")
    embeddings_model: str = Field(description="Local embedding model identifier")
    reranker_model: str = Field(description="Local cross-encoder re-ranking model")


class FilingRecord(BaseModel):
    """SEC 10-K filing manifest record."""
    ticker: str
    company_name: str
    cik: int
    fiscal_year: int
    filing_date: str
    report_date: str
    accession_number: str
    primary_document: str
    source_url: str
    file_path: Optional[str] = None
    download_timestamp: Optional[str] = None
