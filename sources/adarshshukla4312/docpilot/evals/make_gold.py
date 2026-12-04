"""Drafts the evaluation set from REAL chunks of the indexed filings, for human review.

Why this design: an eval set is only as good as its answers. Questions written from a model's
memory drift from what the filings actually say (wrong fiscal year, stale figures) and their
"gold" chunks are guesses. Here every draft question is generated FROM sampled chunks, so:
  - the reference answer is grounded in text we can show the reviewer (`source_excerpts`),
  - `gold_chunk_ids` are the chunks the question was written from, so Recall@k is meaningful.

The output `evals/gold_draft.jsonl` has `"reviewed": false` on every record. A person must check
each question against its excerpt, fix or delete it, set `"reviewed": true`, and save the result
as `evals/gold.jsonl`. run_evals.py reports how many questions were reviewed, so the README's
"human-reviewed" claim can only be as true as this step.

Mix (50): 10 lookups, 10 calculations, 10 summaries, 15 cross-company comparisons, 5 unanswerable.
Cost: ~45 short LLM calls with the default model, well under $0.05.

Run:  python -m evals.make_gold
"""

from __future__ import annotations

import argparse
import json
import random
import re
from itertools import combinations
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from docpilot.config import settings
from docpilot.llm import get_llm

DRAFT_FILE = settings.BASE_DIR / "evals" / "gold_draft.jsonl"
TICKERS = ["NVDA", "AMD", "AAPL", "MSFT", "TSLA"]
SEED = 42

MONEY = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?\s*(?:billion|million)?", re.IGNORECASE)

# Topics every 10-K's MD&A discusses, used to pair chunks for comparison questions.
COMPARE_TOPICS = [
    "research and development",
    "gross margin",
    "cash, cash equivalents",
    "income tax",
    "operating expenses",
]

# Unanswerable by construction: 10-Ks never contain this kind of information. Still reviewed.
UNANSWERABLE = [
    ("What is the favourite food of Tesla's CEO?", ["TSLA"]),
    ("What will NVIDIA's stock price be at the end of next year?", ["NVDA"]),
    ("What is the name of Apple's office cafeteria chef in Cupertino?", ["AAPL"]),
    ("How many cups of coffee do Microsoft employees drink per day?", ["MSFT"]),
    ("Which football team does AMD's CEO support?", ["AMD"]),
]


class DraftQA(BaseModel):
    """The LLM's draft. `usable=False` lets it reject excerpts that can't support a good question."""

    usable: bool = Field(description="False if the excerpt(s) cannot support a clear, factual question")
    question: str = Field(default="", description="Self-contained question naming the company and fiscal year")
    reference_answer: str = Field(
        default="", description="Concise answer using ONLY the excerpt(s), with exact figures"
    )


INSTRUCTIONS = {
    "lookup": (
        "Write ONE question asking for a single specific figure stated in the excerpt "
        "(a dollar amount, percentage or count). The answer must be that exact figure with its unit."
    ),
    "calc": (
        "Write ONE question that requires arithmetic on TWO figures stated in the excerpt "
        "(a difference, ratio or percentage change). The answer must show the formula and the result."
    ),
    "summary": (
        "Write ONE question asking what the company says about the main topic of the excerpt. "
        "The answer must summarize the excerpt's key points in 1-3 sentences."
    ),
    "compare": (
        "Write ONE question comparing the two companies on the same topic, using a figure or fact "
        "from EACH excerpt. The answer must state both companies' figures/facts and the comparison."
    ),
}


def load_chunks() -> list[dict[str, Any]]:
    with settings.CHUNKS_PATH.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def label(chunk: dict[str, Any]) -> str:
    return f"{chunk['ticker']} FY{chunk['fiscal_year']} 10-K, Item {chunk['item']}"


def draft(llm: Any, kind: str, chunks: list[dict[str, Any]]) -> DraftQA:
    excerpts = "\n\n".join(f"EXCERPT ({label(c)}):\n{c['text']}" for c in chunks)
    prompt = (
        "You are writing evaluation questions for a question-answering system over SEC 10-K filings.\n"
        f"{INSTRUCTIONS[kind]}\n"
        "Rules: the question must name the company and fiscal year, must be answerable from the "
        "excerpt(s) alone, and must not mention 'the excerpt'. Never use outside knowledge.\n\n"
        f"{excerpts}"
    )
    return llm.with_structured_output(DraftQA).invoke(prompt)


def pick(rng: random.Random, pool: list[dict[str, Any]], n: int) -> list[dict[str, Any]]:
    return rng.sample(pool, min(n, len(pool)))


def build_drafts(chunks: list[dict[str, Any]], llm: Any) -> list[dict[str, Any]]:
    rng = random.Random(SEED)
    by_ticker = {t: [c for c in chunks if c["ticker"] == t] for t in TICKERS}
    records: list[dict[str, Any]] = []

    def add(kind: str, source: list[dict[str, Any]]) -> bool:
        qa = draft(llm, kind, source)
        if not qa.usable or not qa.question:
            return False
        tickers = sorted({c["ticker"] for c in source})
        records.append({
            "id": f"q{len(records) + 1:03d}",
            "question": qa.question,
            "reference_answer": qa.reference_answer,
            "type": kind,
            "tickers": tickers,
            # Comparisons span filings with different fiscal years, so they get no year filter.
            "fiscal_year": source[0]["fiscal_year"] if len(tickers) == 1 else None,
            "gold_chunk_ids": [c["chunk_id"] for c in source],
            "source_excerpts": [c["text"][:800] for c in source],
            "reviewed": False,
        })
        return True

    # Two of each single-company type per ticker, drawn from the sections where each type lives.
    pools = {
        "lookup": lambda t: [c for c in by_ticker[t] if c["item"] == "7" and len(MONEY.findall(c["text"])) >= 1],
        "calc": lambda t: [c for c in by_ticker[t] if c["item"] == "7" and len(MONEY.findall(c["text"])) >= 2],
        "summary": lambda t: [c for c in by_ticker[t] if c["item"] == "1A" and len(c["text"]) > 500],
    }
    for kind, pool_for in pools.items():
        for ticker in TICKERS:
            made = 0
            for chunk in pick(rng, pool_for(ticker), 8):  # a few spares, in case the LLM rejects some
                if made == 2:
                    break
                made += add(kind, [chunk])

    # 15 comparisons: 3 pairs of companies per topic, each pair sharing a topic chunk in MD&A.
    pairs = list(combinations(TICKERS, 2))
    for topic in COMPARE_TOPICS:
        made = 0
        for a, b in rng.sample(pairs, len(pairs)):
            if made == 3:
                break
            pool_a = [c for c in by_ticker[a] if c["item"] == "7" and topic in c["text"].lower()]
            pool_b = [c for c in by_ticker[b] if c["item"] == "7" and topic in c["text"].lower()]
            if pool_a and pool_b:
                made += add("compare", [rng.choice(pool_a), rng.choice(pool_b)])

    for question, tickers in UNANSWERABLE:
        records.append({
            "id": f"q{len(records) + 1:03d}",
            "question": question,
            "reference_answer": "I couldn't find this in the filings.",
            "type": "unanswerable",
            "tickers": tickers,
            "fiscal_year": None,
            "gold_chunk_ids": [],
            "source_excerpts": [],
            "reviewed": False,
        })
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DRAFT_FILE)
    args = parser.parse_args()

    records = build_drafts(load_chunks(), get_llm(temperature=0.0))
    with args.output.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    counts: dict[str, int] = {}
    for r in records:
        counts[r["type"]] = counts.get(r["type"], 0) + 1
    print(f"Wrote {len(records)} DRAFT questions to {args.output}: {counts}")
    print("=" * 80)
    print("HUMAN REVIEW REQUIRED before these are used:")
    print("  1. For each record, check question + reference_answer against source_excerpts.")
    print("  2. Fix or delete bad ones. Set \"reviewed\": true on each one you have verified.")
    print("  3. Save the result as evals/gold.jsonl, then run: python -m evals.run_evals")
    print("=" * 80)


if __name__ == "__main__":
    main()
