#!/usr/bin/env python3
"""Round 4: Dense 32D vs Sparse 4096-bit vector duel.

Compares PCA-compressed dense vectors (cosine similarity) against
sparse SDR vectors (Hamming distance) for memory retrieval accuracy.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.decomposition import PCA
from transformers import AutoModel, AutoTokenizer


DEFAULT_DATA = Path("data/fact_pairs_all.jsonl")
DEFAULT_OUT = Path("results/duel_results.json")
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def clean_text(s: str, max_chars: int = 1000) -> str:
    s = " ".join(str(s).split())
    return s[:max_chars] if len(s) > max_chars else s


def make_noisy_query(text: str, rng: random.Random) -> str:
    words = text.split()
    if len(words) < 4:
        return text

    # 1) Random token dropout (keep 55-75%)
    keep_ratio = rng.uniform(0.55, 0.75)
    kept = [w for w in words if rng.random() < keep_ratio]
    if len(kept) < 3:
        kept = words[:3]

    # 2) Swap some neighboring words
    for i in range(len(kept) - 1):
        if rng.random() < 0.08:
            kept[i], kept[i + 1] = kept[i + 1], kept[i]

    # 3) Character typo in one word
    if kept and rng.random() < 0.5:
        idx = rng.randrange(len(kept))
        w = kept[idx]
        if len(w) > 4:
            pos = rng.randrange(1, len(w) - 1)
            w = w[:pos] + rng.choice("aeiourslt") + w[pos + 1 :]
            kept[idx] = w

    return " ".join(kept)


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
    batch_size: int = 64,
    max_len: int = 160,
) -> np.ndarray:
    model.eval()
    out: list[np.ndarray] = []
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
    return np.vstack(out)


def to_sparse_sdr(
    dense: np.ndarray,
    proj: np.ndarray,
    n_bits: int = 4096,
    k_active: int = 82,
) -> np.ndarray:
    projected = dense @ proj  # [N, 4096]
    n = projected.shape[0]
    bits = np.zeros((n, n_bits), dtype=np.uint8)
    top_idx = np.argpartition(projected, -k_active, axis=1)[:, -k_active:]
    rows = np.arange(n)[:, None]
    bits[rows, top_idx] = 1
    return bits


def pack_bits_matrix(bits: np.ndarray) -> np.ndarray:
    return np.packbits(bits, axis=1, bitorder="little")


def hamming_distances(query_packed: np.ndarray, mem_packed: np.ndarray, popcount_lut: np.ndarray) -> np.ndarray:
    xor = np.bitwise_xor(mem_packed, query_packed[None, :])  # [N, 512]
    d = popcount_lut[xor].sum(axis=1)
    return d.astype(np.int32)


def mrr_from_ranks(ranks: list[int]) -> float:
    return float(np.mean([1.0 / r for r in ranks])) if ranks else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description="Dense vs Sparse vector duel")
    parser.add_argument("--data-path", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--out-path", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--memory-size", type=int, default=1600)
    parser.add_argument("--num-queries", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    np.random.seed(args.seed)

    rows = read_jsonl(args.data_path)
    texts = [clean_text(r.get("fact_text", "")) for r in rows]
    texts = [t for t in texts if len(t) >= 20]
    rng.shuffle(texts)
    mem_texts = texts[: min(args.memory_size, len(texts))]
    q_base = mem_texts[: min(args.num_queries, len(mem_texts))]
    q_texts = [make_noisy_query(t, rng) for t in q_base]
    gt_idx = list(range(len(q_texts)))  # query i comes from memory i

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModel.from_pretrained(MODEL_NAME).to(device)

    mem_emb = embed_texts(mem_texts, tokenizer, model, device=device)
    q_emb = embed_texts(q_texts, tokenizer, model, device=device)

    # A) Dense 32D (PCA) + cosine
    pca = PCA(n_components=32, random_state=args.seed)
    mem_32 = pca.fit_transform(mem_emb).astype(np.float32)
    q_32 = pca.transform(q_emb).astype(np.float32)
    mem_32 = mem_32 / (np.linalg.norm(mem_32, axis=1, keepdims=True) + 1e-12)
    q_32 = q_32 / (np.linalg.norm(q_32, axis=1, keepdims=True) + 1e-12)

    t0 = time.perf_counter()
    scores_dense = q_32 @ mem_32.T
    ranks_dense = np.argsort(scores_dense, axis=1)[:, ::-1]
    t1 = time.perf_counter()

    hit1_dense = 0
    hit5_dense = 0
    rr_dense: list[int] = []
    for i, g in enumerate(gt_idx):
        pred = ranks_dense[i].tolist()
        if pred[0] == g:
            hit1_dense += 1
        if g in pred[:5]:
            hit5_dense += 1
        rr_dense.append(pred.index(g) + 1)

    # B) Sparse 4096-bit (random projection + kWTA) + Hamming
    proj = np.random.normal(0.0, 1.0, size=(mem_emb.shape[1], 4096)).astype(np.float32)
    mem_bits = to_sparse_sdr(mem_emb, proj, n_bits=4096, k_active=82)
    q_bits = to_sparse_sdr(q_emb, proj, n_bits=4096, k_active=82)
    mem_packed = pack_bits_matrix(mem_bits)
    q_packed = pack_bits_matrix(q_bits)
    pop_lut = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)

    t2 = time.perf_counter()
    all_dists = []
    for i in range(len(q_packed)):
        all_dists.append(hamming_distances(q_packed[i], mem_packed, pop_lut))
    dmat = np.vstack(all_dists)
    ranks_sparse = np.argsort(dmat, axis=1)  # lower distance = better
    t3 = time.perf_counter()

    hit1_sparse = 0
    hit5_sparse = 0
    rr_sparse: list[int] = []
    for i, g in enumerate(gt_idx):
        pred = ranks_sparse[i].tolist()
        if pred[0] == g:
            hit1_sparse += 1
        if g in pred[:5]:
            hit5_sparse += 1
        rr_sparse.append(pred.index(g) + 1)

    n = max(1, len(gt_idx))
    dense_metrics = {
        "top1": hit1_dense / n,
        "top5": hit5_dense / n,
        "mrr": mrr_from_ranks(rr_dense),
        "search_ms_per_query": ((t1 - t0) * 1000.0) / n,
    }
    sparse_metrics = {
        "top1": hit1_sparse / n,
        "top5": hit5_sparse / n,
        "mrr": mrr_from_ranks(rr_sparse),
        "search_ms_per_query": ((t3 - t2) * 1000.0) / n,
        "avg_active_bits_mem": float(mem_bits.sum(axis=1).mean()),
        "avg_active_bits_query": float(q_bits.sum(axis=1).mean()),
    }

    out = {
        "experiment": "vector_duel_dense32_vs_sparse4096",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "data_path": str(args.data_path),
            "memory_size": len(mem_texts),
            "num_queries": len(q_texts),
            "seed": args.seed,
            "dense_dim": 32,
            "sparse_bits": 4096,
            "sparse_k_active": 82,
            "embedding_model": MODEL_NAME,
            "device": str(device),
        },
        "results": {
            "dense32_cosine": dense_metrics,
            "sparse4096_hamming": sparse_metrics,
            "delta_sparse_minus_dense": {
                "top1": sparse_metrics["top1"] - dense_metrics["top1"],
                "top5": sparse_metrics["top5"] - dense_metrics["top5"],
                "mrr": sparse_metrics["mrr"] - dense_metrics["mrr"],
                "search_ms_per_query": sparse_metrics["search_ms_per_query"] - dense_metrics["search_ms_per_query"],
            },
        },
    }

    args.out_path.parent.mkdir(parents=True, exist_ok=True)
    with args.out_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
