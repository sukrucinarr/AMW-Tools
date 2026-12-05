#!/usr/bin/env python3
"""
Embedding-based controlled evaluation for co-evolution experiments.

Defines in-distribution (ID) and out-of-distribution (OOD) relative to the
proposer's generated questions using embedding distance against a reference pool
from Big-Math-RL-Verified. The solver is evaluated on the nearest-K (ID) and
farthest-K (OOD) slices.

Usage:
    # One-time: precompute reference embeddings
    python evaluation/embedding_eval.py --precompute --samples_per_domain 200

    # Per-iteration: evaluate solver
    CUDA_VISIBLE_DEVICES=3 python evaluation/embedding_eval.py \
        --solver_path /path/to/solver \
        --experiment_name qwen3b_baseline_solver \
        --iteration 3
"""

import os
import sys

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
HF_CACHE = f"{STORAGE_PATH}/hf_cache"
os.environ.setdefault("HF_HOME", HF_CACHE)
os.environ.setdefault("HF_HUB_CACHE", f"{HF_CACHE}/hub")
os.environ.setdefault("HF_DATASETS_CACHE", f"{HF_CACHE}/datasets")
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", f"{HF_CACHE}/hub")
os.environ.setdefault("TRANSFORMERS_CACHE", f"{HF_CACHE}/transformers")
os.environ.setdefault("HF_TOKEN", os.getenv("HF_TOKEN", ""))

sys.path.insert(0, str(os.path.join(os.path.dirname(__file__), "..")))

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

EMBEDDING_MODEL = "all-MiniLM-L6-v2"
DATASET_NAME = "SynthLabsAI/Big-Math-RL-Verified"
REFERENCE_CACHE = Path(STORAGE_PATH) / "evaluation" / "bigmath_reference.npz"
REFERENCE_META = Path(STORAGE_PATH) / "evaluation" / "bigmath_reference_meta.json"
SEED = 42


def extract_domain(domain_field) -> str:
    if isinstance(domain_field, list):
        domain_field = domain_field[0] if domain_field else "unknown"
    parts = [p.strip() for p in domain_field.split("->")]
    if len(parts) >= 2:
        return parts[1]
    return parts[0]


# ─────────────────────────────────────────────────────────────────────────────
# Step 1: Precompute reference embeddings
# ─────────────────────────────────────────────────────────────────────────────

def precompute_reference(samples_per_domain: int = 200):
    """Load Big-Math, stratify by domain, embed, and cache to disk."""
    import random
    from datasets import load_dataset
    from sentence_transformers import SentenceTransformer

    print(f"Loading {DATASET_NAME}...")
    dataset = load_dataset(DATASET_NAME, split="train")
    print(f"  Total problems: {len(dataset)}")

    by_domain = defaultdict(list)
    for row in dataset:
        domain = extract_domain(row["domain"])
        by_domain[domain].append({
            "problem": row["problem"],
            "answer": str(row["answer"]),
            "domain": domain,
            "source": row.get("source", ""),
        })

    print(f"  Domains ({len(by_domain)}):")
    for d in sorted(by_domain, key=lambda x: -len(by_domain[x])):
        print(f"    {d}: {len(by_domain[d])}")

    random.seed(SEED)
    sampled = []
    for domain, rows in sorted(by_domain.items()):
        k = min(samples_per_domain, len(rows))
        sampled.extend(random.sample(rows, k))

    random.shuffle(sampled)
    print(f"  Sampled {len(sampled)} problems")

    problems = [s["problem"] for s in sampled]
    print(f"  Embedding {len(problems)} problems with {EMBEDDING_MODEL}...")
    model = SentenceTransformer(EMBEDDING_MODEL)
    embeddings = model.encode(problems, normalize_embeddings=True, show_progress_bar=True, batch_size=64)
    embeddings = np.array(embeddings, dtype=np.float32)

    REFERENCE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(str(REFERENCE_CACHE), embeddings=embeddings)
    with open(REFERENCE_META, "w") as f:
        json.dump(sampled, f, indent=2)

    print(f"  Saved embeddings to {REFERENCE_CACHE} ({embeddings.shape})")
    print(f"  Saved metadata to {REFERENCE_META}")
    return embeddings, sampled


def load_reference() -> Tuple[np.ndarray, List[Dict]]:
    """Load cached reference embeddings and metadata."""
    if not REFERENCE_CACHE.exists() or not REFERENCE_META.exists():
        raise FileNotFoundError(
            f"Reference cache not found at {REFERENCE_CACHE}. "
            "Run with --precompute first."
        )
    data = np.load(str(REFERENCE_CACHE))
    embeddings = data["embeddings"]
    with open(REFERENCE_META) as f:
        meta = json.load(f)
    print(f"  Loaded {len(meta)} reference problems ({embeddings.shape})")
    return embeddings, meta


# ─────────────────────────────────────────────────────────────────────────────
# Step 2: Per-iteration evaluation
# ─────────────────────────────────────────────────────────────────────────────

def load_proposer_questions(experiment_name: str, iteration: int) -> List[str]:
    """Load proposer-generated questions from results files."""
    pattern = f"{experiment_name}_v{iteration}_*_results.json"
    results_dir = Path(STORAGE_PATH) / "generated_question"

    questions = []
    for f in sorted(results_dir.glob(pattern)):
        with open(f) as fh:
            data = json.load(fh)
        for item in data:
            q = item.get("question", "").strip()
            if q:
                questions.append(q)

    if not questions:
        alt_pattern = f"*{experiment_name}*v{iteration}*results.json"
        for f in sorted(results_dir.glob(alt_pattern)):
            with open(f) as fh:
                data = json.load(fh)
            for item in data:
                q = item.get("question", "").strip()
                if q:
                    questions.append(q)

    print(f"  Loaded {len(questions)} proposer questions for {experiment_name} iter {iteration}")
    return questions


def compute_id_ood_slices(
    ref_embeddings: np.ndarray,
    ref_meta: List[Dict],
    proposer_questions: List[str],
    k: int = 200,
) -> Tuple[List[Dict], List[Dict], Dict]:
    """
    Compute ID and OOD slices by embedding distance from proposer centroid.

    Returns (id_problems, ood_problems, diagnostics).
    """
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(EMBEDDING_MODEL)

    print(f"  Embedding {len(proposer_questions)} proposer questions...")
    proposer_embeddings = model.encode(
        proposer_questions, normalize_embeddings=True,
        show_progress_bar=True, batch_size=64,
    )
    proposer_embeddings = np.array(proposer_embeddings, dtype=np.float32)

    centroid = proposer_embeddings.mean(axis=0)
    centroid = centroid / np.linalg.norm(centroid)

    # cosine similarity (embeddings are normalized, so dot product = cosine sim)
    similarities = ref_embeddings @ centroid
    distances = 1.0 - similarities

    sorted_indices = np.argsort(distances)

    k = min(k, len(sorted_indices) // 3)

    id_indices = sorted_indices[:k]
    ood_indices = sorted_indices[-k:]

    id_problems = []
    for idx in id_indices:
        entry = dict(ref_meta[idx])
        entry["distance"] = float(distances[idx])
        entry["split"] = "id"
        id_problems.append(entry)

    ood_problems = []
    for idx in ood_indices:
        entry = dict(ref_meta[idx])
        entry["distance"] = float(distances[idx])
        entry["split"] = "ood"
        ood_problems.append(entry)

    id_domains = Counter(p["domain"] for p in id_problems)
    ood_domains = Counter(p["domain"] for p in ood_problems)

    diagnostics = {
        "proposer_n": len(proposer_questions),
        "reference_n": len(ref_meta),
        "k": k,
        "id_distance_mean": float(np.mean([p["distance"] for p in id_problems])),
        "id_distance_max": float(np.max([p["distance"] for p in id_problems])),
        "ood_distance_min": float(np.min([p["distance"] for p in ood_problems])),
        "ood_distance_mean": float(np.mean([p["distance"] for p in ood_problems])),
        "id_domains": dict(id_domains.most_common()),
        "ood_domains": dict(ood_domains.most_common()),
    }

    print(f"  ID slice: {len(id_problems)} problems, "
          f"distance range [{diagnostics['id_distance_mean']:.3f} mean, "
          f"{diagnostics['id_distance_max']:.3f} max]")
    print(f"    Domains: {dict(id_domains.most_common(5))}")
    print(f"  OOD slice: {len(ood_problems)} problems, "
          f"distance range [{diagnostics['ood_distance_min']:.3f} min, "
          f"{diagnostics['ood_distance_mean']:.3f} mean]")
    print(f"    Domains: {dict(ood_domains.most_common(5))}")

    return id_problems, ood_problems, diagnostics


def evaluate_solver(
    solver_path: str,
    problems: List[Dict],
    max_tokens: int = 2048,
    temperature: float = 0.0,
) -> List[Dict]:
    """Evaluate solver on a list of problems with symbolic answer verification."""
    from vllm import LLM, SamplingParams
    from math_verify import parse, verify

    llm = LLM(
        model=solver_path,
        tensor_parallel_size=1,
        gpu_memory_utilization=float(os.environ.get("GPU_MEM_UTIL", "0.6")),
        trust_remote_code=True,
    )

    sampling_params = SamplingParams(
        temperature=temperature,
        max_tokens=max_tokens,
        stop=["</s>", "<|endoftext|>", "<|im_end|>"],
    )

    prompts = []
    for p in problems:
        prompt = (
            r"Please reason step by step, and put your final answer within \boxed{}."
            f"\n\n{p['problem']}"
        )
        prompts.append(prompt)

    print(f"  Generating {len(prompts)} responses...")
    outputs = llm.generate(prompts, sampling_params)

    results = []
    for i, output in enumerate(outputs):
        response = output.outputs[0].text
        boxed_match = re.search(r"\\boxed\{([^}]+)\}", response)
        predicted = boxed_match.group(1).strip() if boxed_match else None

        expected = problems[i]["answer"]

        correct = False
        if predicted is not None:
            try:
                correct = verify(parse(expected), parse(predicted))
            except Exception:
                try:
                    pred_val = float(predicted.replace(",", ""))
                    exp_val = float(str(expected).replace(",", ""))
                    correct = abs(pred_val - exp_val) < 1e-6
                except (ValueError, TypeError):
                    correct = str(predicted).strip() == str(expected).strip()

        results.append({
            "problem": problems[i]["problem"],
            "domain": problems[i].get("domain", "unknown"),
            "distance": problems[i].get("distance", 0),
            "split": problems[i].get("split", "unknown"),
            "expected": expected,
            "predicted": predicted,
            "correct": correct,
        })

    return results


def compute_metrics(results: List[Dict]) -> Dict:
    """Compute accuracy overall and by domain."""
    if not results:
        return {"accuracy": 0.0, "n": 0, "by_domain": {}}

    correct = sum(1 for r in results if r["correct"])
    total = len(results)

    by_domain = defaultdict(lambda: {"correct": 0, "total": 0})
    for r in results:
        by_domain[r["domain"]]["total"] += 1
        if r["correct"]:
            by_domain[r["domain"]]["correct"] += 1

    domain_acc = {
        d: data["correct"] / data["total"] if data["total"] > 0 else 0
        for d, data in sorted(by_domain.items())
    }

    return {
        "accuracy": correct / total,
        "n": total,
        "correct": correct,
        "by_domain": domain_acc,
    }


def run_evaluation(
    solver_path: str,
    experiment_name: str,
    iteration: int,
    k: int = 200,
):
    """Full evaluation pipeline for one iteration."""
    print("=" * 70)
    print("Embedding-Based Controlled Evaluation")
    print("=" * 70)
    print(f"  Solver:     {solver_path}")
    print(f"  Experiment: {experiment_name}")
    print(f"  Iteration:  {iteration}")
    print(f"  K:          {k}")
    print("=" * 70)

    print("\nLoading reference embeddings...")
    ref_embeddings, ref_meta = load_reference()

    print("\nLoading proposer questions...")
    proposer_questions = load_proposer_questions(experiment_name, iteration)
    if not proposer_questions:
        print("ERROR: No proposer questions found. Skipping evaluation.")
        return

    print("\nComputing ID/OOD slices...")
    id_problems, ood_problems, diagnostics = compute_id_ood_slices(
        ref_embeddings, ref_meta, proposer_questions, k=k,
    )

    print(f"\nEvaluating solver on {len(id_problems)} ID problems...")
    id_results = evaluate_solver(solver_path, id_problems)
    id_metrics = compute_metrics(id_results)

    print(f"\nEvaluating solver on {len(ood_problems)} OOD problems...")
    ood_results = evaluate_solver(solver_path, ood_problems)
    ood_metrics = compute_metrics(ood_results)

    gap = id_metrics["accuracy"] - ood_metrics["accuracy"]

    print("\n" + "=" * 70)
    print("RESULTS")
    print("=" * 70)
    print(f"  ID Accuracy:  {id_metrics['accuracy']:.1%} ({id_metrics['correct']}/{id_metrics['n']})")
    print(f"  OOD Accuracy: {ood_metrics['accuracy']:.1%} ({ood_metrics['correct']}/{ood_metrics['n']})")
    print(f"  ID-OOD Gap:   {gap:.1%}")

    print("\n  ID domains:")
    for d, acc in sorted(id_metrics["by_domain"].items(), key=lambda x: -x[1]):
        n = sum(1 for r in id_results if r["domain"] == d)
        print(f"    {d}: {acc:.1%} (n={n})")

    print("\n  OOD domains:")
    for d, acc in sorted(ood_metrics["by_domain"].items(), key=lambda x: -x[1]):
        n = sum(1 for r in ood_results if r["domain"] == d)
        print(f"    {d}: {acc:.1%} (n={n})")

    output = {
        "experiment": experiment_name,
        "iteration": iteration,
        "solver_path": solver_path,
        "id_accuracy": id_metrics["accuracy"],
        "ood_accuracy": ood_metrics["accuracy"],
        "id_ood_gap": gap,
        "id_n": id_metrics["n"],
        "ood_n": ood_metrics["n"],
        "id_domain_breakdown": id_metrics["by_domain"],
        "ood_domain_breakdown": ood_metrics["by_domain"],
        "diagnostics": diagnostics,
        "id_results": id_results,
        "ood_results": ood_results,
    }

    output_dir = Path(STORAGE_PATH) / "evaluation" / "embedding_eval" / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    out_file = output_dir / f"{experiment_name}_iter{iteration}_results.json"
    with open(out_file, "w") as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\n  Results saved to {out_file}")


def main():
    parser = argparse.ArgumentParser(description="Embedding-based controlled evaluation")
    parser.add_argument("--precompute", action="store_true",
                        help="Precompute reference embeddings from Big-Math")
    parser.add_argument("--samples_per_domain", type=int, default=200,
                        help="Samples per domain for reference pool (default: 200)")
    parser.add_argument("--solver_path", type=str, default=None,
                        help="Path to solver model for evaluation")
    parser.add_argument("--experiment_name", type=str, default=None,
                        help="Experiment name (for loading proposer questions)")
    parser.add_argument("--iteration", type=int, default=0,
                        help="Current iteration")
    parser.add_argument("--k", type=int, default=200,
                        help="Number of ID and OOD problems (default: 200)")
    args = parser.parse_args()

    if args.precompute:
        precompute_reference(args.samples_per_domain)
        return

    if not args.solver_path or not args.experiment_name:
        parser.error("--solver_path and --experiment_name required for evaluation")

    run_evaluation(
        solver_path=args.solver_path,
        experiment_name=args.experiment_name,
        iteration=args.iteration,
        k=args.k,
    )


if __name__ == "__main__":
    main()
