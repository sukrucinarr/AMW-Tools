#!/usr/bin/env python3
"""Round 4 pivot: semantic encoder + Hopfield retrieval vs TF-IDF.

Uses HuggingFace transformers directly (no sentence_transformers dependency).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from transformers import AutoModel, AutoTokenizer


DEFAULT_SAMPLES = Path("data/samples_test.jsonl")
DEFAULT_RESULTS = Path("results/results_02_semantic.json")
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def clean_text(x: str, max_chars: int = 1400) -> str:
    x = " ".join(str(x).split())
    if len(x) > max_chars:
        x = x[:max_chars] + " …[TRUNCATED]"
    return x


def rank_metrics(rankings: list[list[int]], gt: list[int]) -> dict[str, float]:
    top1 = 0
    top5 = 0
    mrr = 0.0
    for pred, target in zip(rankings, gt):
        if pred and pred[0] == target:
            top1 += 1
        if target in pred[:5]:
            top5 += 1
        try:
            mrr += 1.0 / (pred.index(target) + 1)
        except ValueError:
            pass
    n = max(1, len(gt))
    return {"top1": top1 / n, "top5": top5 / n, "mrr": mrr / n}


def mean_pool(last_hidden_state: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
    mask = attention_mask.unsqueeze(-1).expand(last_hidden_state.size()).float()
    num = torch.sum(last_hidden_state * mask, dim=1)
    den = torch.clamp(mask.sum(dim=1), min=1e-9)
    return num / den


def embed_texts(
    texts: list[str],
    tokenizer: AutoTokenizer,
    model: AutoModel,
    device: torch.device,
    batch_size: int,
    max_len: int,
) -> np.ndarray:
    out: list[np.ndarray] = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            toks = tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=max_len,
                return_tensors="pt",
            )
            toks = {k: v.to(device) for k, v in toks.items()}
            hidden = model(**toks).last_hidden_state
            emb = mean_pool(hidden, toks["attention_mask"])
            emb = F.normalize(emb, p=2, dim=1)
            out.append(emb.cpu().numpy().astype(np.float32))
    return np.vstack(out) if out else np.zeros((0, model.config.hidden_size), dtype=np.float32)


def build_eval(rows: list[dict[str, Any]], sample_size: int) -> tuple[list[str], list[str], list[int]]:
    valid = []
    for r in rows:
        cue = clean_text(r.get("cue", ""))
        tgt = clean_text(r.get("target", ""))
        if len(cue) < 8 or len(tgt) < 8:
            continue
        valid.append((cue, tgt))
    if sample_size > 0:
        valid = valid[: min(sample_size, len(valid))]

    memory_docs: list[str] = []
    idx_map: dict[str, int] = {}
    queries: list[str] = []
    gt: list[int] = []
    for cue, tgt in valid:
        if tgt not in idx_map:
            idx_map[tgt] = len(memory_docs)
            memory_docs.append(tgt)
        queries.append(cue)
        gt.append(idx_map[tgt])
    return queries, memory_docs, gt


def main() -> None:
    parser = argparse.ArgumentParser(description="Semantic Hopfield experiment.")
    parser.add_argument("--samples-path", type=Path, default=DEFAULT_SAMPLES)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--sample-size", type=int, default=100)
    parser.add_argument("--beta", type=float, default=14.0)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--max-len", type=int, default=160)
    args = parser.parse_args()

    rows = read_jsonl(args.samples_path)
    queries, memory_docs, gt = build_eval(rows, sample_size=args.sample_size)
    if not queries or not memory_docs:
        raise RuntimeError("No valid data to evaluate.")

    # Baseline TF-IDF
    vec = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        max_features=12000,
        ngram_range=(1, 2),
        min_df=1,
    )
    m_tfidf = vec.fit_transform(memory_docs)
    q_tfidf = vec.transform(queries)
    t0 = time.perf_counter()
    sim = cosine_similarity(q_tfidf, m_tfidf)
    tfidf_rankings = np.argsort(sim, axis=1)[:, ::-1].tolist()
    t1 = time.perf_counter()
    tfidf_metrics = rank_metrics(tfidf_rankings, gt)
    tfidf_metrics["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / len(queries)

    # Semantic + Hopfield
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModel.from_pretrained(MODEL_NAME).to(device)
    q_emb = embed_texts(queries, tokenizer, model, device, args.batch_size, args.max_len)
    m_emb = embed_texts(memory_docs, tokenizer, model, device, args.batch_size, args.max_len)

    q_t = torch.from_numpy(q_emb).to(device)
    m_t = torch.from_numpy(m_emb).to(device)
    t2 = time.perf_counter()
    sim2 = args.beta * (q_t @ m_t.T)
    w = F.softmax(sim2, dim=1)
    z = F.normalize(w @ m_t, dim=1)
    scores = z @ m_t.T
    sem_rankings = torch.argsort(scores, dim=1, descending=True).cpu().numpy().tolist()
    t3 = time.perf_counter()
    sem_metrics = rank_metrics(sem_rankings, gt)
    sem_metrics["retrieval_ms_per_query"] = ((t3 - t2) * 1000.0) / len(queries)

    out = {
        "experiment": "0.2_semantic_hopfield",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "model_name": MODEL_NAME,
            "samples_path": str(args.samples_path),
            "sample_size": len(queries),
            "memory_docs": len(memory_docs),
            "beta": args.beta,
            "batch_size": args.batch_size,
            "max_len": args.max_len,
            "device": str(device),
        },
        "metrics": {
            "baseline_tfidf": tfidf_metrics,
            "semantic_hopfield": sem_metrics,
            "signal": {
                "delta_top1_semantic_vs_tfidf": sem_metrics["top1"] - tfidf_metrics["top1"],
                "delta_top5_semantic_vs_tfidf": sem_metrics["top5"] - tfidf_metrics["top5"],
                "delta_mrr_semantic_vs_tfidf": sem_metrics["mrr"] - tfidf_metrics["mrr"],
            },
        },
    }

    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    with args.results_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
