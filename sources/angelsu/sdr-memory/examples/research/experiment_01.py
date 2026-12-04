#!/usr/bin/env python3
"""Experiment 0.1: ADEM-Lite (Hopfield retrieval) vs TF-IDF baseline.

Input:
  JSONL file with cue/target pairs (see data/README.md)
Output:
  JSON results file with retrieval metrics
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


DEFAULT_SAMPLES = Path("data/samples_test.jsonl")
DEFAULT_RESULTS = Path("results/results_01.json")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def normalize_text(s: str, max_chars: int = 1400) -> str:
    s = " ".join(s.split())
    if len(s) > max_chars:
        return s[:max_chars] + " …[TRUNCATED]"
    return s


def evaluate_rankings(rankings: list[list[int]], gt_indices: list[int]) -> dict[str, float]:
    top1 = 0
    top5 = 0
    mrr = 0.0
    for pred, gt in zip(rankings, gt_indices):
        if not pred:
            continue
        if pred[0] == gt:
            top1 += 1
        if gt in pred[:5]:
            top5 += 1
        try:
            rank = pred.index(gt) + 1
            mrr += 1.0 / rank
        except ValueError:
            pass
    n = max(1, len(gt_indices))
    return {
        "top1": top1 / n,
        "top5": top5 / n,
        "mrr": mrr / n,
    }


def hopfield_retrieve(
    q_vec: np.ndarray,
    mem_mat: np.ndarray,
    beta: float = 12.0,
) -> np.ndarray:
    # q_vec shape: [d], mem_mat shape: [N, d]
    logits = beta * (mem_mat @ q_vec)
    logits = logits - np.max(logits)
    weights = np.exp(logits)
    denom = np.sum(weights) + 1e-12
    weights = weights / denom
    z = weights @ mem_mat
    return z


def build_dataset(samples: list[dict[str, Any]], sample_size: int, seed: int) -> tuple[list[str], list[str], list[int], list[dict[str, Any]]]:
    rng = random.Random(seed)
    filtered = []
    for row in samples:
        cue = normalize_text(str(row.get("cue", "")))
        target = normalize_text(str(row.get("target", "")))
        if len(cue) < 8 or len(target) < 8:
            continue
        filtered.append(
            {
                "cue": cue,
                "target": target,
                "session_id": row.get("session_id"),
                "timestamp": row.get("timestamp"),
                "project": row.get("project"),
            }
        )
    if not filtered:
        raise RuntimeError("No valid samples to evaluate.")

    rng.shuffle(filtered)
    selected = filtered[: min(sample_size, len(filtered))]

    memory_docs: list[str] = []
    doc_to_idx: dict[str, int] = {}
    queries: list[str] = []
    gt: list[int] = []
    for s in selected:
        tgt = s["target"]
        if tgt not in doc_to_idx:
            doc_to_idx[tgt] = len(memory_docs)
            memory_docs.append(tgt)
        queries.append(s["cue"])
        gt.append(doc_to_idx[tgt])

    return memory_docs, queries, gt, selected


def rank_from_scores(scores: np.ndarray) -> list[int]:
    return np.argsort(scores)[::-1].tolist()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ADEM-Lite vs TF-IDF benchmark.")
    parser.add_argument("--samples-path", type=Path, default=DEFAULT_SAMPLES)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--latent-dim", type=int, default=128)
    parser.add_argument("--beta", type=float, default=12.0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rows = read_jsonl(args.samples_path)
    memory_docs, queries, gt, selected_rows = build_dataset(
        samples=rows,
        sample_size=args.sample_size,
        seed=args.seed,
    )

    # ---------------- Baseline TF-IDF ----------------
    tfidf = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        max_features=12000,
        ngram_range=(1, 2),
        min_df=1,
    )
    X_mem_tfidf = tfidf.fit_transform(memory_docs)
    X_query_tfidf = tfidf.transform(queries)

    t0 = time.perf_counter()
    baseline_rankings: list[list[int]] = []
    for i in range(X_query_tfidf.shape[0]):
        sim = cosine_similarity(X_query_tfidf[i], X_mem_tfidf)[0]
        baseline_rankings.append(rank_from_scores(sim))
    t1 = time.perf_counter()
    baseline_metrics = evaluate_rankings(baseline_rankings, gt)
    baseline_metrics["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / max(1, len(queries))

    # ---------------- ADEM-Lite (TF-IDF -> SVD latent -> Hopfield) ----------------
    dim = min(args.latent_dim, max(8, X_mem_tfidf.shape[0] - 1), max(8, X_mem_tfidf.shape[1] - 1))
    svd = TruncatedSVD(n_components=dim, random_state=args.seed)
    M = svd.fit_transform(X_mem_tfidf).astype(np.float32)  # [N, d]
    Q = svd.transform(X_query_tfidf).astype(np.float32)  # [Q, d]

    # Normalize for cosine-style behavior
    M = M / (np.linalg.norm(M, axis=1, keepdims=True) + 1e-12)
    Q = Q / (np.linalg.norm(Q, axis=1, keepdims=True) + 1e-12)

    t2 = time.perf_counter()
    adem_rankings: list[list[int]] = []
    for i in range(Q.shape[0]):
        z = hopfield_retrieve(Q[i], M, beta=args.beta)
        z = z / (np.linalg.norm(z) + 1e-12)
        scores = M @ z
        adem_rankings.append(rank_from_scores(scores))
    t3 = time.perf_counter()
    adem_metrics = evaluate_rankings(adem_rankings, gt)
    adem_metrics["retrieval_ms_per_query"] = ((t3 - t2) * 1000.0) / max(1, len(queries))

    signal = {
        "delta_top1_adem_vs_tfidf": adem_metrics["top1"] - baseline_metrics["top1"],
        "delta_top5_adem_vs_tfidf": adem_metrics["top5"] - baseline_metrics["top5"],
        "delta_mrr_adem_vs_tfidf": adem_metrics["mrr"] - baseline_metrics["mrr"],
    }

    out = {
        "experiment": "0.1_associative_retrieval",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "samples_path": str(args.samples_path),
            "sample_size_requested": args.sample_size,
            "sample_size_used": len(selected_rows),
            "memory_docs": len(memory_docs),
            "latent_dim": dim,
            "beta": args.beta,
            "seed": args.seed,
        },
        "metrics": {
            "baseline_tfidf": baseline_metrics,
            "adem_lite_hopfield": adem_metrics,
            "signal": signal,
        },
        "examples": [
            {
                "cue": selected_rows[i]["cue"][:240],
                "target": selected_rows[i]["target"][:240],
                "tfidf_top1_idx": baseline_rankings[i][0] if baseline_rankings[i] else None,
                "adem_top1_idx": adem_rankings[i][0] if adem_rankings[i] else None,
                "gt_idx": gt[i],
            }
            for i in range(min(5, len(selected_rows)))
        ],
    }

    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    with args.results_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
