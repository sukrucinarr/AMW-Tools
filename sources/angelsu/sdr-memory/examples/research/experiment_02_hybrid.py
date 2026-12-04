#!/usr/bin/env python3
"""Round 4 improved benchmark: Hybrid lexical+semantic retrieval.

Methods compared:
  - TF-IDF baseline
  - Semantic cosine (MiniLM embeddings)
  - Hybrid weighted fusion alpha*TFIDF + (1-alpha)*Semantic

Alpha is tuned on validation split (maximize MRR), then evaluated on test split.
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


DEFAULT_TRAIN = Path("data/samples_train.jsonl")
DEFAULT_VAL = Path("data/samples_val.jsonl")
DEFAULT_TEST = Path("data/samples_test.jsonl")
DEFAULT_RESULTS = Path("results/results_02_hybrid.json")
ROUND3_RESULTS = Path("results/results_01.json")
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def clean_text(s: str, max_chars: int = 1200) -> str:
    s = " ".join(str(s).split())
    return s[:max_chars] if len(s) > max_chars else s


def to_pairs(rows: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    cues: list[str] = []
    targets: list[str] = []
    for r in rows:
        cue = clean_text(r.get("cue", ""))
        tgt = clean_text(r.get("target", ""))
        if len(cue) >= 8 and len(tgt) >= 8:
            cues.append(cue)
            targets.append(tgt)
    return cues, targets


def build_eval(cues: list[str], targets: list[str]) -> tuple[list[str], list[str], list[int]]:
    memory_docs: list[str] = []
    idx_map: dict[str, int] = {}
    gt: list[int] = []
    for t in targets:
        if t not in idx_map:
            idx_map[t] = len(memory_docs)
            memory_docs.append(t)
        gt.append(idx_map[t])
    return cues, memory_docs, gt


def metrics_from_rankings(rankings: list[list[int]], gt: list[int]) -> dict[str, float]:
    top1 = 0
    top5 = 0
    mrr = 0.0
    for pred, g in zip(rankings, gt):
        if pred and pred[0] == g:
            top1 += 1
        if g in pred[:5]:
            top5 += 1
        try:
            mrr += 1.0 / (pred.index(g) + 1)
        except ValueError:
            pass
    n = max(1, len(gt))
    return {"top1": top1 / n, "top5": top5 / n, "mrr": mrr / n}


def rankings_from_scores(scores: np.ndarray) -> list[list[int]]:
    return np.argsort(scores, axis=1)[:, ::-1].tolist()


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
    model.eval()
    outputs: list[np.ndarray] = []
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
            outputs.append(emb.cpu().numpy().astype(np.float32))
    return np.vstack(outputs)


def evaluate_split(
    queries: list[str],
    memory_docs: list[str],
    gt: list[int],
    vectorizer: TfidfVectorizer,
    tokenizer: AutoTokenizer,
    model: AutoModel,
    device: torch.device,
    batch_size: int,
    max_len: int,
) -> dict[str, Any]:
    # TF-IDF
    m_tfidf = vectorizer.transform(memory_docs)
    q_tfidf = vectorizer.transform(queries)
    t0 = time.perf_counter()
    scores_tfidf = cosine_similarity(q_tfidf, m_tfidf)
    r_tfidf = rankings_from_scores(scores_tfidf)
    t1 = time.perf_counter()
    m_tfidf_metrics = metrics_from_rankings(r_tfidf, gt)
    m_tfidf_metrics["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / max(1, len(queries))

    # Semantic
    q_sem = embed_texts(queries, tokenizer, model, device, batch_size, max_len)
    m_sem = embed_texts(memory_docs, tokenizer, model, device, batch_size, max_len)
    t2 = time.perf_counter()
    scores_sem = q_sem @ m_sem.T
    r_sem = rankings_from_scores(scores_sem)
    t3 = time.perf_counter()
    m_sem_metrics = metrics_from_rankings(r_sem, gt)
    m_sem_metrics["retrieval_ms_per_query"] = ((t3 - t2) * 1000.0) / max(1, len(queries))

    return {
        "scores_tfidf": scores_tfidf,
        "scores_sem": scores_sem,
        "metrics_tfidf": m_tfidf_metrics,
        "metrics_sem": m_sem_metrics,
    }


def tune_alpha(scores_tfidf: np.ndarray, scores_sem: np.ndarray, gt: list[int]) -> tuple[float, dict[str, float]]:
    best_alpha = 1.0
    best_metrics = {"top1": 0.0, "top5": 0.0, "mrr": -1.0}
    for alpha in np.linspace(0.0, 1.0, 21):
        scores = alpha * scores_tfidf + (1.0 - alpha) * scores_sem
        rankings = rankings_from_scores(scores)
        m = metrics_from_rankings(rankings, gt)
        if m["mrr"] > best_metrics["mrr"]:
            best_alpha = float(alpha)
            best_metrics = m
    return best_alpha, best_metrics


def safe_load_round3(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Round 4 hybrid retrieval benchmark.")
    parser.add_argument("--train-path", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--val-path", type=Path, default=DEFAULT_VAL)
    parser.add_argument("--test-path", type=Path, default=DEFAULT_TEST)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--round3-results", type=Path, default=ROUND3_RESULTS)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--max-len", type=int, default=160)
    parser.add_argument("--max-features", type=int, default=12000)
    args = parser.parse_args()

    train_rows = read_jsonl(args.train_path)
    val_rows = read_jsonl(args.val_path)
    test_rows = read_jsonl(args.test_path)

    train_cues, train_targets = to_pairs(train_rows)
    val_cues, val_targets = to_pairs(val_rows)
    test_cues, test_targets = to_pairs(test_rows)
    v_queries, v_memory, v_gt = build_eval(val_cues, val_targets)
    t_queries, t_memory, t_gt = build_eval(test_cues, test_targets)

    vectorizer = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        max_features=args.max_features,
        ngram_range=(1, 2),
        min_df=1,
        sublinear_tf=True,
    )
    vectorizer.fit(train_cues + train_targets)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModel.from_pretrained(MODEL_NAME).to(device)

    val_eval = evaluate_split(
        queries=v_queries,
        memory_docs=v_memory,
        gt=v_gt,
        vectorizer=vectorizer,
        tokenizer=tokenizer,
        model=model,
        device=device,
        batch_size=args.batch_size,
        max_len=args.max_len,
    )
    best_alpha, best_val_hybrid = tune_alpha(val_eval["scores_tfidf"], val_eval["scores_sem"], v_gt)

    test_eval = evaluate_split(
        queries=t_queries,
        memory_docs=t_memory,
        gt=t_gt,
        vectorizer=vectorizer,
        tokenizer=tokenizer,
        model=model,
        device=device,
        batch_size=args.batch_size,
        max_len=args.max_len,
    )

    t0 = time.perf_counter()
    hybrid_scores = best_alpha * test_eval["scores_tfidf"] + (1.0 - best_alpha) * test_eval["scores_sem"]
    hybrid_rankings = rankings_from_scores(hybrid_scores)
    t1 = time.perf_counter()
    hybrid_metrics = metrics_from_rankings(hybrid_rankings, t_gt)
    hybrid_metrics["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / max(1, len(t_queries))

    round3 = safe_load_round3(args.round3_results)
    round3_baseline = None
    if round3 is not None:
        round3_baseline = round3.get("metrics", {}).get("baseline_tfidf")

    out = {
        "experiment": "0.2_hybrid_retrieval",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "model_name": MODEL_NAME,
            "train_pairs": len(train_cues),
            "val_pairs": len(v_queries),
            "test_pairs": len(t_queries),
            "val_memory_docs": len(v_memory),
            "test_memory_docs": len(t_memory),
            "max_features": args.max_features,
            "best_alpha_from_val": best_alpha,
            "device": str(device),
            "batch_size": args.batch_size,
            "max_len": args.max_len,
        },
        "metrics": {
            "val": {
                "tfidf": val_eval["metrics_tfidf"],
                "semantic": val_eval["metrics_sem"],
                "hybrid_best_alpha": best_val_hybrid,
            },
            "test": {
                "tfidf": test_eval["metrics_tfidf"],
                "semantic": test_eval["metrics_sem"],
                "hybrid": hybrid_metrics,
                "delta_hybrid_vs_tfidf": {
                    "top1": hybrid_metrics["top1"] - test_eval["metrics_tfidf"]["top1"],
                    "top5": hybrid_metrics["top5"] - test_eval["metrics_tfidf"]["top5"],
                    "mrr": hybrid_metrics["mrr"] - test_eval["metrics_tfidf"]["mrr"],
                },
            },
        },
        "round3_reference": round3_baseline,
    }

    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    with args.results_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
