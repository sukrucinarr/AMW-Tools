"""FastAPI Application for DocPilot SEC 10-K Agentic RAG.

Provides REST and Server-Sent Events (SSE) streaming endpoints:
- GET /health: Service status, chunk inventory, and active models
- GET /filings: Downloaded SEC 10-K filings manifest
- POST /query: JSON or SSE streaming response with citations and telemetry
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import time
from typing import Any, AsyncGenerator, Optional
import uuid

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sse_starlette.sse import EventSourceResponse

from docpilot.agent.graph import DocPilotAgent
from docpilot.api.schemas import CitationModel, FilingRecord, HealthResponse, QueryRequest, QueryResponse
from docpilot.config import settings
from docpilot.rag.pipeline import BaselineRAGPipeline
from docpilot.retrieval.retriever import Retriever
from docpilot.router import RouteDecision, route_query
from docpilot.storage import ChatStore

logger = logging.getLogger("docpilot.api")
logging.basicConfig(
    level=getattr(logging, getattr(settings, "API_LOG_LEVEL", "INFO").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)

# Global shared application state loaded once during startup
app_state: dict[str, Any] = {
    "retriever": None,
    "rag_pipeline": None,
    "agent": None,
    "chat_store": None,
    "index_ready": False,
    "index_chunk_count": 0,
}


def _get_chat_store() -> ChatStore:
    store = app_state.get("chat_store")
    if store is None:
        store = ChatStore(settings.CHAT_DB_PATH)
        store.init()
        app_state["chat_store"] = store
    return store


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Lifespan context manager: initializes models, chat DB, and index once at startup."""
    _get_chat_store()
    if app_state.get("retriever") is not None and app_state.get("rag_pipeline") is not None:
        logger.info("Retrieval services already injected into app_state.")
        yield
        return

    logger.info("Initializing DocPilot API services and loading retrieval index...")

    faiss_path = settings.FAISS_INDEX_PATH
    bm25_path = settings.BM25_PATH
    chunks_path = settings.CHUNKS_PATH

    if faiss_path.is_file() and bm25_path.is_file() and chunks_path.is_file():
        try:
            # Load retriever and pipelines in worker thread to avoid blocking event loop
            def _load_retriever() -> Retriever:
                return Retriever(auto_load=True)

            retriever = await asyncio.to_thread(_load_retriever)
            app_state["retriever"] = retriever
            app_state["index_ready"] = True
            app_state["index_chunk_count"] = len(retriever.dense_index.chunks) if retriever.dense_index else 0
            app_state["rag_pipeline"] = BaselineRAGPipeline(retriever=retriever)
            app_state["agent"] = DocPilotAgent(retriever=retriever)
            logger.info("Retrieval index loaded successfully with %d chunks.", app_state["index_chunk_count"])
        except Exception as exc:
            logger.error("Failed to initialize retrieval index at startup: %s", exc)
            app_state["index_ready"] = False
    else:
        logger.warning(
            "Retrieval index files missing in %s. Run 'python scripts/build_index.py' to build.",
            settings.INDEX_DIR,
        )
        app_state["index_ready"] = False

    yield

    logger.info("Shutting down DocPilot API services.")
    app_state.clear()


app = FastAPI(
    title="DocPilot API",
    description="Agentic Financial RAG Assistant over SEC 10-K Filings",
    version="1.0.0",
    lifespan=lifespan,
)

# Enable CORS for Streamlit UI and local web frontends
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Returns system status, chunk inventory, and model configurations."""
    is_ready = app_state.get("index_ready", False)
    status_label = "ok" if is_ready else "degraded"

    return HealthResponse(
        status=status_label,
        index_chunks=app_state.get("index_chunk_count", 0),
        model=settings.OPENROUTER_MODEL,
        embeddings_model=settings.EMBEDDING_MODEL_NAME,
        reranker_model=settings.RERANK_MODEL_NAME,
    )


@app.get("/filings", response_model=list[FilingRecord])
async def list_filings() -> list[FilingRecord]:
    """Returns the catalog of downloaded SEC 10-K filings from manifest.json."""
    manifest_file = settings.MANIFEST_PATH
    if not manifest_file.is_file():
        return []

    try:
        data = await asyncio.to_thread(manifest_file.read_text, encoding="utf-8")
        records = json.loads(data)
        return [FilingRecord(**r) for r in records]
    except Exception as exc:
        logger.error("Error reading filings manifest: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Could not read filings manifest: {exc}",
        )


@app.get("/conversations")
async def list_conversations() -> list[dict[str, Any]]:
    """Returns persisted conversations from SQLite (seeded with 2 samples on first run)."""
    store = _get_chat_store()
    return await asyncio.to_thread(store.list_conversations)


@app.put("/conversations/{conversation_id}")
async def save_conversation(conversation_id: str, payload: dict[str, Any]) -> dict[str, str]:
    """Creates or updates a conversation and its turns in SQLite."""
    store = _get_chat_store()
    payload = {**payload, "id": conversation_id}
    await asyncio.to_thread(store.save_conversation, payload)
    return {"status": "ok", "id": conversation_id}


@app.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str) -> dict[str, Any]:
    """Deletes a conversation from SQLite."""
    store = _get_chat_store()
    deleted = await asyncio.to_thread(store.delete_conversation, conversation_id)
    return {"deleted": deleted, "id": conversation_id}


async def _execute_rag(req: QueryRequest, req_id: str) -> QueryResponse:
    """Helper executing Baseline RAG in thread pool."""
    pipeline = app_state.get("rag_pipeline")
    if not pipeline:
        retriever = app_state.get("retriever")
        pipeline = BaselineRAGPipeline(retriever=retriever)

    resp = await asyncio.to_thread(
        pipeline.run,
        query=req.question,
        k=5,
        ticker=req.ticker,
        fiscal_year=req.fiscal_year,
    )

    citations = [
        CitationModel(
            chunk_id=c.chunk_id,
            ticker=c.ticker,
            fiscal_year=c.fiscal_year,
            item=c.item,
            snippet=c.snippet,
            source_url=c.source_url,
            text=c.text,
        )
        for c in resp.citations
    ]

    total_latency = resp.latency_ms_by_stage.get("total_ms", 0.0)
    cost = resp.usage.get("cost_usd", 0.0)

    logger.info("[%s] RAG Query completed in %.1fms | Cost: $%.6f", req_id, total_latency, cost)

    return QueryResponse(
        question=req.question,
        mode="rag",
        answer=resp.answer,
        citations=citations,
        grounded=True,
        latency_ms=total_latency,
        cost_usd=cost,
        trace=[f"Retrieved {len(resp.hits)} chunks", "Generated cited answer"],
        thread_id=req.thread_id,
    )


async def _execute_agent(req: QueryRequest, req_id: str) -> QueryResponse:
    """Helper executing LangGraph agent in thread pool."""
    agent: Optional[DocPilotAgent] = app_state.get("agent")
    if not agent:
        retriever = app_state.get("retriever")
        agent = DocPilotAgent(retriever=retriever)

    t_start = time.perf_counter()
    state = await asyncio.to_thread(agent.run, question=req.question, thread_id=req.thread_id)
    total_ms = (time.perf_counter() - t_start) * 1000.0

    citations = [
        CitationModel(
            chunk_id=c.get("chunk_id", ""),
            ticker=c.get("ticker", ""),
            fiscal_year=c.get("fiscal_year", 0),
            item=c.get("item", ""),
            snippet=c.get("snippet", ""),
            source_url=c.get("source_url", ""),
            text=c.get("text", ""),
        )
        for c in state.get("citations", [])
    ]

    cost = state.get("usage", {}).get("cost_usd", 0.0)
    logger.info("[%s] Agent Query completed in %.1fms | Cost: $%.6f", req_id, total_ms, cost)

    return QueryResponse(
        question=req.question,
        mode="agent",
        answer=state.get("answer", ""),
        citations=citations,
        grounded=state.get("grounded", True),
        latency_ms=round(total_ms, 2),
        cost_usd=round(cost, 6),
        trace=state.get("trace", []),
        thread_id=req.thread_id,
    )


IRRELEVANT_QUERY_MESSAGE = (
    "This doesn't look like a relevant query for DocPilot. "
    "Ask a question about the SEC 10-K filings for NVIDIA, AMD, Apple, Microsoft, or Tesla."
)


def _format_route_trace(decision: RouteDecision) -> str:
    """Formats a human-readable trace entry for a Jev auto-routing decision."""
    labels = {"rag": "Baseline", "agent": "Agent", "irrelevant": "Off-topic"}
    label = labels[decision.mode]
    if decision.fallback_reason:
        return f"Router fallback -> {label} ({decision.fallback_reason})"
    return f"Routed via TypeSafe Jev -> {label} (confidence {decision.confidence:.2f})"


def _build_irrelevant_response(req: QueryRequest, decision: RouteDecision) -> QueryResponse:
    """Deterministic response when Jev classifies a query as off-topic (no retrieval or LLM)."""
    return QueryResponse(
        question=req.question,
        mode="irrelevant",
        answer=IRRELEVANT_QUERY_MESSAGE,
        citations=[],
        grounded=True,
        latency_ms=round(decision.latency_ms, 2),
        cost_usd=round(decision.cost_usd, 8),
        trace=[_format_route_trace(decision), "Skipped document search and generation"],
        thread_id=req.thread_id,
    )


def _apply_route_telemetry(res: QueryResponse, decision: RouteDecision) -> QueryResponse:
    """Merges routing latency, cost, and trace into the final QueryResponse."""
    res.latency_ms = round(res.latency_ms + decision.latency_ms, 2)
    res.cost_usd = round(res.cost_usd + decision.cost_usd, 8)
    res.trace = [_format_route_trace(decision), *res.trace]
    return res


async def _sse_stream_generator(req: QueryRequest, req_id: str) -> AsyncGenerator[dict[str, str], None]:
    """Generates Server-Sent Events for live streaming query execution."""
    active_mode = req.mode
    decision: Optional[RouteDecision] = None

    if req.mode == "auto":
        yield {
            "event": "step",
            "data": json.dumps({"step": "routing", "message": "Checking query with TypeSafe Jev"}),
        }
        decision = await asyncio.to_thread(route_query, req.question)
        active_mode = decision.mode
        yield {
            "event": "step",
            "data": json.dumps({"step": "routed", "message": _format_route_trace(decision)}),
        }

    if active_mode == "irrelevant" and decision is not None:
        res = _build_irrelevant_response(req, decision)
    else:
        yield {
            "event": "step",
            "data": json.dumps({"step": "planning", "message": "Analyzing question and identifying target filings..."}),
        }
        await asyncio.sleep(0.05)

        yield {
            "event": "step",
            "data": json.dumps({"step": "retrieving", "message": "Executing hybrid BM25 + FAISS search..."}),
        }
        await asyncio.sleep(0.05)

        if active_mode == "rag":
            res = await _execute_rag(req, req_id)
        else:
            yield {
                "event": "step",
                "data": json.dumps({"step": "grading", "message": "Evaluating chunk relevance and checking groundedness..."}),
            }
            res = await _execute_agent(req, req_id)

        if decision is not None:
            _apply_route_telemetry(res, decision)

    # Stream answer tokens in chunks
    words = res.answer.split(" ")
    for i in range(0, len(words), 3):
        token_chunk = " ".join(words[i:i + 3]) + (" " if i + 3 < len(words) else "")
        yield {
            "event": "token",
            "data": json.dumps({"token": token_chunk}),
        }
        await asyncio.sleep(0.02)

    # Final event delivering complete structured QueryResponse
    yield {
        "event": "final",
        "data": res.model_dump_json(),
    }


@app.post("/query")
async def query(req: QueryRequest, request: Request) -> Any:
    """Processes financial questions over SEC 10-K filings."""
    req_id = str(uuid.uuid4())[:8]
    logger.info("[%s] Incoming query (mode=%s, stream=%s): '%s'", req_id, req.mode, req.stream, req.question[:60])

    # Check index availability
    if not app_state.get("index_ready", False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Retrieval index not found. Please run 'python scripts/build_index.py' first.",
        )

    if req.stream:
        return EventSourceResponse(_sse_stream_generator(req, req_id))

    if req.mode == "auto":
        decision = await asyncio.to_thread(route_query, req.question)
        logger.info("[%s] %s", req_id, _format_route_trace(decision))
        if decision.mode == "irrelevant":
            return _build_irrelevant_response(req, decision)
        res = await (_execute_rag(req, req_id) if decision.mode == "rag" else _execute_agent(req, req_id))
        return _apply_route_telemetry(res, decision)
    if req.mode == "rag":
        return await _execute_rag(req, req_id)
    elif req.mode == "agent":
        return await _execute_agent(req, req_id)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported mode '{req.mode}'. Use 'auto', 'rag', or 'agent'.",
        )
