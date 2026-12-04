"""Corrective-RAG LangGraph State Machine for DocPilot.

Implements an agentic RAG workflow with:
- Structured query planning (decomposing cross-company comparisons into sub-queries)
- Hybrid retrieval with deduplication
- Relevance grading with conditional query rewriting (up to 2 iterations)
- Tool-augmented generation using safe AST calculator (up to 4 tool calls)
- Groundedness checking with single regeneration retry
- Session memory persistence via LangGraph SqliteSaver
"""

from __future__ import annotations

import logging
import sqlite3
import time
from typing import Any, Literal, Optional, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from docpilot.agent.tools import safe_calculate
from docpilot.config import settings
from docpilot.llm import UsageTracker, get_llm
from docpilot.rag.pipeline import Citation, extract_and_validate_citations, reorder_lost_in_the_middle
from docpilot.rag.prompts import REFUSAL_TEXT, SYSTEM_PROMPT, format_context_blocks
from docpilot.retrieval.retriever import Hit, Retriever

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Structured Output Schemas for Planning, Grading, and Groundedness
# ---------------------------------------------------------------------------

class SubQuery(BaseModel):
    """Sub-query plan specifying target company and search text."""
    query: str = Field(description="Search text to retrieve relevant 10-K passages")
    ticker: Optional[str] = Field(default=None, description="Company ticker symbol e.g. NVDA, AMD, AAPL, MSFT, TSLA")
    fiscal_year: Optional[int] = Field(default=None, description="Fiscal year integer e.g. 2024, 2025")


class QueryPlan(BaseModel):
    """Overall query decomposition plan."""
    needs_retrieval: bool = Field(default=True, description="Whether 10-K retrieval is necessary to answer the question")
    sub_queries: list[SubQuery] = Field(default_factory=list, description="List of targeted sub-queries")


class RelevanceGrade(BaseModel):
    """Evaluation of whether a chunk contains relevant facts."""
    chunk_id: str
    relevant: bool = Field(description="True if chunk contains information useful to answer the query")


class BatchRelevanceGrades(BaseModel):
    """Batch assessment of retrieved candidate chunks."""
    grades: list[RelevanceGrade] = Field(default_factory=list)


class GroundednessVerdict(BaseModel):
    """Assessment of whether all factual claims in the answer are grounded."""
    grounded: bool = Field(description="True if all claims and figures are strictly supported by cited chunks")
    unsupported_claims: list[str] = Field(default_factory=list, description="List of ungrounded or hallucinated claims if any")


# ---------------------------------------------------------------------------
# Agent State Definition
# ---------------------------------------------------------------------------

class AgentState(TypedDict):
    """State schema for the DocPilot Corrective-RAG LangGraph agent."""
    question: str
    plan: list[dict[str, Any]]
    hits: list[Hit]
    rewrites: int
    answer: str
    citations: list[dict[str, Any]]
    grounded: bool
    grounded_retries: int
    trace: list[str]
    usage: dict[str, Any]
    tool_steps: int
    thread_id: Optional[str]


# ---------------------------------------------------------------------------
# Safe Calculator Tool Wrapper for LangChain Tool Calling
# ---------------------------------------------------------------------------

@tool
def calculate(expression: str) -> str:
    """Safely calculates an arithmetic expression using AST evaluation without eval.
    Supports numbers, +, -, *, /, **, and parentheses.
    Example: '(60922 - 26974) / 26974 * 100'
    """
    return safe_calculate(expression)


# ---------------------------------------------------------------------------
# Agent Node Implementations
# ---------------------------------------------------------------------------

def _create_sqlite_checkpointer() -> SqliteSaver:
    """Create a thread-safe SQLite checkpointer backed by settings.CHAT_DB_PATH."""
    db_path = settings.CHAT_DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False, timeout=10.0)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


class DocPilotAgent:
    """Encapsulates the compiled LangGraph Corrective-RAG agent workflow."""

    def __init__(
        self,
        retriever: Optional[Retriever] = None,
        llm: Optional[Any] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        checkpointer: Optional[Any] = None,
    ) -> None:
        self.retriever = retriever or Retriever(auto_load=True)
        self.model_name = model or settings.OPENROUTER_MODEL
        self.temperature = temperature
        self._custom_llm = llm
        self.checkpointer = checkpointer or _create_sqlite_checkpointer()
        self.app = self._build_graph()

    def get_llm_instance(self) -> Any:
        if self._custom_llm is not None:
            return self._custom_llm
        return get_llm(model=self.model_name, temperature=self.temperature)

    def plan_node(self, state: AgentState) -> dict[str, Any]:
        """Node 1: Plan and decompose question into sub-queries."""
        question = state["question"]
        trace = list(state.get("trace", []))
        trace.append("Planning: Analyzing question and determining retrieval targets...")

        llm = self.get_llm_instance()
        plan_prompt = (
            "You are a financial research planner for SEC 10-K filings (NVDA, AMD, AAPL, MSFT, TSLA).\n"
            f"User Question: '{question}'\n"
            "Determine if 10-K retrieval is needed. If this is a cross-company comparison, create one sub-query "
            "per company. Tickers should be one of NVDA, AMD, AAPL, MSFT, TSLA.\n"
            "Important: Do NOT set fiscal_year unless the user explicitly specified a numerical year. Leave fiscal_year as None for latest filings."
        )

        try:
            planner = llm.with_structured_output(QueryPlan)
            plan_result: QueryPlan = planner.invoke([HumanMessage(content=plan_prompt)])
            sub_queries = [sq.model_dump() for sq in plan_result.sub_queries]
            if not sub_queries:
                sub_queries = [{"query": question, "ticker": None, "fiscal_year": None}]
        except Exception as exc:
            # Degrade to a single unfiltered search, but never silently: it changes behaviour.
            logger.warning("Planner failed, falling back to the raw question: %s", exc)
            trace.append(f"Planning FAILED ({type(exc).__name__}); using the raw question.")
            sub_queries = [{"query": question, "ticker": None, "fiscal_year": None}]

        trace.append(f"Plan created: {len(sub_queries)} sub-queries.")
        return {"plan": sub_queries, "trace": trace}

    def retrieve_node(self, state: AgentState) -> dict[str, Any]:
        """Node 2: Retrieve candidate chunks across all sub-queries and deduplicate."""
        plan = state.get("plan", [])
        trace = list(state.get("trace", []))
        trace.append(f"Retrieving: Executing hybrid search for {len(plan)} sub-queries...")

        merged_hits: dict[str, Hit] = {}
        for item in plan:
            q = item.get("query", "")
            t = item.get("ticker")
            fy = item.get("fiscal_year")
            results = self.retriever.search(q, k=5, mode="hybrid", rerank=True, ticker=t, fiscal_year=fy)
            if not results and fy is not None:
                # 10-K filings include prior-period comparison tables; fall back to unconstrained year search
                results = self.retriever.search(q, k=5, mode="hybrid", rerank=True, ticker=t, fiscal_year=None)
            for h in results:
                cid = h.chunk.chunk_id
                if cid not in merged_hits or h.score > merged_hits[cid].score:
                    merged_hits[cid] = h

        # Sort combined hits by descending score
        all_hits = sorted(merged_hits.values(), key=lambda x: x.score, reverse=True)[:10]
        trace.append(f"Retrieved {len(all_hits)} deduplicated candidate chunks.")
        return {"hits": all_hits, "trace": trace}

    def grade_node(self, state: AgentState) -> dict[str, Any]:
        """Node 3: Grade relevance of candidate chunks."""
        hits = state.get("hits", [])
        question = state.get("question", "")
        trace = list(state.get("trace", []))
        trace.append("Grading: Evaluating chunk relevance against user question...")

        if not hits:
            trace.append("Grading: Zero hits retrieved.")
            return {"hits": [], "trace": trace}

        llm = self.get_llm_instance()
        grade_prompt = (
            f"Question: {question}\n\n"
            "Assess whether each of the following filing excerpts contains relevant information to answer the question.\n\n"
        )
        for h in hits:
            grade_prompt += f"Chunk ID: {h.chunk.chunk_id}\nText: {h.chunk.text[:300]}\n---\n"

        filtered_hits: list[Hit] = []
        try:
            grader = llm.with_structured_output(BatchRelevanceGrades)
            grades: BatchRelevanceGrades = grader.invoke([HumanMessage(content=grade_prompt)])
            relevant_cids = {g.chunk_id for g in grades.grades if g.relevant}
            filtered_hits = [h for h in hits if h.chunk.chunk_id in relevant_cids]
        except Exception as exc:
            # Without grades we can't tell relevant from irrelevant, so keep everything and say so.
            logger.warning("Relevance grading failed, keeping all hits ungraded: %s", exc)
            trace.append(f"Grading FAILED ({type(exc).__name__}); keeping all hits ungraded.")
            filtered_hits = hits

        # If nothing is relevant we return an empty list on purpose: that is what routes the
        # graph to `rewrite` (see _should_rewrite), and after the rewrite budget `generate`
        # refuses on empty evidence instead of answering from irrelevant chunks.
        trace.append(f"Grading complete: {len(filtered_hits)} relevant chunks identified.")
        return {"hits": filtered_hits, "trace": trace}

    def rewrite_node(self, state: AgentState) -> dict[str, Any]:
        """Node 4: Rewrite search queries with 10-K financial terminology."""
        current_rewrites = state.get("rewrites", 0) + 1
        plan = state.get("plan", [])
        question = state.get("question", "")
        trace = list(state.get("trace", []))
        trace.append(f"Rewriting: Query refinement attempt {current_rewrites}...")

        llm = self.get_llm_instance()
        rewrite_prompt = (
            f"The previous search for '{question}' yielded insufficient relevant evidence in the SEC 10-K filings.\n"
            "Rewrite the sub-queries using formal SEC financial reporting terminology (e.g. 'Segment Reporting', "
            "'MD&A', 'Consolidated Statements of Operations', 'Item 7', 'Revenues by Geographic Region')."
        )
        try:
            planner = llm.with_structured_output(QueryPlan)
            rewritten_plan = planner.invoke([HumanMessage(content=rewrite_prompt)])
            new_sub_queries = [sq.model_dump() for sq in rewritten_plan.sub_queries]
            if not new_sub_queries:
                new_sub_queries = plan
        except Exception as exc:
            logger.warning("Query rewrite failed, retrying the previous plan: %s", exc)
            trace.append(f"Rewrite FAILED ({type(exc).__name__}); reusing the previous plan.")
            new_sub_queries = plan

        return {"plan": new_sub_queries, "rewrites": current_rewrites, "trace": trace}

    def generate_node(self, state: AgentState) -> dict[str, Any]:
        """Node 5: Generate answer with bound calculator tool (up to 4 tool calls)."""
        question = state["question"]
        hits = state.get("hits", [])
        trace = list(state.get("trace", []))
        trace.append("Generating: Synthesizing cited answer (binding AST calculator)...")

        if not hits:
            trace.append("Generation: No evidence available. Refusing query.")
            return {
                "answer": REFUSAL_TEXT,
                "citations": [],
                "grounded": True,
                "trace": trace,
            }

        reordered = reorder_lost_in_the_middle(hits)
        context_str = format_context_blocks(reordered)
        user_prompt = f"Filing Context:\n---\n{context_str}\n---\n\nQuestion: {question}\n\nAnswer with [chunk_id] citations:"

        llm = self.get_llm_instance()
        tools = [calculate]
        llm_with_tools = llm.bind_tools(tools)

        messages: list[BaseMessage] = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]

        # Tool execution loop (max 4 steps)
        max_tool_steps = 4
        current_step = 0

        while current_step < max_tool_steps:
            ai_msg = llm_with_tools.invoke(messages)
            messages.append(ai_msg)

            # Check if tools were called
            tool_calls = getattr(ai_msg, "tool_calls", None)
            if not tool_calls:
                break

            current_step += 1
            trace.append(f"Tool call step {current_step}: executing calculator tool.")
            for tc in tool_calls:
                fn_name = tc.get("name", "")
                args = tc.get("args", {})
                tc_id = tc.get("id", f"call_{current_step}")
                if fn_name == "calculate":
                    expr = args.get("expression", "")
                    calc_res = safe_calculate(expr)
                    messages.append(ToolMessage(tool_call_id=tc_id, content=calc_res))
                else:
                    messages.append(ToolMessage(tool_call_id=tc_id, content=f"Error: Unknown tool '{fn_name}'"))

        raw_answer = messages[-1].content if hasattr(messages[-1], "content") else str(messages[-1])
        context_chunks = [h.chunk for h in hits]
        cleaned_answer, citations, fake_count = extract_and_validate_citations(str(raw_answer), context_chunks)

        if fake_count > 0:
            trace.append(f"Citation validation: stripped {fake_count} hallucinated citation tags.")

        citation_dicts = [
            {
                "chunk_id": c.chunk_id,
                "ticker": c.ticker,
                "fiscal_year": c.fiscal_year,
                "item": c.item,
                "snippet": c.snippet,
                "source_url": c.source_url,
                "text": c.text,
            }
            for c in citations
        ]

        return {
            "answer": cleaned_answer,
            "citations": citation_dicts,
            "trace": trace,
            "tool_steps": current_step,
        }

    def check_grounded_node(self, state: AgentState) -> dict[str, Any]:
        """Node 6: Check groundedness of claims against context."""
        answer = state.get("answer", "")
        hits = state.get("hits", [])
        trace = list(state.get("trace", []))
        retries = state.get("grounded_retries", 0)

        # Refusal is inherently grounded
        if answer == REFUSAL_TEXT:
            return {"grounded": True, "trace": trace}

        trace.append("Groundedness: Validating evidence alignment...")
        llm = self.get_llm_instance()
        context_str = "\n".join(f"[{h.chunk.chunk_id}]: {h.chunk.text}" for h in hits)
        grounded_prompt = (
            f"Context:\n{context_str}\n\nAnswer: {answer}\n\n"
            "Evaluate whether every single claim in the answer is grounded in the provided context."
        )

        try:
            checker = llm.with_structured_output(GroundednessVerdict)
            verdict: GroundednessVerdict = checker.invoke([HumanMessage(content=grounded_prompt)])
            is_grounded = verdict.grounded
        except Exception as exc:
            # Fail CLOSED: if we couldn't verify the answer, we must not report it as verified.
            logger.warning("Groundedness check failed, marking answer unverified: %s", exc)
            trace.append(f"Groundedness check FAILED ({type(exc).__name__}); answer is unverified.")
            is_grounded = False

        trace.append(f"Groundedness check: {'PASSED' if is_grounded else 'UNGROUNDED'}.")
        return {"grounded": is_grounded, "grounded_retries": retries + 1, "trace": trace}

    def _should_rewrite(self, state: AgentState) -> Literal["rewrite", "generate"]:
        """Conditional routing: route to rewrite if hits < 2 and rewrites < 2."""
        hits = state.get("hits", [])
        rewrites = state.get("rewrites", 0)
        if len(hits) < 2 and rewrites < 2:
            return "rewrite"
        return "generate"

    def _should_retry_groundedness(self, state: AgentState) -> Literal["generate", "__end__"]:
        """Conditional routing: regenerate once if ungrounded and not yet retried."""
        grounded = state.get("grounded", True)
        retries = state.get("grounded_retries", 0)
        if not grounded and retries <= 1:
            return "generate"
        return "__end__"

    def _build_graph(self) -> Any:
        """Assembles and compiles the StateGraph."""
        builder = StateGraph(AgentState)

        builder.add_node("plan", self.plan_node)
        builder.add_node("retrieve", self.retrieve_node)
        builder.add_node("grade", self.grade_node)
        builder.add_node("rewrite", self.rewrite_node)
        builder.add_node("generate", self.generate_node)
        builder.add_node("check_grounded", self.check_grounded_node)

        builder.set_entry_point("plan")
        builder.add_edge("plan", "retrieve")
        builder.add_edge("retrieve", "grade")
        builder.add_conditional_edges(
            "grade",
            self._should_rewrite,
            {"rewrite": "rewrite", "generate": "generate"},
        )
        builder.add_edge("rewrite", "retrieve")
        builder.add_edge("generate", "check_grounded")
        builder.add_conditional_edges(
            "check_grounded",
            self._should_retry_groundedness,
            {"generate": "generate", "__end__": END},
        )

        return builder.compile(checkpointer=self.checkpointer)

    def run(self, question: str, thread_id: Optional[str] = None) -> dict[str, Any]:
        """Runs the LangGraph agent synchronously."""
        t_start = time.perf_counter()
        initial_state: AgentState = {
            "question": question,
            "plan": [],
            "hits": [],
            "rewrites": 0,
            "answer": "",
            "citations": [],
            "grounded": True,
            "grounded_retries": 0,
            "trace": [],
            "usage": {},
            "tool_steps": 0,
            "thread_id": thread_id,
        }

        # Callbacks in the run config propagate to every LLM call made inside the graph's nodes,
        # so one tracker sees the planner, grader, rewriter, generator and groundedness calls.
        tracker = UsageTracker(model=self.model_name)
        config = {
            "configurable": {"thread_id": thread_id or f"session_{int(time.time())}"},
            "callbacks": [tracker],
        }
        final_state = self.app.invoke(initial_state, config=config)
        total_ms = (time.perf_counter() - t_start) * 1000.0
        final_state["latency_ms_by_stage"] = {"total_ms": round(total_ms, 2)}
        final_state["usage"] = tracker.to_dict()
        return final_state

    def export_mermaid(self) -> str:
        """Exports the state graph as a Mermaid markdown string."""
        return self.app.get_graph().draw_mermaid()


def create_agent_graph(
    retriever: Optional[Retriever] = None,
    llm: Optional[Any] = None,
    index_dir: Optional[Any] = None,
    model: Optional[str] = None,
    temperature: float = 0.0,
) -> Any:
    """Factory function creating a compiled LangGraph agent instance."""
    if retriever is None and index_dir is not None:
        retriever = Retriever(index_dir=index_dir)
    agent = DocPilotAgent(retriever=retriever, llm=llm, model=model, temperature=temperature)
    return agent.app


def run_agent(question: str, thread_id: Optional[str] = None) -> dict[str, Any]:
    """Convenience function for executing the DocPilot agent."""
    agent = DocPilotAgent()
    return agent.run(question, thread_id=thread_id)
