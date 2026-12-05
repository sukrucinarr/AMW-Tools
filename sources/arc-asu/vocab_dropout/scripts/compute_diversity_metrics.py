#!/usr/bin/env python3
"""
Three-tier diversity metrics from generated questions.

Tiers:
  1. Lexical   – n-gram ratios, self-BLEU, compression ratio
  2. Semantic  – topic entropy (keyword classification), mean pairwise
                 cosine distance of sentence embeddings
  3. Functional – Shannon entropy over binned solver difficulty scores,
                  standard deviation of final numeric answers

Usage:
    python scripts/compute_diversity_metrics.py --experiment qwen3b_solver
    python scripts/compute_diversity_metrics.py --experiment qwen3b_solver --iterations 5
"""

import argparse
import json
import math
import os
import re
import zlib
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_questions(experiment: str, iteration: int) -> List[Dict]:
    """Load questions for a specific iteration (all shards)."""
    all_questions = []

    patterns = [
        f"{experiment}_solver_v{iteration}_{{shard}}_results.json",
        f"{experiment}_v{iteration}_{{shard}}_results.json",
        f"{experiment}_v{iteration}_{{shard}}.json",
    ]

    for pattern in patterns:
        for shard in range(10):
            file_path = Path(STORAGE_PATH) / "generated_question" / pattern.format(shard=shard)
            if file_path.exists():
                with open(file_path) as f:
                    all_questions.extend(json.load(f))

    base_name = experiment.replace("_questioner", "")
    for shard in range(10):
        file_path = (
            Path(STORAGE_PATH) / "generated_question"
            / f"{base_name}_solver_v{iteration}_{shard}_results.json"
        )
        if file_path.exists() and experiment not in str(file_path):
            with open(file_path) as f:
                all_questions.extend(json.load(f))

    return all_questions


# ---------------------------------------------------------------------------
# Tokenisation helpers
# ---------------------------------------------------------------------------

def tokenize_simple(text: str) -> List[str]:
    return re.findall(r'\b\w+\b', text.lower())


def compute_ngrams(tokens: List[str], n: int) -> List[Tuple[str, ...]]:
    return [tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


# ---------------------------------------------------------------------------
# Tier 1: Lexical diversity
# ---------------------------------------------------------------------------

def compute_lexical_diversity(question_texts: List[str]) -> Dict[str, float]:
    """N-gram ratios, self-BLEU, and compression ratio."""
    all_unigrams: List[str] = []
    all_bigrams: List[Tuple[str, ...]] = []
    all_trigrams: List[Tuple[str, ...]] = []

    per_question_ngrams: List[List[Tuple[str, ...]]] = []

    for q in question_texts:
        tokens = tokenize_simple(q)
        all_unigrams.extend(tokens)
        bigrams = compute_ngrams(tokens, 2)
        trigrams = compute_ngrams(tokens, 3)
        all_bigrams.extend(bigrams)
        all_trigrams.extend(trigrams)
        per_question_ngrams.append(bigrams)

    # Self-BLEU (avg pairwise BLEU-2 over a sample for tractability)
    self_bleu = _self_bleu_sample(per_question_ngrams, max_pairs=2000)

    # Compression ratio
    combined = "\n".join(question_texts).encode("utf-8")
    compression_ratio = len(zlib.compress(combined, level=6)) / max(1, len(combined))

    return {
        "unigram_ratio": len(set(all_unigrams)) / max(1, len(all_unigrams)),
        "bigram_ratio": len(set(all_bigrams)) / max(1, len(all_bigrams)),
        "trigram_ratio": len(set(all_trigrams)) / max(1, len(all_trigrams)),
        "unique_trigrams": len(set(all_trigrams)),
        "self_bleu": self_bleu,
        "compression_ratio": compression_ratio,
    }


def _self_bleu_sample(
    per_question_ngrams: List[List[Tuple[str, ...]]],
    max_pairs: int = 2000,
) -> float:
    """Approximate self-BLEU via sampling pairs."""
    n = len(per_question_ngrams)
    if n < 2:
        return 0.0

    rng = np.random.RandomState(42)
    num_pairs = min(max_pairs, n * (n - 1) // 2)
    scores = []

    for _ in range(num_pairs):
        i, j = rng.choice(n, size=2, replace=False)
        ref = Counter(per_question_ngrams[i])
        hyp = Counter(per_question_ngrams[j])
        if not hyp:
            scores.append(0.0)
            continue
        overlap = sum((ref & hyp).values())
        scores.append(overlap / max(1, sum(hyp.values())))

    return float(np.mean(scores))


# ---------------------------------------------------------------------------
# Tier 2: Semantic diversity
# ---------------------------------------------------------------------------

TOPIC_KEYWORDS = {
    "money": ["price", "cost", "dollar", "cent", "pay", "earn", "profit",
              "sell", "buy", "store", "shop", "discount", "salary", "wage"],
    "counting": ["total", "many", "number", "count", "sum", "altogether",
                 "remain", "left", "more", "fewer"],
    "geometry": ["area", "perimeter", "length", "width", "height", "circle",
                 "square", "triangle", "rectangle", "radius", "diameter"],
    "rate": ["speed", "rate", "per hour", "per minute", "distance", "time",
             "travel", "mile", "kilometer", "fast", "slow"],
    "ratio": ["ratio", "proportion", "fraction", "percent", "percentage",
              "share", "divide", "split", "equally"],
    "food": ["apple", "cookie", "cake", "bread", "pizza", "candy", "fruit",
             "bake", "recipe", "ingredient"],
    "school": ["student", "class", "teacher", "school", "grade", "test",
               "exam", "homework", "book", "read"],
    "nature": ["tree", "flower", "garden", "farm", "field", "animal",
               "bird", "fish", "plant", "seed"],
}


def classify_topic(text: str) -> str:
    """Assign a topic to a question via keyword matching."""
    text_lower = text.lower()
    topic_scores: Dict[str, int] = {}
    for topic, keywords in TOPIC_KEYWORDS.items():
        topic_scores[topic] = sum(1 for kw in keywords if kw in text_lower)

    best = max(topic_scores, key=topic_scores.get)  # type: ignore[arg-type]
    if topic_scores[best] == 0:
        return "other"
    return best


def compute_semantic_diversity(question_texts: List[str]) -> Dict[str, float]:
    """Topic entropy and (optionally) embedding cosine distance."""
    topics = [classify_topic(q) for q in question_texts]
    topic_counts = Counter(topics)
    total = sum(topic_counts.values())
    probs = [c / total for c in topic_counts.values()]
    topic_entropy = -sum(p * math.log2(p) for p in probs if p > 0)

    result: Dict[str, float] = {
        "topic_entropy": topic_entropy,
        "num_topics": float(len(topic_counts)),
        "topic_distribution": dict(topic_counts),  # type: ignore[dict-item]
    }

    # Embedding-based cosine distance (optional, requires sentence-transformers)
    try:
        cosine_dist = _embedding_cosine_distance(question_texts)
        result["mean_cosine_distance"] = cosine_dist
    except ImportError:
        result["mean_cosine_distance"] = -1.0

    return result


def _embedding_cosine_distance(
    texts: List[str],
    max_samples: int = 500,
) -> float:
    """Mean pairwise cosine distance via sentence-transformers."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer("all-MiniLM-L6-v2")

    if len(texts) > max_samples:
        rng = np.random.RandomState(42)
        indices = rng.choice(len(texts), max_samples, replace=False)
        texts = [texts[i] for i in indices]

    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    sim_matrix = embeddings @ embeddings.T
    n = len(embeddings)
    upper_tri = sim_matrix[np.triu_indices(n, k=1)]
    return float(1.0 - np.mean(upper_tri))


# ---------------------------------------------------------------------------
# Tier 3: Functional diversity
# ---------------------------------------------------------------------------

def compute_functional_diversity(questions: List[Dict]) -> Dict[str, float]:
    """
    Entropy over binned solver difficulty + std-dev of final answers.

    Solver difficulty is approximated by the 'score' field (self-consistency
    score from solver evaluation). Final answers are extracted from the
    'answer' field.
    """
    # Difficulty scores
    difficulty_scores = []
    for q in questions:
        score = q.get("score")
        if score is not None and isinstance(score, (int, float)) and score >= 0:
            difficulty_scores.append(float(score))

    difficulty_entropy = 0.0
    if difficulty_scores:
        NUM_BINS = 10
        bins = np.linspace(0, 1, NUM_BINS + 1)
        counts, _ = np.histogram(difficulty_scores, bins=bins)
        total = counts.sum()
        if total > 0:
            probs = counts / total
            difficulty_entropy = -sum(
                p * math.log2(p) for p in probs if p > 0
            )

    # Answer value spread
    numeric_answers = []
    for q in questions:
        ans = q.get("answer")
        if ans is not None:
            try:
                numeric_answers.append(float(str(ans).replace(",", "")))
            except (ValueError, TypeError):
                pass

    answer_std = float(np.std(numeric_answers)) if numeric_answers else 0.0
    answer_range = (
        float(max(numeric_answers) - min(numeric_answers))
        if numeric_answers else 0.0
    )

    return {
        "difficulty_entropy": difficulty_entropy,
        "num_scored": len(difficulty_scores),
        "mean_difficulty": float(np.mean(difficulty_scores)) if difficulty_scores else 0.0,
        "answer_std": answer_std,
        "answer_range": answer_range,
        "num_numeric_answers": len(numeric_answers),
    }


# ---------------------------------------------------------------------------
# Per-iteration analysis
# ---------------------------------------------------------------------------

def analyze_iteration(experiment: str, iteration: int) -> Optional[Dict]:
    """Compute all three tiers of diversity metrics for one iteration."""
    questions = load_questions(experiment, iteration)
    if not questions:
        return None

    question_texts = [q.get("question", "") for q in questions if q.get("question")]
    if not question_texts:
        return None

    lexical = compute_lexical_diversity(question_texts)
    semantic = compute_semantic_diversity(question_texts)
    functional = compute_functional_diversity(questions)

    return {
        "iteration": iteration,
        "num_questions": len(questions),
        "num_valid_questions": len(question_texts),
        "lexical": lexical,
        "semantic": semantic,
        "functional": functional,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Compute three-tier diversity metrics")
    parser.add_argument("--experiment", type=str, required=True,
                        help="Experiment name (e.g., qwen3b_solver)")
    parser.add_argument("--iterations", type=int, default=10,
                        help="Maximum iterations to analyze")
    parser.add_argument("--output", type=str, default=None,
                        help="Output JSON path (default: artifacts/analysis/)")
    args = parser.parse_args()

    results = []
    baseline = None

    for i in range(1, args.iterations + 1):
        metrics = analyze_iteration(args.experiment, i)
        if metrics is None:
            print(f"Iteration {i}: No data found")
            continue

        if baseline is None:
            baseline = metrics.copy()

        # Normalised trigram count for quick comparison
        base_tri = baseline["lexical"]["unique_trigrams"]
        cur_tri = metrics["lexical"]["unique_trigrams"]
        metrics["unique_trigrams_norm"] = cur_tri / max(1, base_tri)

        results.append(metrics)

        lex = metrics["lexical"]
        sem = metrics["semantic"]
        fun = metrics["functional"]
        print(
            f"Iter {i}: {metrics['num_valid_questions']} questions | "
            f"Lex: trigrams={lex['unique_trigrams']}, "
            f"self-BLEU={lex['self_bleu']:.3f}, "
            f"compress={lex['compression_ratio']:.3f} | "
            f"Sem: entropy={sem['topic_entropy']:.2f}, "
            f"topics={int(sem['num_topics'])} | "
            f"Fun: diff_ent={fun['difficulty_entropy']:.2f}, "
            f"ans_std={fun['answer_std']:.1f}"
        )

    if args.output:
        output_path = Path(args.output)
    else:
        output_path = (
            Path(STORAGE_PATH) / "analysis" / args.experiment / "diversity_metrics.json"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, default=str)

    print(f"\nResults saved to: {output_path}")

    if len(results) >= 2:
        first, last = results[0], results[-1]
        print("\n" + "=" * 70)
        print("SUMMARY (for paper)")
        print("=" * 70)
        print(f"  Lexical:    trigrams {first['lexical']['unique_trigrams']} -> "
              f"{last['lexical']['unique_trigrams']} "
              f"({last.get('unique_trigrams_norm', 0):.1%}), "
              f"self-BLEU {first['lexical']['self_bleu']:.3f} -> "
              f"{last['lexical']['self_bleu']:.3f}")
        print(f"  Semantic:   topic entropy {first['semantic']['topic_entropy']:.2f} -> "
              f"{last['semantic']['topic_entropy']:.2f}")
        print(f"  Functional: difficulty entropy {first['functional']['difficulty_entropy']:.2f} -> "
              f"{last['functional']['difficulty_entropy']:.2f}, "
              f"answer std {first['functional']['answer_std']:.1f} -> "
              f"{last['functional']['answer_std']:.1f}")


if __name__ == "__main__":
    main()
