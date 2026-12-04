"""Query mode router powered by TypeSafe Jev on OpenRouter Decisions API."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import time
from typing import Literal, Optional

import httpx

from docpilot.config import settings

logger = logging.getLogger("docpilot.router")

ResolvedMode = Literal["rag", "agent", "irrelevant"]

_ROUTER_INSTRUCTIONS = (
    "Classify whether this question is relevant to SEC 10-K filings "
    "(and which pipeline to use) or irrelevant/off-topic."
)

_ROUTER_CRITERIA: dict[ResolvedMode, str] = {
    "rag": (
        "Relevant to SEC 10-K financial filings (NVDA, AMD, AAPL, MSFT, TSLA): "
        "simple single-company factual lookup or disclosed risk with no arithmetic "
        "or cross-company comparison"
    ),
    "agent": (
        "Relevant to SEC 10-K financial filings (NVDA, AMD, AAPL, MSFT, TSLA): "
        "cross-company comparison, multi-year growth or margin calculation, "
        "arithmetic, or multi-hop reasoning"
    ),
    "irrelevant": (
        "Off-topic or non-financial query not answerable from corporate SEC 10-K "
        "filings (e.g., personal trivia like favorite food, general chitchat, "
        "weather, coding help, recipes, or unrelated topics)"
    ),
}


@dataclass(frozen=True)
class RouteDecision:
    """Result of routing a query between Baseline RAG ('rag') and Agent ('agent')."""

    mode: ResolvedMode
    confidence: float
    probabilities: dict[str, float]
    cost_usd: float
    latency_ms: float
    model: str
    fallback_reason: Optional[str] = None


def route_query(
    question: str,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    decisions_url: Optional[str] = None,
    timeout: float = 8.0,
) -> RouteDecision:
    """Classify a query into 'rag' or 'agent' via OpenRouter's TypeSafe Jev Decisions API.

    Falls back safely to 'agent' if the API key is missing or the request fails so
    routing never blocks answering a user's question.
    """
    t_start = time.perf_counter()
    selected_model = model or settings.JEV_ROUTER_MODEL
    endpoint = decisions_url or settings.OPENROUTER_DECISIONS_URL
    key = (api_key or settings.OPENROUTER_API_KEY or os.getenv("OPENROUTER_API_KEY") or "").strip()

    if not key:
        return RouteDecision(
            mode="agent",
            confidence=0.0,
            probabilities={},
            cost_usd=0.0,
            latency_ms=0.0,
            model=selected_model,
            fallback_reason="OPENROUTER_API_KEY is not configured",
        )

    payload = {
        "model": selected_model,
        "state": {"question": question},
        "questions": {
            "mode": {
                "type": "choice",
                "instructions": _ROUTER_INSTRUCTIONS,
                "criteria": _ROUTER_CRITERIA,
            }
        },
    }

    try:
        resp = httpx.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "X-Title": "DocPilot",
            },
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        body = resp.json()
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.warning("Jev router failed (%s); falling back to 'agent'.", exc)
        return RouteDecision(
            mode="agent",
            confidence=0.0,
            probabilities={},
            cost_usd=0.0,
            latency_ms=round(elapsed_ms, 2),
            model=selected_model,
            fallback_reason=str(exc),
        )

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    answer = body.get("answers", {}).get("mode", {})
    raw_choice = answer.get("choice")
    if raw_choice in ("rag", "agent", "irrelevant"):
        resolved: ResolvedMode = raw_choice
        fallback_reason = None
    else:
        resolved = "agent"
        fallback_reason = f"Unexpected choice: {raw_choice!r}"
    confidence = float(answer.get("confidence", 0.0) or 0.0)
    probabilities = {
        str(k): float(v)
        for k, v in (answer.get("probabilities") or {}).items()
    }
    cost = float((body.get("usage") or {}).get("cost", 0.0) or 0.0)
    resolved_model = str(body.get("model") or selected_model)

    return RouteDecision(
        mode=resolved,
        confidence=confidence,
        probabilities=probabilities,
        cost_usd=round(cost, 8),
        latency_ms=round(elapsed_ms, 2),
        model=resolved_model,
        fallback_reason=fallback_reason,
    )
