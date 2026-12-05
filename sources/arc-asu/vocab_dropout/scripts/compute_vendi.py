#!/usr/bin/env python3
"""
Compute Vendi Score and Fréchet distance for proposer-generated questions.

Vendi Score (Friedman & Dieng, 2023) measures the effective number of distinct
question "types" via the eigenspectrum of a cosine similarity kernel.
Fréchet distance measures distributional shift between iterations.

Usage:
    CUDA_VISIBLE_DEVICES=3 python scripts/compute_vendi.py \
        --experiments qwen1.5b_rzero_baseline_solver qwen1.5b_rzero_topk25_solver \
        --all_iterations 5
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy import linalg

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
HF_CACHE = f"{STORAGE_PATH}/hf_cache"
os.environ["HF_HOME"] = HF_CACHE
os.environ["HF_HUB_CACHE"] = f"{HF_CACHE}/hub"
os.environ["TRANSFORMERS_CACHE"] = f"{HF_CACHE}/transformers"
os.environ["HUGGINGFACE_HUB_CACHE"] = f"{HF_CACHE}/hub"

EMBED_MODEL = "all-MiniLM-L6-v2"
MAX_SAMPLES = 5000  # subsample for tractable eigendecomposition


def load_questions(experiment: str, iteration: int) -> List[str]:
    """Load question texts from generated_question results files."""
    questions = []
    for shard in range(10):
        f = Path(STORAGE_PATH) / "generated_question" / f"{experiment}_v{iteration}_{shard}_results.json"
        if f.exists():
            with open(f) as fh:
                for item in json.load(fh):
                    q = item.get("question", "").strip()
                    if q and len(q) > 20:
                        questions.append(q)
    return questions


def embed_questions(questions: List[str], model) -> np.ndarray:
    """Embed questions using sentence-transformers. Returns (n, d) array."""
    embeddings = model.encode(questions, batch_size=256, show_progress_bar=False,
                              normalize_embeddings=True)
    return np.array(embeddings, dtype=np.float32)


def vendi_score(embeddings: np.ndarray, max_n: int = MAX_SAMPLES) -> float:
    """
    Compute Vendi Score = exp(entropy of eigenvalues of K/n).

    K_ij = cosine_similarity(x_i, x_j). Since embeddings are L2-normalized,
    K = E @ E^T.

    Returns the effective number of distinct question types.
    """
    n = embeddings.shape[0]
    if n > max_n:
        rng = np.random.RandomState(42)
        idx = rng.choice(n, max_n, replace=False)
        embeddings = embeddings[idx]
        n = max_n

    K = embeddings @ embeddings.T
    eigvals = linalg.eigvalsh(K)
    eigvals = np.maximum(eigvals, 0)  # numerical stability

    # normalize so they sum to 1
    eigvals = eigvals / eigvals.sum()

    # Shannon entropy, skipping zeros
    mask = eigvals > 1e-12
    H = -np.sum(eigvals[mask] * np.log(eigvals[mask]))

    return float(np.exp(H))


def frechet_distance(mu1: np.ndarray, sigma1: np.ndarray,
                     mu2: np.ndarray, sigma2: np.ndarray) -> float:
    """Fréchet distance between two multivariate Gaussians."""
    diff = mu1 - mu2
    covmean, _ = linalg.sqrtm(sigma1 @ sigma2, disp=False)
    if np.iscomplexobj(covmean):
        covmean = covmean.real
    return float(diff @ diff + np.trace(sigma1 + sigma2 - 2 * covmean))


def embedding_stats(embeddings: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Compute mean and covariance for Fréchet distance."""
    mu = np.mean(embeddings, axis=0)
    sigma = np.cov(embeddings, rowvar=False)
    return mu, sigma


def effective_dimensionality(embeddings: np.ndarray, threshold: float = 0.95) -> int:
    """Number of PCA components needed to explain `threshold` fraction of variance."""
    centered = embeddings - embeddings.mean(axis=0)
    _, s, _ = linalg.svd(centered, full_matrices=False)
    explained = np.cumsum(s ** 2) / np.sum(s ** 2)
    return int(np.searchsorted(explained, threshold) + 1)


def main():
    parser = argparse.ArgumentParser(description="Compute Vendi Score and Fréchet distance")
    parser.add_argument("--experiment", type=str, default=None)
    parser.add_argument("--experiments", type=str, nargs="+", default=None)
    parser.add_argument("--iteration", type=int, default=1)
    parser.add_argument("--all_iterations", type=int, default=0)
    parser.add_argument("--max_samples", type=int, default=MAX_SAMPLES,
                        help="Max questions for Vendi eigendecomposition")
    parser.add_argument("--output", type=str, default=None)
    args = parser.parse_args()

    experiments = args.experiments or ([args.experiment] if args.experiment else [])
    if not experiments:
        parser.error("Provide --experiment or --experiments")

    iterations = list(range(1, args.all_iterations + 1)) if args.all_iterations > 0 else [args.iteration]

    print(f"Embed model: {EMBED_MODEL}")
    print(f"Experiments: {experiments}")
    print(f"Iterations:  {iterations}")
    print(f"Max samples: {args.max_samples}")

    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(EMBED_MODEL, cache_folder=f"{HF_CACHE}/hub")

    all_results = {}

    for exp in experiments:
        all_results[exp] = {}
        prev_stats = None

        for it in iterations:
            print(f"\n{'='*60}")
            print(f"{exp} iter {it}")
            print(f"{'='*60}")

            questions = load_questions(exp, it)
            if not questions:
                print("  No questions found!")
                all_results[exp][it] = {"error": "no_questions"}
                prev_stats = None
                continue

            print(f"  Loaded {len(questions)} questions")

            t0 = time.time()
            embeddings = embed_questions(questions, model)
            t_embed = time.time() - t0
            print(f"  Embedded in {t_embed:.1f}s -> shape {embeddings.shape}")

            t0 = time.time()
            vs = vendi_score(embeddings, max_n=args.max_samples)
            t_vendi = time.time() - t0
            print(f"  Vendi Score: {vs:.1f}  ({t_vendi:.1f}s)")

            eff_dim = effective_dimensionality(embeddings)
            print(f"  Effective dimensionality (95%): {eff_dim}")

            mu, sigma = embedding_stats(embeddings)
            cur_stats = (mu, sigma)

            fd = None
            if prev_stats is not None:
                fd = frechet_distance(prev_stats[0], prev_stats[1], mu, sigma)
                print(f"  Fréchet distance (iter {it-1} -> {it}): {fd:.4f}")

            prev_stats = cur_stats

            all_results[exp][it] = {
                "experiment": exp,
                "iteration": it,
                "n_questions": len(questions),
                "vendi_score": vs,
                "effective_dimensionality_95": eff_dim,
                "frechet_from_prev": fd,
            }

    # Summary
    print("\n" + "=" * 70)
    print("VENDI SCORE SUMMARY")
    print("=" * 70)
    header = f"{'Experiment':<45} " + " ".join(f"{'Iter '+str(i):>8}" for i in iterations)
    print(header)
    print("-" * 70)
    for exp in experiments:
        values = []
        for it in iterations:
            r = all_results[exp].get(it, {})
            v = r.get("vendi_score", float('nan'))
            values.append(f"{v:>8.1f}")
        label = exp.replace("_solver", "").replace("qwen1.5b_rzero_", "")
        print(f"{label:<45} " + " ".join(values))

    print("\n" + "=" * 70)
    print("EFFECTIVE DIMENSIONALITY (95% variance)")
    print("=" * 70)
    print(header)
    print("-" * 70)
    for exp in experiments:
        values = []
        for it in iterations:
            r = all_results[exp].get(it, {})
            v = r.get("effective_dimensionality_95", float('nan'))
            values.append(f"{v:>8}")
        label = exp.replace("_solver", "").replace("qwen1.5b_rzero_", "")
        print(f"{label:<45} " + " ".join(values))

    print("\n" + "=" * 70)
    print("FRÉCHET DISTANCE (consecutive iterations)")
    print("=" * 70)
    if len(iterations) > 1:
        fheader = f"{'Experiment':<45} " + " ".join(f"{str(i-1)+'->'+str(i):>8}" for i in iterations[1:])
        print(fheader)
        print("-" * 70)
        for exp in experiments:
            values = []
            for it in iterations[1:]:
                r = all_results[exp].get(it, {})
                v = r.get("frechet_from_prev")
                values.append(f"{v:>8.4f}" if v is not None else f"{'N/A':>8}")
            label = exp.replace("_solver", "").replace("qwen1.5b_rzero_", "")
            print(f"{label:<45} " + " ".join(values))

    # Save
    out_path = args.output or f"{STORAGE_PATH}/analysis/vendi_results.json"
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)

    serializable = {}
    for exp in all_results:
        serializable[exp] = {}
        for it, result in all_results[exp].items():
            serializable[exp][str(it)] = result

    with open(out_path, "w") as f:
        json.dump(serializable, f, indent=2)
    print(f"\nResults saved to: {out_path}")


if __name__ == "__main__":
    main()
