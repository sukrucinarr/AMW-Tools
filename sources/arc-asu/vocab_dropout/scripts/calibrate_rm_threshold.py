#!/usr/bin/env python3
"""
Calibrate a reward model threshold using Big-Math-RL-Verified.

Samples problems stratified by math domain, then builds three classes:
  1. Correct: question paired with its gold answer
  2. Shuffled: question paired with a random other answer (semantic mismatch)
  3. Perturbed: correct answer with small numeric perturbation

Scores all with Skywork-Reward-V2-Llama-3.2-3B and finds optimal thresholds,
both globally and per-domain.

Usage:
    CUDA_VISIBLE_DEVICES=3 python scripts/calibrate_rm_threshold.py
    CUDA_VISIBLE_DEVICES=3 python scripts/calibrate_rm_threshold.py --samples_per_domain 50
"""

import os

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
HF_CACHE = f"{STORAGE_PATH}/hf_cache"
os.environ["HF_HOME"] = HF_CACHE
os.environ["HF_HUB_CACHE"] = f"{HF_CACHE}/hub"
os.environ["HF_DATASETS_CACHE"] = f"{HF_CACHE}/datasets"
os.environ["HUGGINGFACE_HUB_CACHE"] = f"{HF_CACHE}/hub"
os.environ["TRANSFORMERS_CACHE"] = f"{HF_CACHE}/transformers"
# HF_TOKEN is read from the environment
os.environ.pop("XDG_CACHE_HOME", None)

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from datasets import load_dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer

RM_MODEL = "./rzero_artifacts/models/Skywork-Reward-V2-Llama-3.2-3B"
DATASET_NAME = "SynthLabsAI/Big-Math-RL-Verified"
SEED = 42


def extract_domain(domain_field) -> str:
    """
    Extract a usable domain string from the dataset's domain field.

    The field is a list like ['Mathematics -> Algebra -> Equations and Inequalities -> Other'].
    We take the second level (e.g. 'Algebra') as the grouping key.
    """
    if isinstance(domain_field, list):
        domain_field = domain_field[0] if domain_field else "unknown"
    parts = [p.strip() for p in domain_field.split("->")]
    # Use second level if available (e.g. "Algebra", "Geometry", "Calculus")
    if len(parts) >= 2:
        return parts[1]
    return parts[0]


def load_bigmath(samples_per_domain: int = 100):
    """
    Load Big-Math-RL-Verified, stratified by domain.

    Returns list of dicts with keys: problem, answer, domain, source.
    """
    print(f"Loading {DATASET_NAME}...")
    dataset = load_dataset(DATASET_NAME, split="train")
    print(f"  Total problems: {len(dataset)}")

    by_domain = defaultdict(list)
    for row in dataset:
        domain = extract_domain(row["domain"])
        by_domain[domain].append({**row, "domain": domain})

    print(f"  Domains ({len(by_domain)}):")
    for d in sorted(by_domain, key=lambda x: -len(by_domain[x])):
        print(f"    {d}: {len(by_domain[d])}")

    random.seed(SEED)
    sampled = []
    for domain, rows in sorted(by_domain.items()):
        k = min(samples_per_domain, len(rows))
        sampled.extend(random.sample(rows, k))

    random.shuffle(sampled)
    print(f"  Sampled {len(sampled)} problems across {len(by_domain)} domains "
          f"({samples_per_domain} per domain, capped at domain size)")
    return sampled


def format_solution(problem: str, answer: str) -> str:
    """
    Format a (problem, answer) pair as a plausible assistant response.

    The RM scores (user, assistant) conversation pairs. We need the assistant
    message to look like a real solution, not just a boxed answer. We include
    light reasoning scaffolding so the RM's signal comes from answer correctness
    rather than solution length.
    """
    return (
        f"I need to solve this problem carefully.\n\n"
        f"Let me work through the key steps.\n\n"
        f"After analyzing the problem and computing the result, "
        f"the final answer is $\\boxed{{{answer}}}$."
    )


def perturb_answer(answer: str) -> str:
    """
    Create a plausible wrong answer by perturbing the original.

    Handles:
    - Plain integers/floats: numeric offset
    - LaTeX fractions \\frac{a}{b}: perturb numerator or denominator
    - LaTeX expressions with leading integers (e.g. "3\\sqrt{2}"): perturb the integer
    - Single letters (multiple choice): swap to different letter
    - Other symbolic: return None (caller should skip perturbed class)
    """
    answer = answer.strip()

    # Plain numeric
    try:
        val = float(answer.replace(",", ""))
        offsets = [1, -1, 2, -2, 5, -5, 10, -10]
        wrong_val = val + random.choice(offsets)
        if val == int(val):
            return str(int(wrong_val))
        return f"{wrong_val:.2f}"
    except ValueError:
        pass

    # LaTeX fraction: \frac{a}{b}
    frac_match = re.match(r"\\frac\{(\d+)\}\{(\d+)\}", answer)
    if frac_match:
        num, den = int(frac_match.group(1)), int(frac_match.group(2))
        if random.random() < 0.5:
            num += random.choice([1, -1, 2])
        else:
            den += random.choice([1, 2])
            den = max(1, den)
        return f"\\frac{{{num}}}{{{den}}}"

    # Leading integer with LaTeX (e.g. "3\sqrt{2}", "12\pi")
    leading_match = re.match(r"^(\d+)(.*)", answer)
    if leading_match and leading_match.group(2):
        val = int(leading_match.group(1))
        rest = leading_match.group(2)
        wrong_val = val + random.choice([1, -1, 2, -2])
        return f"{wrong_val}{rest}"

    # Single letter (multiple choice)
    if len(answer) == 1 and answer.isalpha():
        options = [c for c in "ABCDEFGH" if c != answer.upper()]
        return random.choice(options)

    # Cannot reliably perturb — signal to caller
    return None


def score_batch(rm, tokenizer, conversations, device, batch_size=8):
    """Score a list of conversations with the RM."""
    scores = []
    for i in range(0, len(conversations), batch_size):
        batch = conversations[i : i + batch_size]
        formatted = []
        for conv in batch:
            text = tokenizer.apply_chat_template(conv, tokenize=False)
            if tokenizer.bos_token and text.startswith(tokenizer.bos_token):
                text = text[len(tokenizer.bos_token):]
            formatted.append(text)

        encodings = tokenizer(
            formatted,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=4096,
        ).to(device)

        with torch.no_grad():
            logits = rm(**encodings).logits.squeeze(-1)

        scores.extend(logits.cpu().tolist())
        if (i // batch_size) % 20 == 0:
            print(f"  scored {min(i + batch_size, len(conversations))}/{len(conversations)}")

    return scores


def find_optimal_threshold(correct_scores, incorrect_scores):
    """Find threshold that maximizes F1 (treating 'correct' as positive class)."""
    all_scores = correct_scores + incorrect_scores
    labels = [1] * len(correct_scores) + [0] * len(incorrect_scores)

    best_f1 = 0
    best_threshold = 0
    best_stats = {}

    thresholds = np.linspace(min(all_scores), max(all_scores), 500)
    for t in thresholds:
        tp = sum(1 for s, l in zip(all_scores, labels) if s >= t and l == 1)
        fp = sum(1 for s, l in zip(all_scores, labels) if s >= t and l == 0)
        fn = sum(1 for s, l in zip(all_scores, labels) if s < t and l == 1)
        tn = sum(1 for s, l in zip(all_scores, labels) if s < t and l == 0)

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0

        if f1 > best_f1:
            best_f1 = f1
            best_threshold = t
            best_stats = {
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": tn,
                "accuracy": (tp + tn) / len(labels),
            }

    return best_threshold, best_stats


def print_distribution(label, scores):
    arr = np.array(scores)
    print(
        f"  {label:12s}: n={len(arr):4d}  mean={arr.mean():.2f}  std={arr.std():.2f}  "
        f"min={arr.min():.2f}  p25={np.percentile(arr, 25):.2f}  "
        f"median={np.median(arr):.2f}  p75={np.percentile(arr, 75):.2f}  "
        f"max={arr.max():.2f}"
    )


def main():
    parser = argparse.ArgumentParser(description="Calibrate RM threshold on Big-Math-RL-Verified")
    parser.add_argument("--samples_per_domain", type=int, default=100,
                        help="Max samples per domain (default: 100)")
    args = parser.parse_args()

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")
    print(f"Loading RM: {RM_MODEL}")

    tokenizer = AutoTokenizer.from_pretrained(RM_MODEL, cache_dir=f"{HF_CACHE}/hub")
    rm = AutoModelForSequenceClassification.from_pretrained(
        RM_MODEL,
        torch_dtype=torch.bfloat16,
        device_map=device,
        attn_implementation="flash_attention_2",
        num_labels=1,
        cache_dir=f"{HF_CACHE}/hub",
    )
    rm.eval()

    samples = load_bigmath(args.samples_per_domain)

    problems = [s["problem"] for s in samples]
    answers = [s["answer"] for s in samples]
    domains = [s["domain"] for s in samples]

    # --- Build three classes ---

    correct_convs = [
        [{"role": "user", "content": p},
         {"role": "assistant", "content": format_solution(p, a)}]
        for p, a in zip(problems, answers)
    ]

    shuffled_answers = answers[1:] + [answers[0]]
    shuffled_convs = [
        [{"role": "user", "content": p},
         {"role": "assistant", "content": format_solution(p, a)}]
        for p, a in zip(problems, shuffled_answers)
    ]

    perturbed_convs = []
    perturbed_indices = []
    n_skipped = 0
    for i, (p, a) in enumerate(zip(problems, answers)):
        wrong = perturb_answer(a)
        if wrong is None:
            n_skipped += 1
            continue
        perturbed_convs.append(
            [{"role": "user", "content": p},
             {"role": "assistant", "content": format_solution(p, wrong)}]
        )
        perturbed_indices.append(i)
    print(f"  Perturbed class: {len(perturbed_convs)} samples "
          f"({n_skipped} skipped due to non-perturbable answers)")

    # --- Score all three classes ---

    print("\nScoring CORRECT solutions...")
    correct_scores = score_batch(rm, tokenizer, correct_convs, device)

    print("\nScoring SHUFFLED solutions...")
    shuffled_scores = score_batch(rm, tokenizer, shuffled_convs, device)

    print("\nScoring PERTURBED solutions...")
    perturbed_scores = score_batch(rm, tokenizer, perturbed_convs, device)

    # --- Global analysis ---

    print("\n" + "=" * 80)
    print("GLOBAL SCORE DISTRIBUTIONS")
    print("=" * 80)
    for label, scores in [("Correct", correct_scores), ("Shuffled", shuffled_scores), ("Perturbed", perturbed_scores)]:
        print_distribution(label, scores)

    print("\n" + "=" * 80)
    print("GLOBAL THRESHOLD: Correct vs Shuffled")
    print("=" * 80)
    t1, s1 = find_optimal_threshold(correct_scores, shuffled_scores)
    print(f"  Optimal threshold: {t1:.2f}")
    for k, v in s1.items():
        print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")

    # Map perturbed scores back to original indices for per-domain slicing
    perturbed_score_by_idx = {}
    for j, orig_idx in enumerate(perturbed_indices):
        perturbed_score_by_idx[orig_idx] = perturbed_scores[j]

    # For global threshold with perturbed, use only the correct scores
    # at indices that have a corresponding perturbed score
    correct_scores_for_perturbed = [correct_scores[i] for i in perturbed_indices]

    print("\n" + "=" * 80)
    print("GLOBAL THRESHOLD: Correct vs Perturbed")
    print("=" * 80)
    t2, s2 = find_optimal_threshold(correct_scores_for_perturbed, perturbed_scores)
    print(f"  Optimal threshold: {t2:.2f}")
    for k, v in s2.items():
        print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")

    print("\n" + "=" * 80)
    print("GLOBAL THRESHOLD: Correct vs All Incorrect (shuffled + perturbed)")
    print("=" * 80)
    all_incorrect = shuffled_scores + perturbed_scores
    t3, s3 = find_optimal_threshold(correct_scores, all_incorrect)
    print(f"  Optimal threshold: {t3:.2f}")
    for k, v in s3.items():
        print(f"    {k}: {v:.4f}" if isinstance(v, float) else f"    {k}: {v}")

    # --- Per-domain analysis ---

    print("\n" + "=" * 80)
    print("PER-DOMAIN SCORE DISTRIBUTIONS & THRESHOLDS")
    print("=" * 80)

    domain_results = {}
    unique_domains = sorted(set(domains))

    for domain in unique_domains:
        indices = [i for i, d in enumerate(domains) if d == domain]
        if len(indices) < 5:
            continue

        d_correct = [correct_scores[i] for i in indices]
        d_shuffled = [shuffled_scores[i] for i in indices]
        d_perturbed = [perturbed_score_by_idx[i] for i in indices if i in perturbed_score_by_idx]

        print(f"\n  --- {domain} (n={len(indices)}, n_perturbed={len(d_perturbed)}) ---")
        print_distribution("Correct", d_correct)
        print_distribution("Shuffled", d_shuffled)
        if d_perturbed:
            print_distribution("Perturbed", d_perturbed)

        d_incorrect = d_shuffled + d_perturbed
        dt, ds = find_optimal_threshold(d_correct, d_incorrect)
        print(f"  Threshold: {dt:.2f}  F1={ds['f1']:.3f}  Acc={ds['accuracy']:.3f}")

        domain_results[domain] = {
            "n": len(indices),
            "n_perturbable": len(d_perturbed),
            "correct_mean": float(np.mean(d_correct)),
            "correct_std": float(np.std(d_correct)),
            "shuffled_mean": float(np.mean(d_shuffled)),
            "perturbed_mean": float(np.mean(d_perturbed)) if d_perturbed else None,
            "threshold": float(dt),
            "f1": float(ds["f1"]),
            "accuracy": float(ds["accuracy"]),
            "precision": float(ds["precision"]),
            "recall": float(ds["recall"]),
        }

    # --- Save results ---

    output = {
        "rm_model": RM_MODEL,
        "dataset": DATASET_NAME,
        "samples_per_domain": args.samples_per_domain,
        "total_samples": len(samples),
        "seed": SEED,
        "global_distributions": {
            "correct": {"mean": float(np.mean(correct_scores)), "std": float(np.std(correct_scores))},
            "shuffled": {"mean": float(np.mean(shuffled_scores)), "std": float(np.std(shuffled_scores))},
            "perturbed": {"mean": float(np.mean(perturbed_scores)), "std": float(np.std(perturbed_scores))},
        },
        "global_thresholds": {
            "correct_vs_shuffled": {"threshold": float(t1), **{k: float(v) if isinstance(v, float) else v for k, v in s1.items()}},
            "correct_vs_perturbed": {"threshold": float(t2), **{k: float(v) if isinstance(v, float) else v for k, v in s2.items()}},
            "correct_vs_all": {"threshold": float(t3), **{k: float(v) if isinstance(v, float) else v for k, v in s3.items()}},
        },
        "per_domain": domain_results,
        "all_scores": {
            "correct": correct_scores,
            "shuffled": shuffled_scores,
            "perturbed": perturbed_scores,
            "domains": domains,
        },
    }

    out_path = Path(STORAGE_PATH) / "analysis" / "rm_calibration_bigmath.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\nResults saved to: {out_path}")
    print("\n" + "=" * 80)
    print("RECOMMENDATION")
    print("=" * 80)
    print(f"  Global threshold = {t3:.2f}")
    print(f"  Expected accuracy: {s3['accuracy']:.1%}")
    print(f"  Precision: {s3['precision']:.1%}")
    print(f"  Recall: {s3['recall']:.1%}")
    print(f"\n  Per-domain thresholds saved for fine-grained analysis.")
    print(f"  Domains with lowest RM discrimination (hardest for the RM):")
    worst = sorted(domain_results.items(), key=lambda x: x[1]["f1"])[:5]
    for d, stats in worst:
        print(f"    {d}: F1={stats['f1']:.3f}, threshold={stats['threshold']:.2f}, n={stats['n']}")


if __name__ == "__main__":
    main()
