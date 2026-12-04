#!/usr/bin/env python3
"""Round 4: ADEM-Contrastive (dual MLP + InfoNCE) vs TF-IDF baseline."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from torch.utils.data import DataLoader, TensorDataset


DEFAULT_TRAIN = Path("data/samples_train.jsonl")
DEFAULT_VAL = Path("data/samples_val.jsonl")
DEFAULT_TEST = Path("data/samples_test.jsonl")
DEFAULT_RESULTS = Path("results/results_02.json")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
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
        if len(cue) < 8 or len(tgt) < 8:
            continue
        cues.append(cue)
        targets.append(tgt)
    return cues, targets


def rank_metrics(rankings: list[list[int]], gt: list[int]) -> dict[str, float]:
    top1 = 0
    top5 = 0
    mrr = 0.0
    for pred, target in zip(rankings, gt):
        if not pred:
            continue
        if pred[0] == target:
            top1 += 1
        if target in pred[:5]:
            top5 += 1
        try:
            mrr += 1.0 / (pred.index(target) + 1)
        except ValueError:
            pass
    n = max(1, len(gt))
    return {"top1": top1 / n, "top5": top5 / n, "mrr": mrr / n}


def rankings_from_scores(scores: np.ndarray) -> list[list[int]]:
    return [np.argsort(row)[::-1].tolist() for row in scores]


@dataclass
class EvalSet:
    queries: list[str]
    memory_docs: list[str]
    gt_indices: list[int]


def build_eval_set(test_cues: list[str], test_targets: list[str]) -> EvalSet:
    memory_docs: list[str] = []
    idx_map: dict[str, int] = {}
    gt: list[int] = []
    for t in test_targets:
        if t not in idx_map:
            idx_map[t] = len(memory_docs)
            memory_docs.append(t)
        gt.append(idx_map[t])
    return EvalSet(queries=test_cues, memory_docs=memory_docs, gt_indices=gt)


class DualEncoder(nn.Module):
    def __init__(self, in_dim: int, hidden_dim: int = 512, emb_dim: int = 256, dropout: float = 0.1) -> None:
        super().__init__()
        self.q_net = nn.Sequential(
            nn.Linear(in_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, emb_dim),
        )
        self.k_net = nn.Sequential(
            nn.Linear(in_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, emb_dim),
        )

    def encode_q(self, x: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.q_net(x), dim=-1)

    def encode_k(self, x: torch.Tensor) -> torch.Tensor:
        return F.normalize(self.k_net(x), dim=-1)


def train_adem_c(
    model: DualEncoder,
    xq_train: np.ndarray,
    xk_train: np.ndarray,
    xq_val: np.ndarray,
    xk_val: np.ndarray,
    device: torch.device,
    batch_size: int,
    epochs: int,
    lr: float,
    temperature: float,
) -> dict[str, Any]:
    model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    train_ds = TensorDataset(torch.from_numpy(xq_train), torch.from_numpy(xk_train))
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True, drop_last=True)

    history: list[dict[str, float]] = []
    t0 = time.perf_counter()
    for epoch in range(1, epochs + 1):
        model.train()
        losses: list[float] = []
        for q_batch, k_batch in train_loader:
            q_batch = q_batch.to(device)
            k_batch = k_batch.to(device)
            qz = model.encode_q(q_batch)
            kz = model.encode_k(k_batch)
            logits = (qz @ kz.T) / temperature
            labels = torch.arange(logits.size(0), device=device)
            loss_qk = F.cross_entropy(logits, labels)
            loss_kq = F.cross_entropy(logits.T, labels)
            loss = 0.5 * (loss_qk + loss_kq)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            losses.append(float(loss.detach().cpu()))

        model.eval()
        with torch.no_grad():
            qv = torch.from_numpy(xq_val).to(device)
            kv = torch.from_numpy(xk_val).to(device)
            qvz = model.encode_q(qv)
            kvz = model.encode_k(kv)
            v_logits = (qvz @ kvz.T) / temperature
            v_labels = torch.arange(v_logits.size(0), device=device)
            v_loss = 0.5 * (
                F.cross_entropy(v_logits, v_labels) + F.cross_entropy(v_logits.T, v_labels)
            )
            v_top1 = float((v_logits.argmax(dim=1) == v_labels).float().mean().item())

        history.append(
            {
                "epoch": epoch,
                "train_loss": float(np.mean(losses)) if losses else 0.0,
                "val_loss": float(v_loss.detach().cpu().item()),
                "val_top1_inbatch": v_top1,
            }
        )

    t1 = time.perf_counter()
    return {"history": history, "train_seconds": t1 - t0}


def evaluate_baseline_tfidf(vectorizer: TfidfVectorizer, eval_set: EvalSet) -> dict[str, float]:
    m = vectorizer.transform(eval_set.memory_docs)
    q = vectorizer.transform(eval_set.queries)
    t0 = time.perf_counter()
    scores = cosine_similarity(q, m)
    rankings = rankings_from_scores(scores)
    t1 = time.perf_counter()
    out = rank_metrics(rankings, eval_set.gt_indices)
    out["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / max(1, len(eval_set.queries))
    return out


def evaluate_adem_c(
    model: DualEncoder,
    vectorizer: TfidfVectorizer,
    eval_set: EvalSet,
    device: torch.device,
    beta: float,
) -> dict[str, float]:
    model.eval()
    q_np = vectorizer.transform(eval_set.queries).astype(np.float32).toarray()
    m_np = vectorizer.transform(eval_set.memory_docs).astype(np.float32).toarray()
    with torch.no_grad():
        q = torch.from_numpy(q_np).to(device)
        m = torch.from_numpy(m_np).to(device)
        qz = model.encode_q(q)
        mz = model.encode_k(m)

        t0 = time.perf_counter()
        # Hopfield-style sharpening
        sim = beta * (qz @ mz.T)
        w = F.softmax(sim, dim=1)
        z = w @ mz
        z = F.normalize(z, dim=-1)
        scores = z @ mz.T
        rankings = torch.argsort(scores, dim=1, descending=True).cpu().numpy().tolist()
        t1 = time.perf_counter()

    out = rank_metrics(rankings, eval_set.gt_indices)
    out["retrieval_ms_per_query"] = ((t1 - t0) * 1000.0) / max(1, len(eval_set.queries))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ADEM-Contrastive benchmark.")
    parser.add_argument("--train-path", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--val-path", type=Path, default=DEFAULT_VAL)
    parser.add_argument("--test-path", type=Path, default=DEFAULT_TEST)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--max-features", type=int, default=6000)
    parser.add_argument("--hidden-dim", type=int, default=512)
    parser.add_argument("--emb-dim", type=int, default=256)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--temperature", type=float, default=0.07)
    parser.add_argument("--beta", type=float, default=18.0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    train_rows = read_jsonl(args.train_path)
    val_rows = read_jsonl(args.val_path)
    test_rows = read_jsonl(args.test_path)
    train_cues, train_targets = to_pairs(train_rows)
    val_cues, val_targets = to_pairs(val_rows)
    test_cues, test_targets = to_pairs(test_rows)

    vectorizer = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        max_features=args.max_features,
        ngram_range=(1, 2),
        min_df=2,
        max_df=0.98,
        sublinear_tf=True,
    )
    vectorizer.fit(train_cues + train_targets)

    xq_train = vectorizer.transform(train_cues).astype(np.float32).toarray()
    xk_train = vectorizer.transform(train_targets).astype(np.float32).toarray()
    xq_val = vectorizer.transform(val_cues).astype(np.float32).toarray()
    xk_val = vectorizer.transform(val_targets).astype(np.float32).toarray()

    in_dim = xq_train.shape[1]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = DualEncoder(
        in_dim=in_dim,
        hidden_dim=args.hidden_dim,
        emb_dim=args.emb_dim,
    )

    train_info = train_adem_c(
        model=model,
        xq_train=xq_train,
        xk_train=xk_train,
        xq_val=xq_val,
        xk_val=xk_val,
        device=device,
        batch_size=args.batch_size,
        epochs=args.epochs,
        lr=args.lr,
        temperature=args.temperature,
    )

    eval_set = build_eval_set(test_cues=test_cues, test_targets=test_targets)
    tfidf_metrics = evaluate_baseline_tfidf(vectorizer=vectorizer, eval_set=eval_set)
    adem_metrics = evaluate_adem_c(
        model=model,
        vectorizer=vectorizer,
        eval_set=eval_set,
        device=device,
        beta=args.beta,
    )

    signal = {
        "delta_top1_adem_vs_tfidf": adem_metrics["top1"] - tfidf_metrics["top1"],
        "delta_top5_adem_vs_tfidf": adem_metrics["top5"] - tfidf_metrics["top5"],
        "delta_mrr_adem_vs_tfidf": adem_metrics["mrr"] - tfidf_metrics["mrr"],
    }

    out = {
        "experiment": "0.2_adem_contrastive",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "train_path": str(args.train_path),
            "val_path": str(args.val_path),
            "test_path": str(args.test_path),
            "train_pairs": len(train_cues),
            "val_pairs": len(val_cues),
            "test_pairs": len(test_cues),
            "memory_docs_test": len(eval_set.memory_docs),
            "max_features": args.max_features,
            "in_dim": in_dim,
            "hidden_dim": args.hidden_dim,
            "emb_dim": args.emb_dim,
            "batch_size": args.batch_size,
            "epochs": args.epochs,
            "lr": args.lr,
            "temperature": args.temperature,
            "beta": args.beta,
            "device": str(device),
            "seed": args.seed,
        },
        "training": train_info,
        "metrics": {
            "baseline_tfidf": tfidf_metrics,
            "adem_contrastive": adem_metrics,
            "signal": signal,
        },
    }

    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    with args.results_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
