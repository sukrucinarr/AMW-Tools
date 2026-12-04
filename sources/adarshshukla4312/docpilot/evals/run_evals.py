"""Automated Evaluation Runner for DocPilot.

Executes the benchmark matrix across Configs A–E per BUILD_SPEC.md §8.3:
- Config A: BM25 retrieval, no rerank, plain RAG
- Config B: Dense FAISS retrieval, no rerank, plain RAG
- Config C: Hybrid RRF retrieval, no rerank, plain RAG
- Config D: Hybrid RRF + Cross-Encoder rerank, plain RAG
- Config E: Hybrid RRF + Cross-Encoder rerank, LangGraph Agent

Also executes chunk size ablation (500 vs 1000 vs 1500) on Config D (retrieval-only).
Features disk-cached LLM calls, asyncio concurrency with Semaphore(8),
exponential backoff retry, and exports markdown tables, CSVs, and matplotlib charts.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from docpilot.agent.graph import DocPilotAgent
from docpilot.config import settings
from evals.metrics import (
    compute_citation_hallucination_rate,
    compute_mrr,
    compute_percentiles,
    compute_recall_at_k,
    compute_refusal_accuracy,
    judge_correctness,
    judge_faithfulness,
)
from docpilot.llm import UsageTracker
from docpilot.rag.pipeline import BaselineRAGPipeline
from docpilot.retrieval.retriever import Hit, Retriever

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("docpilot.evals.runner")

CACHE_DIR = settings.BASE_DIR / "evals" / ".cache"
RESULTS_DIR = settings.BASE_DIR / "evals" / "results"
GOLD_FILE = settings.BASE_DIR / "evals" / "gold.jsonl"


def index_fingerprint() -> str:
    """Identifies the current index build. It's part of every answer cache key, so rebuilding the
    index (new parser, new chunk size) can never silently reuse answers generated from the old one."""
    stat = settings.CHUNKS_PATH.stat()
    return f"{stat.st_size}-{int(stat.st_mtime)}"


def search_for_question(
    retriever: Retriever,
    question: str,
    tickers: list[str],
    fiscal_year: int | None,
    mode: str,
    rerank: bool,
    k: int,
) -> list[Hit]:
    """Retrieves evidence for every company the question is about.

    A comparison ("NVIDIA vs AMD") filtered to only the first ticker can never be answered, so we
    search each ticker separately and interleave the results round-robin up to k, giving every
    company a fair share of the context window.
    """
    if not tickers:
        return retriever.search(
            query=question, k=k, mode=mode, rerank=rerank, ticker=None, fiscal_year=fiscal_year
        )
    per_ticker = [
        retriever.search(query=question, k=k, mode=mode, rerank=rerank, ticker=t, fiscal_year=fiscal_year)
        for t in tickers
    ]
    merged: list[Hit] = []
    seen: set[str] = set()
    for rank in range(k):
        for hits in per_ticker:
            if rank < len(hits) and hits[rank].chunk.chunk_id not in seen:
                seen.add(hits[rank].chunk.chunk_id)
                merged.append(hits[rank])
    return merged[:k]


class DiskCache:
    """Persists LLM inputs/outputs on disk using MD5 prompt hashing."""

    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _hash_key(self, key_str: str) -> str:
        return hashlib.md5(key_str.encode("utf-8")).hexdigest()

    def get(self, key_str: str) -> dict[str, Any] | None:
        path = self.cache_dir / f"{self._hash_key(key_str)}.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    def set(self, key_str: str, value: dict[str, Any]) -> None:
        path = self.cache_dir / f"{self._hash_key(key_str)}.json"
        try:
            path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to write cache entry: %s", exc)


def load_gold_questions(path: Path = GOLD_FILE) -> list[dict[str, Any]]:
    """Loads validated gold benchmark records from jsonl."""
    if not path.is_file():
        raise FileNotFoundError(
            f"Gold benchmark set not found at {path}. Review and copy gold_draft.jsonl to gold.jsonl first!"
        )
    records = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


async def evaluate_single_question(
    q_record: dict[str, Any],
    config_name: str,
    retriever: Retriever,
    rag_pipeline: BaselineRAGPipeline | None,
    agent: DocPilotAgent | None,
    cache: DiskCache,
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    """Evaluates one benchmark question under a given system configuration."""
    qid = q_record["id"]
    question = q_record["question"]
    ref_answer = q_record.get("reference_answer", "")
    gold_chunks = q_record.get("gold_chunk_ids", [])
    q_type = q_record.get("type", "lookup")
    tickers: list[str] = q_record.get("tickers") or []
    fiscal_year = q_record.get("fiscal_year")
    fingerprint = index_fingerprint()

    async with sem:
        t_start = time.perf_counter()

        # Step 1: Retrieval stage according to config
        mode, rerank = {"A": ("bm25", False), "B": ("dense", False), "C": ("hybrid", False)}.get(
            config_name, ("hybrid", True)
        )
        retrieved_hits: list[Hit] = await asyncio.to_thread(
            search_for_question,
            retriever,
            question,
            tickers,
            fiscal_year,
            mode,
            rerank,
            settings.TOP_K_FINAL,
        )

        retrieved_chunk_ids = [h.chunk.chunk_id for h in retrieved_hits]

        # Calculate retrieval metrics
        recall5 = compute_recall_at_k(retrieved_chunk_ids, gold_chunks, k=5)
        mrr = compute_mrr(retrieved_chunk_ids, gold_chunks)

        # Step 2: Generation stage
        answer_text = ""
        citations: list[Any] = []
        cost_usd = 0.0

        if config_name in ("A", "B", "C", "D"):
            # Execute plain RAG pipeline with pre-retrieved hits for this specific configuration
            cache_key = f"{config_name}:{fingerprint}:{question}"
            cached = cache.get(cache_key)
            if cached:
                answer_text = cached.get("answer", "")
                citations = cached.get("citations", [])
                cost_usd = cached.get("cost_usd", 0.0)
            else:
                assert rag_pipeline is not None
                rag_resp = await asyncio.to_thread(
                    rag_pipeline.run,
                    query=question,
                    k=5,
                    fiscal_year=fiscal_year,
                    hits=retrieved_hits,
                )
                answer_text = rag_resp.answer
                citations = [c.__dict__ if hasattr(c, "__dict__") else c for c in rag_resp.citations]
                cost_usd = rag_resp.usage.get("cost_usd", 0.0)
                cache.set(cache_key, {"answer": answer_text, "citations": citations, "cost_usd": cost_usd})

        elif config_name == "E":
            # Execute LangGraph agent
            cache_key = f"agent:{fingerprint}:{question}"
            cached = cache.get(cache_key)
            if cached:
                answer_text = cached.get("answer", "")
                citations = cached.get("citations", [])
                cost_usd = cached.get("cost_usd", 0.0)
            else:
                assert agent is not None
                agent_res = await asyncio.to_thread(agent.run, question=question)
                answer_text = agent_res.get("answer", "")
                citations = agent_res.get("citations", [])
                cost_usd = agent_res.get("usage", {}).get("cost_usd", 0.0)
                agent_hits = agent_res.get("hits", [])
                if agent_hits:
                    retrieved_hits = agent_hits
                    retrieved_chunk_ids = [
                        getattr(h.chunk, "chunk_id", None) or getattr(h, "chunk_id", "")
                        for h in agent_hits
                    ]
                    recall5 = compute_recall_at_k(retrieved_chunk_ids, gold_chunks, k=5)
                    mrr = compute_mrr(retrieved_chunk_ids, gold_chunks)
                cache.set(cache_key, {"answer": answer_text, "citations": citations, "cost_usd": cost_usd})

        latency_ms = (time.perf_counter() - t_start) * 1000.0

        # Step 3: Judge answer correctness and faithfulness
        is_unanswerable = q_type == "unanswerable"
        refusal_acc = compute_refusal_accuracy(answer_text, citations) if is_unanswerable else 0.0

        cited_ids = [c.get("chunk_id", "") if isinstance(c, dict) else c.chunk_id for c in citations]
        halluc_rate = compute_citation_hallucination_rate(cited_ids, retrieved_chunk_ids)

        # None (not 0.0) when a judge call fails: a failed measurement is missing data, not a wrong
        # answer. pandas' mean() skips None/NaN, and the summary reports how many were missing.
        correctness: float | None = 0.0
        faithfulness: float | None = 0.0

        if is_unanswerable:
            correctness = refusal_acc
            faithfulness = 1.0 if refusal_acc > 0.0 else 0.0
        else:
            # LLM Judge Correctness (with disk caching)
            c_cache_key = f"judge_c:{question}:{ref_answer}:{answer_text}"
            cached_c = cache.get(c_cache_key)
            if cached_c is not None:
                correctness = cached_c.get("correctness", 0.0)
            else:
                try:
                    c_judge = await judge_correctness(
                        question=question,
                        reference_answer=ref_answer,
                        candidate_answer=answer_text,
                        model=settings.JUDGE_MODEL,
                    )
                    correctness = 1.0 if c_judge.is_correct else 0.0
                    cache.set(c_cache_key, {"correctness": correctness, "reason": c_judge.reason})
                except Exception as exc:
                    logger.warning("Correctness judge call failed for %s/%s: %s", config_name, qid, exc)
                    correctness = None

            # LLM Judge Faithfulness (with disk caching)
            context_texts = [h.chunk.text for h in retrieved_hits]
            f_cache_key = f"judge_f:{hashlib.md5(''.join(context_texts).encode('utf-8')).hexdigest()}:{answer_text}"
            cached_f = cache.get(f_cache_key)
            if cached_f is not None:
                faithfulness = cached_f.get("faithfulness", 0.0)
            else:
                try:
                    f_judge = await judge_faithfulness(
                        context_chunks=context_texts,
                        candidate_answer=answer_text,
                        model=settings.JUDGE_MODEL,
                    )
                    faithfulness = 1.0 if f_judge.is_faithful else 0.0
                    cache.set(f_cache_key, {"faithfulness": faithfulness, "reason": f_judge.reason})
                except Exception as exc:
                    logger.warning("Faithfulness judge call failed for %s/%s: %s", config_name, qid, exc)
                    faithfulness = None

        return {
            "id": qid,
            "config": config_name,
            "type": q_type,
            "question": question,
            "answer": answer_text,
            "recall5": recall5,
            "mrr": mrr,
            "correctness": correctness,
            "faithfulness": faithfulness,
            "refusal_accuracy": refusal_acc,
            "citation_hallucination_rate": halluc_rate,
            "latency_ms": latency_ms,
            "cost_usd": cost_usd,
        }


def plot_evaluation_charts(summary_df: pd.DataFrame, output_dir: Path) -> None:
    """Generates quality vs latency and quality vs cost scatter charts."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Quality vs Latency
    plt.figure(figsize=(8, 5))
    for _, row in summary_df.iterrows():
        plt.scatter(row["latency_p50_ms"], row["correctness_mean"], s=120, label=f"Config {row['config']}")
        plt.annotate(
            f"Config {row['config']}",
            (row["latency_p50_ms"], row["correctness_mean"]),
            textcoords="offset points",
            xytext=(5, 5),
            ha="left",
            fontsize=9,
        )
    plt.title("DocPilot Quality (Correctness) vs Median Latency (p50 ms)")
    plt.xlabel("Latency p50 (ms)")
    plt.ylabel("Mean Answer Correctness")
    plt.grid(True, linestyle="--", alpha=0.6)
    plt.tight_layout()
    plt.savefig(output_dir / "quality_vs_latency.png", dpi=300)
    plt.close()

    # 2. Quality vs Cost
    plt.figure(figsize=(8, 5))
    for _, row in summary_df.iterrows():
        plt.scatter(row["cost_mean_usd"], row["correctness_mean"], s=120, label=f"Config {row['config']}")
        plt.annotate(
            f"Config {row['config']}",
            (row["cost_mean_usd"], row["correctness_mean"]),
            textcoords="offset points",
            xytext=(5, 5),
            ha="left",
            fontsize=9,
        )
    plt.title("DocPilot Quality (Correctness) vs Mean Query Cost ($ USD)")
    plt.xlabel("Mean Cost ($ USD)")
    plt.ylabel("Mean Answer Correctness")
    plt.grid(True, linestyle="--", alpha=0.6)
    plt.tight_layout()
    plt.savefig(output_dir / "quality_vs_cost.png", dpi=300)
    plt.close()


async def run_matrix(gold_path: Path, output_dir: Path = RESULTS_DIR) -> None:
    """Executes the full evaluation matrix across Configs A–E."""
    logger.info("Starting DocPilot Benchmark Evaluation matrix...")
    questions = load_gold_questions(gold_path)
    logger.info("Loaded %d gold questions from %s", len(questions), gold_path)

    retriever = Retriever(auto_load=True)
    rag_pipeline = BaselineRAGPipeline(retriever=retriever)
    agent = DocPilotAgent(retriever=retriever)

    cache = DiskCache()
    sem = asyncio.Semaphore(8)

    configs = ["A", "B", "C", "D", "E"]
    all_results: list[dict[str, Any]] = []

    for cfg in configs:
        logger.info("Running evaluation for Config %s...", cfg)
        tasks = [
            evaluate_single_question(q, cfg, retriever, rag_pipeline, agent, cache, sem)
            for q in questions
        ]
        results = await asyncio.gather(*tasks)
        all_results.extend(results)

    # Save per-question detailed log
    output_dir.mkdir(parents=True, exist_ok=True)
    per_question_file = output_dir / "per_question.jsonl"
    with per_question_file.open("w", encoding="utf-8") as f:
        for r in all_results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Aggregate summaries by config
    df = pd.DataFrame(all_results)
    summary_rows = []
    for cfg in configs:
        sub = df[df["config"] == cfg]
        ans_sub = sub[sub["type"] != "unanswerable"]
        unans_sub = sub[sub["type"] == "unanswerable"]

        latencies = compute_percentiles(sub["latency_ms"].tolist())

        summary_rows.append({
            "config": cfg,
            "recall5": round(float(ans_sub["recall5"].mean()), 4),
            "mrr": round(float(ans_sub["mrr"].mean()), 4),
            "correctness_mean": round(float(sub["correctness"].astype(float).mean()), 4),
            "faithfulness_mean": round(float(sub["faithfulness"].astype(float).mean()), 4),
            # Answerable questions the system refused: the cost of being cautious.
            "false_refusal_rate": round(
                float(ans_sub["answer"].str.contains("I couldn't find this in the filings", regex=False).mean()), 4
            ),
            "judge_failures": int(sub["correctness"].isna().sum() + sub["faithfulness"].isna().sum()),
            "refusal_accuracy": round(float(unans_sub["refusal_accuracy"].mean()), 4) if len(unans_sub) else 1.0,
            "hallucination_rate": round(float(sub["citation_hallucination_rate"].mean()), 4),
            "latency_p50_ms": round(latencies["p50"], 1),
            "latency_p95_ms": round(latencies["p95"], 1),
            "cost_mean_usd": round(float(sub["cost_usd"].mean()), 6),
            "cost_total_usd": round(float(sub["cost_usd"].sum()), 4),
        })

    summary_df = pd.DataFrame(summary_rows)
    csv_path = output_dir / "results.csv"
    summary_df.to_csv(csv_path, index=False)

    md_table = summary_df.to_markdown(index=False)
    # The "human-reviewed" claim is derived from the data, never hard-coded: a question counts only
    # once a person has set "reviewed": true on it after checking it against the filing.
    n_reviewed = sum(1 for q in questions if q.get("reviewed") is True)
    type_counts = pd.Series([q.get("type", "?") for q in questions]).value_counts().to_dict()
    results_md = f"""# DocPilot Evaluation Benchmark Results

Evaluated over {len(questions)} SEC 10-K questions, {n_reviewed} of them human-reviewed against the filings.
Question types: {", ".join(f"{n} {t}" for t, n in type_counts.items())}.

{md_table}

*Latency percentiles calculated via linear interpolation (pandas default).*
"""
    (output_dir / "results.md").write_text(results_md, encoding="utf-8")
    plot_evaluation_charts(summary_df, output_dir)

    print("\n" + "=" * 80)
    print(" BENCHMARK EVALUATIONS COMPLETED ")
    print("=" * 80)
    print(md_table)
    print(f"\nArtifacts saved to {output_dir}:")
    print(" - results.md")
    print(" - results.csv")
    print(" - per_question.jsonl")
    print(" - quality_vs_latency.png")
    print(" - quality_vs_cost.png")
    print("=" * 80 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DocPilot benchmark evaluation suite.")
    parser.add_argument("--gold", type=Path, default=GOLD_FILE, help="Path to gold.jsonl")
    parser.add_argument("--output", type=Path, default=RESULTS_DIR, help="Output directory")
    args = parser.parse_args()
    asyncio.run(run_matrix(args.gold, args.output))


if __name__ == "__main__":
    main()
