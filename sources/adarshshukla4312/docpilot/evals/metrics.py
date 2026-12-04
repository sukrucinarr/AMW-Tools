"""Evaluation Metrics Framework for DocPilot.

Implements information retrieval and generation quality metrics per BUILD_SPEC.md §8.2:
- Retrieval: Recall@k (binary hit indicator in top-k) and Mean Reciprocal Rank (MRR).
- LLM Judge Correctness: Automated comparison of generated answer against reference answer
  allowing 1% numeric rounding tolerance.
- LLM Judge Faithfulness: Hallucination detection verifying all claims against retrieved context.
- Refusal Accuracy & Hallucinated Citation Rate: Negative question evaluation and citation fidelity.
- Latency & Cost Telemetry: Percentile latencies (p50, p95 via linear interpolation) and aggregate dollar costs.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Sequence

import numpy as np
from pydantic import BaseModel, Field

from docpilot.llm import get_llm
from docpilot.rag.prompts import REFUSAL_TEXT

logger = logging.getLogger("docpilot.evals.metrics")


# ==============================================================================
# 1. Retrieval Metrics
# ==============================================================================

def compute_recall_at_k(retrieved_chunk_ids: Sequence[str], gold_chunk_ids: Sequence[str], k: int = 5) -> float:
    """Calculates Recall@k for a single question.

    Returns 1.0 if at least one of the gold chunk IDs appears within the top-k
    retrieved chunk IDs; otherwise returns 0.0. If gold_chunk_ids is empty
    (e.g., for unanswerable questions), returns 0.0.
    """
    if not gold_chunk_ids:
        return 0.0
    top_k = retrieved_chunk_ids[:k]
    gold_set = set(gold_chunk_ids)
    for cid in top_k:
        if cid in gold_set:
            return 1.0
    return 0.0


def compute_mrr(retrieved_chunk_ids: Sequence[str], gold_chunk_ids: Sequence[str]) -> float:
    """Calculates Mean Reciprocal Rank (MRR) for a single question.

    Returns 1 / rank of the first relevant chunk in retrieved_chunk_ids (1-indexed).
    Returns 0.0 if no relevant chunk is retrieved.
    """
    if not gold_chunk_ids:
        return 0.0
    gold_set = set(gold_chunk_ids)
    for rank, cid in enumerate(retrieved_chunk_ids, start=1):
        if cid in gold_set:
            return 1.0 / rank
    return 0.0


# ==============================================================================
# 2. Refusal and Citation Hallucination Metrics
# ==============================================================================

def compute_refusal_accuracy(answer: str, citations: Sequence[Any]) -> float:
    """Evaluates whether an unanswerable inquiry was strictly refused.

    Returns 1.0 if the normalized answer matches the standard refusal text
    and zero citations are produced; returns 0.0 otherwise.
    """
    norm_answer = answer.strip().lower()
    norm_refusal = REFUSAL_TEXT.strip().lower()
    is_refusal = norm_answer == norm_refusal or norm_refusal in norm_answer
    has_no_citations = len(citations) == 0
    return 1.0 if (is_refusal and has_no_citations) else 0.0


def compute_citation_hallucination_rate(
    cited_chunk_ids: Sequence[str],
    retrieved_chunk_ids: Sequence[str],
) -> float:
    """Calculates the proportion of cited chunk IDs that were never retrieved.

    Returns:
        float between 0.0 (perfect citation fidelity) and 1.0 (all citations fabricated).
        Returns 0.0 if no citations were generated.
    """
    if not cited_chunk_ids:
        return 0.0
    retrieved_set = set(retrieved_chunk_ids)
    hallucinated = sum(1 for cid in cited_chunk_ids if cid not in retrieved_set)
    return hallucinated / len(cited_chunk_ids)


# ==============================================================================
# 3. LLM-as-a-Judge Structured Output Schemas & Prompts
# ==============================================================================

class CorrectnessJudgement(BaseModel):
    """Pydantic schema for LLM-judged answer correctness."""
    is_correct: bool = Field(
        description="True if the candidate answer conveys the same factual information as the reference answer."
    )
    reason: str = Field(description="One sentence explaining why the answer is correct or incorrect.")


class FaithfulnessJudgement(BaseModel):
    """Pydantic schema for LLM-judged context faithfulness."""
    is_faithful: bool = Field(
        description="True if every claim in the answer is supported by the provided context chunks."
    )
    reason: str = Field(description="One sentence citing which claims were unsupported if unfaithful.")


CORRECTNESS_PROMPT = """You are an expert financial auditor grading AI responses over SEC 10-K filings.
Evaluate whether the candidate answer is factually correct compared to the gold reference answer.

Guidelines:
1. Numerical Tolerance: Minor rounding differences within 1% of the value (e.g. $60.9B vs $60,922M) are CORRECT.
2. Fact Coverage: If the question requires multiple figures, all essential figures must be present.
3. Unanswerable: If the reference answer is a refusal, the candidate must refuse.

Question: {question}
Reference Answer: {reference_answer}
Candidate Answer: {candidate_answer}
"""

FAITHFULNESS_PROMPT = """You are an expert compliance auditor checking for hallucinations in financial reports.
Determine if EVERY factual statement and figure in the candidate answer is supported by the context snippets.

Guidelines:
1. Any claim not found in the context is a hallucination (is_faithful = False).
2. Numerical assertions must directly derive from the numbers in the context.
3. If the answer states 'I couldn't find this in the filings', it is faithful (is_faithful = True).

Context Snippets:
{context}

Candidate Answer:
{candidate_answer}
"""


async def judge_correctness(
    question: str,
    reference_answer: str,
    candidate_answer: str,
    model: str = "openai/gpt-4o-mini",
) -> CorrectnessJudgement:
    """Invokes LLM judge with structured output to score answer correctness (0 or 1)."""
    llm = get_llm(model=model, temperature=0.0)
    structured_llm = llm.with_structured_output(CorrectnessJudgement)

    prompt = CORRECTNESS_PROMPT.format(
        question=question,
        reference_answer=reference_answer,
        candidate_answer=candidate_answer,
    )
    result = await structured_llm.ainvoke(prompt)
    return result


async def judge_faithfulness(
    context_chunks: Sequence[str],
    candidate_answer: str,
    model: str = "openai/gpt-4o-mini",
) -> FaithfulnessJudgement:
    """Invokes LLM judge with structured output to score context faithfulness (0 or 1)."""
    if candidate_answer.strip().lower() == REFUSAL_TEXT.strip().lower():
        return FaithfulnessJudgement(is_faithful=True, reason="Standard refusal emitted; no unsupported claims.")

    llm = get_llm(model=model, temperature=0.0)
    structured_llm = llm.with_structured_output(FaithfulnessJudgement)

    joined_context = "\n---\n".join(context_chunks)
    prompt = FAITHFULNESS_PROMPT.format(
        context=joined_context,
        candidate_answer=candidate_answer,
    )
    result = await structured_llm.ainvoke(prompt)
    return result


# ==============================================================================
# 4. Latency and Aggregation Telemetry
# ==============================================================================

def compute_percentiles(values: Sequence[float]) -> dict[str, float]:
    """Computes p50 and p95 percentiles using linear interpolation (pandas default)."""
    if not values:
        return {"p50": 0.0, "p95": 0.0, "mean": 0.0}
    arr = np.array(values, dtype=float)
    return {
        "p50": float(np.percentile(arr, 50, method="linear")),
        "p95": float(np.percentile(arr, 95, method="linear")),
        "mean": float(np.mean(arr)),
    }
