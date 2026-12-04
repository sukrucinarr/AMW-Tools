"""Unit tests for the TypeSafe Jev query mode router and 'auto' API mode."""

from unittest.mock import MagicMock, patch

import httpx

from docpilot.api.schemas import QueryRequest
from docpilot.router import route_query


def test_query_request_accepts_auto_mode():
    req = QueryRequest(question="What was NVIDIA revenue?", mode="auto")
    assert req.mode == "auto"


def test_route_query_selects_rag():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "model": "typesafe/jev-1.14-20261014",
        "answers": {
            "mode": {
                "type": "choice",
                "choice": "rag",
                "probabilities": {"rag": 0.98, "agent": 0.02},
                "confidence": 0.96,
            }
        },
        "usage": {"cost": 0.000016},
    }

    with patch("docpilot.router.httpx.post", return_value=mock_resp) as post_mock:
        decision = route_query("What was NVIDIA's total revenue in fiscal 2026?", api_key="sk-test")

    assert decision.mode == "rag"
    assert decision.confidence == 0.96
    assert decision.cost_usd == 0.000016
    assert decision.fallback_reason is None
    assert post_mock.call_args.kwargs["json"]["model"] == "~typesafe/jev-latest"


def test_route_query_selects_agent():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "model": "typesafe/jev-1.14-20261014",
        "answers": {
            "mode": {
                "type": "choice",
                "choice": "agent",
                "probabilities": {"rag": 0.0, "agent": 1.0},
                "confidence": 1.0,
            }
        },
        "usage": {"cost": 0.000015},
    }

    with patch("docpilot.router.httpx.post", return_value=mock_resp):
        decision = route_query("Compare Microsoft and AMD data center growth", api_key="sk-test")

    assert decision.mode == "agent"
    assert decision.confidence == 1.0
    assert decision.fallback_reason is None


def test_route_query_selects_irrelevant():
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "model": "typesafe/jev-1.14-20261014",
        "answers": {
            "mode": {
                "type": "choice",
                "choice": "irrelevant",
                "probabilities": {"rag": 0.0, "agent": 0.0, "irrelevant": 1.0},
                "confidence": 1.0,
            }
        },
        "usage": {"cost": 0.000015},
    }

    with patch("docpilot.router.httpx.post", return_value=mock_resp):
        decision = route_query("What is Tesla's CEO's favorite breakfast food?", api_key="sk-test")

    assert decision.mode == "irrelevant"
    assert decision.confidence == 1.0
    assert decision.fallback_reason is None


def test_build_irrelevant_response_skips_retrieval():
    from docpilot.api.main import IRRELEVANT_QUERY_MESSAGE, _build_irrelevant_response
    from docpilot.router import RouteDecision

    req = QueryRequest(question="Write a poem about cats", mode="auto")
    decision = RouteDecision(
        mode="irrelevant",
        confidence=1.0,
        probabilities={"rag": 0.0, "agent": 0.0, "irrelevant": 1.0},
        cost_usd=0.000015,
        latency_ms=120.0,
        model="typesafe/jev-1.14-20261014",
    )
    res = _build_irrelevant_response(req, decision)
    assert res.mode == "irrelevant"
    assert res.answer == IRRELEVANT_QUERY_MESSAGE
    assert res.citations == []
    assert "Skipped document search and generation" in res.trace


def test_route_query_falls_back_to_agent_on_error():
    with patch("docpilot.router.httpx.post", side_effect=httpx.ConnectError("network down")):
        decision = route_query("What was NVIDIA revenue?", api_key="sk-test")

    assert decision.mode == "agent"
    assert decision.fallback_reason is not None


def test_route_query_falls_back_when_key_missing(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr("docpilot.router.settings.OPENROUTER_API_KEY", "")
    decision = route_query("What was NVIDIA revenue?", api_key="")
    assert decision.mode == "agent"
    assert decision.fallback_reason == "OPENROUTER_API_KEY is not configured"
