"""
DocPilot E2E Test Suite - Tier 4: Real-World Application Scenarios
File: tests/e2e/test_tier4_scenarios.py

Genuine acceptance tests for realistic financial analyst workflows:
1. NVDA vs AMD R&D Expense Comparison & Percentage Difference Calculation.
2. TSLA Automotive Gross Margin Calculation from Financial Table.
3. MSFT Intelligent Cloud Revenue & Growth via FastAPI Asynchronous SSE Stream.
4. Unanswerable Query Refusal Enforcing Exact String Match.
5. Multi-Turn Conversational Session with Coreference Resolution and Thread Isolation.

All scenarios invoke genuine production contracts (docpilot.agent.graph, docpilot.api.main)
and are decorated with canonical @pytest.mark.xfail declarations for pending milestones.
"""

import json
from pathlib import Path
from typing import Any, Dict, List
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


# ==============================================================================
# SCENARIO 1: NVDA vs AMD R&D Comparison & Calculation
# ==============================================================================
@pytest.mark.xfail(reason="Milestones M2/M3/M4 pending in Implementation Track: docpilot.agent.graph not yet implemented")
def test_scenario1_nvda_vs_amd_rd_expense_comparison(mock_index_dir: Path):
    """
    Scenario 1:
    Tests multi-company query planning, dual 10-K filing retrieval, financial table
    extraction, safe AST percentage difference calculation, and multi-filing citation attribution.
    Exercised Features: F6-F8, F12-F14, F17, F20-F28, F36-F44.
    """
    from docpilot.agent.graph import create_agent_graph

    agent = create_agent_graph(index_dir=mock_index_dir)
    query = "Compare NVIDIA and AMD research and development expenses in fiscal 2024 and calculate the percentage difference."
    response = agent.invoke({"question": query})

    # 1. State Plan Assertions
    trace = response.get("trace", [])
    assert len(trace) >= 4, "Trace must log execution steps"
    plan_step = next(s for s in trace if s["node"] == "plan")
    sub_queries = plan_step["details"]["plan"]
    assert any(sq.get("ticker") == "NVDA" for sq in sub_queries), "Must plan subquery for NVDA"
    assert any(sq.get("ticker") == "AMD" for sq in sub_queries), "Must plan subquery for AMD"

    # 2. Retrieval & Citation Attribution
    citations = response.get("citations", [])
    retrieved_tickers = {c.ticker if hasattr(c, "ticker") else c.get("ticker") for c in citations}
    assert "NVDA" in retrieved_tickers, "NVDA citation must be attributed"
    assert "AMD" in retrieved_tickers, "AMD citation must be attributed"
    assert len(citations) >= 2, "Must cite both company filings"

    # 3. Tool Execution Assertions
    calc_steps = [s for s in trace if s["node"] == "calculator"]
    assert len(calc_steps) >= 1, "Calculator tool must be executed"
    calc_expr = calc_steps[0]["details"]["expression"]
    assert "8675" in calc_expr, "Expression must use NVDA R&D figure $8,675M"
    assert "5819" in calc_expr, "Expression must use AMD R&D figure $5,819M"

    # 4. Final Answer & Groundedness Invariants
    answer = response.get("answer", "")
    assert "8,675" in answer or "8675" in answer, "Answer must state NVDA R&D expense"
    assert "5,819" in answer or "5819" in answer, "Answer must state AMD R&D expense"
    assert "49.1%" in answer or "49.08" in answer, "Answer must state percentage difference"
    assert response.get("grounded") is True, "Answer must be verified as grounded"


# ==============================================================================
# SCENARIO 2: TSLA Automotive Gross Margin Calculation from Table
# ==============================================================================
@pytest.mark.xfail(reason="Milestones M2/M3/M4 pending in Implementation Track: docpilot.agent.graph not yet implemented")
def test_scenario2_tsla_automotive_gross_margin_calculation(mock_index_dir: Path):
    """
    Scenario 2:
    Tests table parsing preservation, single-company retrieval, AST tool division
    for financial gross margin ratio, and citation grounding.
    Exercised Features: F13, F17, F28, F36, F42, F43.
    """
    from docpilot.agent.graph import create_agent_graph

    agent = create_agent_graph(index_dir=mock_index_dir)
    query = "Calculate Tesla's automotive gross margin from the 2023 10-K filing."
    response = agent.invoke({"question": query})

    # 1. Document Extraction Verification
    citations = response.get("citations", [])
    assert any("82,419" in (c.snippet if hasattr(c, "snippet") else c.get("snippet", "")) or
               "82419" in (c.snippet if hasattr(c, "snippet") else c.get("snippet", "")) for c in citations), \
        "Citation snippet must contain automotive revenue line item"

    # 2. Tool Invocation Verification
    trace = response.get("trace", [])
    calc_steps = [s for s in trace if s["node"] == "calculator"]
    assert len(calc_steps) >= 1, "Calculator must be invoked for ratio calculation"
    calc_expr = calc_steps[0]["details"]["expression"]
    assert "82419" in calc_expr, "Calculation must divide by automotive revenues $82,419M"

    # 3. Mathematical Precision & Groundedness Invariants
    answer = response.get("answer", "")
    assert any(pct in answer for pct in ("20.99%", "20.98%", "21.0%")), \
        "Answer must state calculated automotive gross margin ~20.99%"
    assert response.get("grounded") is True, "Answer must be grounded in TSLA filing"
    retrieved_tickers = {c.ticker if hasattr(c, "ticker") else c.get("ticker") for c in citations}
    assert retrieved_tickers == {"TSLA"}, "All citations must originate from TSLA"


# ==============================================================================
# SCENARIO 3: MSFT Cloud Revenue Breakdown & Growth with FastAPI SSE Stream
# ==============================================================================
@pytest.mark.xfail(reason="Milestones M2/M3/M4 pending in Implementation Track: docpilot.api.main not yet implemented")
def test_scenario3_msft_cloud_revenue_fastapi_sse_streaming():
    """
    Scenario 3:
    Tests multi-segment extraction served through asynchronous Server-Sent Events
    streaming endpoint emitting step, token, citation, and final payloads.
    Exercised Features: F12-F14, F26-F28, F34, F46-F47.
    """
    from fastapi.testclient import TestClient
    from docpilot.api.main import app

    client = TestClient(app)
    payload = {
        "question": "What was Microsoft's Intelligent Cloud revenue and growth rate in fiscal 2024?",
        "mode": "agent",
        "stream": True,
    }
    with client.stream("POST", "/query", json=payload) as response:
        assert response.status_code == 200, f"Expected HTTP 200, got {response.status_code}"
        assert "text/event-stream" in response.headers["content-type"], "Must return text/event-stream content type"

        events = []
        current_event = "message"
        for line in response.iter_lines():
            line = line.strip()
            if not line:
                current_event = "message"
                continue
            if line.startswith("event:"):
                current_event = line.replace("event:", "").strip()
            elif line.startswith("data:"):
                data_str = line.replace("data:", "").strip()
                try:
                    data = json.loads(data_str)
                except Exception:
                    data = {"raw": data_str}
                events.append((current_event, data))

        event_types = [e[0] for e in events]
        assert "step" in event_types, "Stream must emit step progression events"
        assert "token" in event_types, "Stream must emit token streaming chunks"
        assert "citation" in event_types, "Stream must emit citation notification events"
        assert "final" in event_types, "Stream must emit final response payload"

        # Final Payload Verification
        final_event = next(e[1] for e in events if e[0] == "final")
        assert "105,362" in final_event["answer"], "Final answer must state Intelligent Cloud revenue $105,362M"
        assert "20%" in final_event["answer"], "Final answer must state 20% growth rate"
        assert final_event["citations"][0]["ticker"] == "MSFT", "Citation must attribute to MSFT"
        assert final_event["grounded"] is True, "Final event must confirm grounded answer"


# ==============================================================================
# SCENARIO 4: Unanswerable Query Refusal Enforcing Exact Specification Match
# ==============================================================================
@pytest.mark.xfail(reason="Milestones M2/M3/M4 pending in Implementation Track: docpilot.agent.graph not yet implemented")
def test_scenario4_unanswerable_query_refusal_exact_match(mock_index_dir: Path):
    """
    Scenario 4:
    Tests retrieval of non-existent facts, relevance grader rejection, rewrite loop cap,
    and strict verbatim refusal emission with zero hallucinated citations.
    Exercised Features: F31, F34, F40, F41, F43.
    """
    from docpilot.agent.graph import create_agent_graph

    agent = create_agent_graph(index_dir=mock_index_dir)
    query = "What is Tesla's CEO's favourite food?"
    response = agent.invoke({"question": query})

    # 1. Exact Verbatim Refusal Invariant (BUILD_SPEC §1, §6.4)
    answer = response.get("answer", "")
    assert answer.strip() == "I couldn't find this in the filings.", \
        "Unanswerable question must emit verbatim refusal text"

    # 2. Zero Hallucinated Citations Invariant
    citations = response.get("citations", [])
    assert len(citations) == 0, "Refusal responses must contain zero citations"

    # 3. Rewrite Loop Cap Enforcement Invariant
    trace = response.get("trace", [])
    rewrite_steps = [s for s in trace if s["node"] == "rewrite"]
    assert len(rewrite_steps) == 2, "Agent must attempt exactly 2 rewrites before terminating"


# ==============================================================================
# SCENARIO 5: Multi-Turn Conversational Session with LangGraph MemorySaver
# ==============================================================================
@pytest.mark.xfail(reason="Milestones M2/M3/M4 pending in Implementation Track: docpilot.agent.graph not yet implemented")
def test_scenario5_multiturn_conversational_session(mock_index_dir: Path):
    """
    Scenario 5:
    Tests multi-turn session persistence, coreference resolution ("its Services segment",
    "in that same year"), and thread isolation between different users.
    Exercised Features: F37, F38, F44, F46.
    """
    from docpilot.agent.graph import create_agent_graph

    agent = create_agent_graph(index_dir=mock_index_dir)
    session_id = "session_e2e_multiturn_test_88"

    # --- Turn 1: Initial Question ---
    q1 = "What was Apple's total revenue in fiscal 2023?"
    res1 = agent.invoke({"question": q1}, {"configurable": {"thread_id": session_id}})
    assert "383,285" in str(res1.get("answer", "")), "Turn 1 must answer with Apple's total revenue $383,285M"
    assert any(c.get("ticker") == "AAPL" for c in res1.get("citations", [])), "Turn 1 must cite Apple filing"

    # --- Turn 2: Context-Dependent Follow-up ---
    q2 = "What about its Services segment revenue in that same year?"
    res2 = agent.invoke({"question": q2}, {"configurable": {"thread_id": session_id}})

    # Assert Coreference and Temporal Resolution
    assert "85,200" in str(res2.get("answer", "")), "Turn 2 must resolve 'Services segment' and 'same year' to Apple FY2023 Services $85,200M"
    assert any(c.get("ticker") == "AAPL" for c in res2.get("citations", [])), "Turn 2 must cite Apple"
    assert res2.get("grounded") is True, "Turn 2 response must be grounded"

    # --- Turn 3: Isolation Check on Fresh Thread ---
    q3_isolated = "What about its Services segment revenue in that same year?"
    res3 = agent.invoke({"question": q3_isolated}, {"configurable": {"thread_id": "fresh_isolated_session_99"}})
    # Must NOT inherit Apple FY2023 context
    assert "383,285" not in str(res3.get("answer", "")), "Fresh thread must not inherit prior thread's company or revenue figures"
    assert "85,200" not in str(res3.get("answer", "")), "Fresh thread must not inherit prior thread's services figure"
