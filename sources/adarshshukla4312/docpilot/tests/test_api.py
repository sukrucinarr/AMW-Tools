"""FastAPI Integration and Endpoint Verification Tests for DocPilot.

Tests all REST endpoints and Server-Sent Events (SSE) streaming:
- GET /health: Status 200, valid schema, model metadata
- GET /filings: Status 200, returns filings manifest
- POST /query (JSON): Status 200, answers with citations and telemetry
- POST /query (SSE): Valid event sequence (step -> token -> final)
- Request validation: Status 422 on invalid/empty question
- Service unavailable: Status 503 when index is missing
All tests execute without network egress by injecting mock LLM handlers.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from docpilot.api.main import app, app_state
from docpilot.api.schemas import QueryResponse
from docpilot.rag.pipeline import Citation, RAGResponse
from docpilot.retrieval.retriever import Chunk, Hit


@pytest.fixture
def mock_retriever() -> MagicMock:
    """Creates a mock Retriever instance with sample chunks."""
    retriever = MagicMock()
    sample_chunk = Chunk(
        chunk_id="NVDA-2024-7-0001",
        text="In fiscal 2024, NVIDIA reported total revenue of $60,922 million, up 126% from fiscal 2023.",
        ticker="NVDA",
        company="NVIDIA CORP",
        fiscal_year=2024,
        item="7",
        section_title="Management's Discussion and Analysis",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/nvda-20240128.htm",
    )
    hit = Hit(chunk=sample_chunk, score=0.95, retrievers=["hybrid"])
    retriever.search.return_value = [hit]
    retriever.dense_index = MagicMock()
    retriever.dense_index.chunks = [sample_chunk]
    return retriever


@pytest.fixture
def client(mock_retriever: MagicMock) -> TestClient:
    """Initializes TestClient with populated app_state."""
    app_state["retriever"] = mock_retriever
    app_state["index_ready"] = True
    app_state["index_chunk_count"] = 1

    # Mock baseline pipeline response
    sample_citation = Citation(
        chunk_id="NVDA-2024-7-0001",
        ticker="NVDA",
        fiscal_year=2024,
        item="7",
        snippet="In fiscal 2024, NVIDIA reported total revenue of $60,922 million...",
        source_url="https://www.sec.gov/Archives/edgar/data/1045810/nvda-20240128.htm",
    )
    mock_pipeline = MagicMock()
    mock_pipeline.run.return_value = RAGResponse(
        question="What was NVIDIA revenue?",
        answer="In fiscal 2024, NVIDIA reported total revenue of $60,922 million [NVDA-2024-7-0001].",
        citations=[sample_citation],
        hits=mock_retriever.search.return_value,
        usage={"prompt_tokens": 120, "completion_tokens": 25, "cost_usd": 0.00015},
        latency_ms_by_stage={"total_ms": 350.0, "retrieve_ms": 50.0, "llm_ms": 300.0},
        hallucinated_citations_count=0,
    )
    app_state["rag_pipeline"] = mock_pipeline

    # Mock agent response
    mock_agent = MagicMock()
    mock_agent.run.return_value = {
        "question": "What was NVIDIA revenue?",
        "answer": "NVIDIA revenue reached $60,922 million in fiscal 2024 [NVDA-2024-7-0001].",
        "citations": [sample_citation.__dict__],
        "grounded": True,
        "trace": ["Planning", "Retrieving", "Grading", "Generating"],
        "usage": {"cost_usd": 0.0002},
    }
    app_state["agent"] = mock_agent

    with TestClient(app) as test_client:
        yield test_client


def test_get_health_ok(client: TestClient) -> None:
    """Verifies GET /health returns 200 with ok status and chunk count."""
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["index_chunks"] == 1
    assert "model" in data
    assert "embeddings_model" in data


def test_get_filings(client: TestClient) -> None:
    """Verifies GET /filings reads manifest correctly."""
    resp = client.get("/filings")
    assert resp.status_code == 200
    filings = resp.json()
    assert isinstance(filings, list)
    if filings:
        first = filings[0]
        assert "ticker" in first
        assert "fiscal_year" in first
        assert "accession_number" in first


def test_post_query_rag_json(client: TestClient) -> None:
    """Verifies POST /query in RAG mode returning structured JSON."""
    payload = {
        "question": "What was NVIDIA's revenue in fiscal 2024?",
        "mode": "rag",
        "stream": False,
    }
    resp = client.post("/query", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "rag"
    assert "60,922 million" in data["answer"]
    assert len(data["citations"]) > 0
    assert data["citations"][0]["chunk_id"] == "NVDA-2024-7-0001"
    assert data["grounded"] is True
    assert data["latency_ms"] > 0


def test_post_query_agent_json(client: TestClient) -> None:
    """Verifies POST /query in Agent mode returning structured JSON."""
    payload = {
        "question": "Compare NVIDIA and AMD data center growth",
        "mode": "agent",
        "stream": False,
    }
    resp = client.post("/query", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "agent"
    assert "answer" in data
    assert len(data["trace"]) > 0


def test_post_query_validation_errors(client: TestClient) -> None:
    """Verifies 422 Unprocessable Entity on invalid request payloads."""
    # Empty question
    resp = client.post("/query", json={"question": "", "mode": "rag"})
    assert resp.status_code == 422

    # Overly long question (> 1000 chars)
    long_question = "A" * 1001
    resp = client.post("/query", json={"question": long_question, "mode": "rag"})
    assert resp.status_code == 422


def test_post_query_missing_index_503(client: TestClient) -> None:
    """Verifies 503 Service Unavailable when index is not ready."""
    app_state["index_ready"] = False
    resp = client.post("/query", json={"question": "What is revenue?", "mode": "rag"})
    assert resp.status_code == 503
    assert "Retrieval index not found" in resp.json()["detail"]
    # Restore index_ready
    app_state["index_ready"] = True


def test_post_query_sse_streaming(client: TestClient) -> None:
    """Verifies POST /query with stream=True emits valid Server-Sent Events."""
    payload = {
        "question": "What are Apple's main supply chain risks?",
        "mode": "rag",
        "stream": True,
    }
    resp = client.post("/query", json=payload)
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("content-type", "")

    events: list[dict[str, Any]] = []
    current_event = "message"
    for line in resp.text.split("\n"):
        line = line.strip()
        if line.startswith("event:"):
            current_event = line.replace("event:", "").strip()
        elif line.startswith("data:"):
            data_str = line.replace("data:", "").strip()
            events.append({"event": current_event, "data": data_str})

    event_types = [e["event"] for e in events]
    assert "step" in event_types, "SSE stream must emit progress step events"
    assert "final" in event_types, "SSE stream must conclude with final QueryResponse event"

    # Validate final payload matches QueryResponse schema
    final_event = next(e for e in events if e["event"] == "final")
    final_data = json.loads(final_event["data"])
    assert "answer" in final_data
    assert "citations" in final_data
