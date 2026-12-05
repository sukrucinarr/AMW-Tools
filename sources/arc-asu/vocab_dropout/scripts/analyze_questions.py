#!/usr/bin/env python3
"""
Analyze generated questions across co-evolution iterations.

Usage:
    python scripts/analyze_questions.py --experiment qwen3b_solver
    python scripts/analyze_questions.py --experiment qwen3b_topk_0.5_solver --iterations 3
    python scripts/analyze_questions.py --experiment qwen3b_solver --tokenizer Qwen/Qwen2.5-3B-Instruct
"""

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from transformers import AutoTokenizer

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")

# Global tokenizer (loaded once)
_tokenizer = None


def parse_vocab_constraint(experiment: str) -> Tuple[str, float]:
    """Parse vocab constraint method and ratio from experiment name.
    
    Examples:
        qwen3b_solver -> (none, 1.0)
        qwen3b_topk_0.5_solver -> (topk, 0.5)
        qwen3b_random_0.7_solver -> (random, 0.7)
        qwen3b_adaptive_solver -> (adaptive, 0.5)  # default ratio
    """
    # Check for topk pattern: _topk_0.5_
    topk_match = re.search(r'_topk_(\d+\.?\d*)_', experiment)
    if topk_match:
        return 'topk', float(topk_match.group(1))
    
    # Check for random pattern: _random_0.5_
    random_match = re.search(r'_random_(\d+\.?\d*)_', experiment)
    if random_match:
        return 'random', float(random_match.group(1))
    
    # Check for adaptive pattern
    if '_adaptive_' in experiment:
        return 'adaptive', 0.5  # Use middle value as approximation
    
    # No constraint
    return 'none', 1.0


def get_allowed_vocab_size(tokenizer, method: str, ratio: float) -> int:
    """Get the allowed vocabulary size based on constraint method and ratio."""
    full_vocab = len(tokenizer)
    if method == 'none':
        return full_vocab
    elif method in ('topk', 'random', 'adaptive'):
        return int(full_vocab * ratio)
    return full_vocab


def get_tokenizer(model_name: str = "Qwen/Qwen2.5-3B-Instruct"):
    """Load tokenizer once and cache it."""
    global _tokenizer
    if _tokenizer is None:
        print(f"Loading tokenizer: {model_name}")
        _tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
    return _tokenizer


@dataclass
class IterationStats:
    """Statistics for a single iteration."""
    iteration: int
    num_questions: int
    avg_score: float
    easy_pct: float  # score >= 0.8
    medium_pct: float  # 0.2 <= score < 0.8
    hard_pct: float  # score < 0.2
    unique_tokens: int  # unique token IDs used
    total_tokens: int
    type_token_ratio: float  # unique/total tokens
    unique_trigrams: int  # unique 3-token sequences
    avg_question_length: int  # in tokens
    topics: Dict[str, float]  # topic -> percentage
    allowed_vocab_size: int  # vocab size based on constraint
    vocab_utilization: float  # unique_tokens / allowed_vocab_size


@dataclass  
class AnalysisResults:
    """Complete analysis results."""
    experiment: str
    iterations: List[IterationStats]
    topic_trend: Dict[str, List[float]]  # topic -> [pct_v1, pct_v2, ...]
    diversity_trend: Dict[str, List[float]]  # metric -> [v1, v2, ...]
    common_patterns: Dict[int, List[Tuple[str, int]]]  # iter -> [(pattern, count), ...]
    novel_questions: Dict[int, List[Dict]]  # iter -> [question_dicts]


def load_questions(experiment: str, iteration: int) -> Optional[List[Dict]]:
    """Load questions for a specific iteration (all shards)."""
    all_questions = []
    
    # Try loading all available shards (0, 1, 2, ...)
    for shard in range(10):  # Support up to 10 shards
        file_path = Path(STORAGE_PATH) / "generated_question" / f"{experiment}_v{iteration}_{shard}_results.json"
        if file_path.exists():
            with open(file_path) as f:
                all_questions.extend(json.load(f))
    
    if not all_questions:
        return None
    return all_questions


def detect_topics(question: str) -> List[str]:
    """Detect mathematical topics in a question."""
    q = question.lower()
    topics = []
    
    topic_keywords = {
        'geometry': ['triangle', 'circle', 'polygon', 'angle', 'perpendicular', 
                    'parallel', 'quadrilateral', 'rectangle', 'square', 'hexagon',
                    'pentagon', 'inscribed', 'circumscribed', 'incircle', 'circumcircle',
                    'tangent', 'chord', 'diameter', 'radius', 'altitude', 'median',
                    'bisector', 'centroid', 'orthocenter', 'circumcenter'],
        'number_theory': ['divisible', 'prime', 'factor', 'gcd', 'lcm', 'modulo',
                         'remainder', 'integer', 'digit', 'sum of digits', 'coprime',
                         'congruent', 'mod ', 'divides'],
        'algebra': ['polynomial', 'equation', 'root', 'coefficient', 'quadratic',
                   'variable', 'solve for', 'expression', 'simplify', 'factor'],
        'combinatorics': ['how many', 'number of ways', 'permutation', 'combination',
                         'choose', 'arrange', 'probability', 'count', 'subset'],
        'sequences': ['sequence', 'series', 'sum of', 'arithmetic', 'geometric',
                     'fibonacci', 'recurrence', 'term', 'nth'],
    }
    
    for topic, keywords in topic_keywords.items():
        if any(kw in q for kw in keywords):
            topics.append(topic)
    
    return topics if topics else ['other']


def get_token_ngrams(token_ids: List[int], n: int = 3) -> set:
    """Extract n-grams from token IDs."""
    if len(token_ids) < n:
        return set()
    return set(tuple(token_ids[i:i+n]) for i in range(len(token_ids) - n + 1))


def compute_iteration_stats(questions: List[Dict], iteration: int, allowed_vocab_size: int) -> IterationStats:
    """Compute statistics for one iteration using tokenizer."""
    tokenizer = get_tokenizer()
    scores = [q['score'] for q in questions]
    
    # Score distribution
    easy = sum(1 for s in scores if s >= 0.8) / len(scores) * 100
    medium = sum(1 for s in scores if 0.2 <= s < 0.8) / len(scores) * 100
    hard = sum(1 for s in scores if s < 0.2) / len(scores) * 100
    
    # Tokenize all questions
    all_token_ids = []
    question_lengths = []
    for q in questions:
        tokens = tokenizer.encode(q['question'], add_special_tokens=False)
        all_token_ids.extend(tokens)
        question_lengths.append(len(tokens))
    
    # Token-level diversity
    unique_tokens = len(set(all_token_ids))
    total_tokens = len(all_token_ids)
    ttr = unique_tokens / total_tokens if total_tokens > 0 else 0
    trigrams = get_token_ngrams(all_token_ids, 3)
    
    # Vocab utilization: what fraction of allowed vocab is actually used
    vocab_util = unique_tokens / allowed_vocab_size if allowed_vocab_size > 0 else 0
    
    # Average question length in tokens
    avg_len = int(np.mean(question_lengths))
    
    # Topics (still use text-based detection)
    topic_counts = Counter()
    for q in questions:
        for t in detect_topics(q['question']):
            topic_counts[t] += 1
    topics = {t: count / len(questions) * 100 for t, count in topic_counts.items()}
    
    return IterationStats(
        iteration=iteration,
        num_questions=len(questions),
        avg_score=float(np.mean(scores)),
        easy_pct=easy,
        medium_pct=medium,
        hard_pct=hard,
        unique_tokens=unique_tokens,
        total_tokens=total_tokens,
        type_token_ratio=ttr,
        unique_trigrams=len(trigrams),
        avg_question_length=avg_len,
        topics=topics,
        allowed_vocab_size=allowed_vocab_size,
        vocab_utilization=vocab_util
    )


def find_novel_questions(current: List[Dict], previous: List[Dict], top_k: int = 5) -> List[Dict]:
    """Find questions most different from previous iteration using token trigrams."""
    tokenizer = get_tokenizer()
    
    if not previous:
        return current[:top_k]
    
    # Build previous trigram set (token-based)
    prev_trigrams = set()
    for q in previous:
        tokens = tokenizer.encode(q['question'], add_special_tokens=False)
        prev_trigrams.update(get_token_ngrams(tokens))
    
    # Score current questions by novelty (fewer overlapping trigrams = more novel)
    novelty_scores = []
    for q in current:
        tokens = tokenizer.encode(q['question'], add_special_tokens=False)
        q_trigrams = get_token_ngrams(tokens)
        if not q_trigrams:
            continue
        overlap = len(q_trigrams & prev_trigrams) / len(q_trigrams)
        novelty = 1 - overlap
        novelty_scores.append((novelty, q))
    
    novelty_scores.sort(reverse=True, key=lambda x: x[0])
    return [
        {**q, 'novelty_score': round(score, 3)} 
        for score, q in novelty_scores[:top_k]
    ]


def get_common_patterns(questions: List[Dict], top_k: int = 10) -> List[Tuple[str, int]]:
    """Extract most common opening phrases."""
    openings = Counter()
    for q in questions:
        first_words = ' '.join(q['question'].split()[:6])
        openings[first_words] += 1
    return openings.most_common(top_k)


def analyze_experiment(experiment: str, max_iterations: int = 10) -> AnalysisResults:
    """Run full analysis on an experiment."""
    tokenizer = get_tokenizer()
    
    # Parse vocab constraint from experiment name
    method, ratio = parse_vocab_constraint(experiment)
    allowed_vocab_size = get_allowed_vocab_size(tokenizer, method, ratio)
    print(f"Vocab constraint: method={method}, ratio={ratio}, allowed_size={allowed_vocab_size}")
    
    iterations = []
    all_questions = {}
    
    # Load all available iterations
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        all_questions[i] = questions
        stats = compute_iteration_stats(questions, i, allowed_vocab_size)
        iterations.append(stats)
    
    if not iterations:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    # Compute trends
    all_topics = set()
    for stats in iterations:
        all_topics.update(stats.topics.keys())
    
    topic_trend = {t: [] for t in all_topics}
    for stats in iterations:
        for t in all_topics:
            topic_trend[t].append(stats.topics.get(t, 0))
    
    diversity_trend = {
        'unique_tokens': [s.unique_tokens for s in iterations],
        'type_token_ratio': [s.type_token_ratio for s in iterations],
        'unique_trigrams': [s.unique_trigrams for s in iterations],
        'avg_score': [s.avg_score for s in iterations],
        'hard_pct': [s.hard_pct for s in iterations],
        'vocab_utilization': [s.vocab_utilization for s in iterations],
    }
    
    # Common patterns per iteration
    common_patterns = {}
    for i, questions in all_questions.items():
        common_patterns[i] = get_common_patterns(questions)
    
    # Novel questions per iteration
    novel_questions = {}
    prev_questions = None
    for i, questions in all_questions.items():
        novel_questions[i] = find_novel_questions(questions, prev_questions)
        prev_questions = questions
    
    return AnalysisResults(
        experiment=experiment,
        iterations=iterations,
        topic_trend=topic_trend,
        diversity_trend=diversity_trend,
        common_patterns=common_patterns,
        novel_questions=novel_questions
    )


def plot_results(results: AnalysisResults, output_dir: Path):
    """Generate visualization plots."""
    output_dir.mkdir(parents=True, exist_ok=True)
    iters = [s.iteration for s in results.iterations]
    
    # Style
    plt.style.use('seaborn-v0_8-whitegrid')
    colors = plt.cm.Set2(np.linspace(0, 1, 8))
    
    # 1. Topic distribution over iterations
    fig, ax = plt.subplots(figsize=(12, 6))
    bottom = np.zeros(len(iters))
    for idx, (topic, values) in enumerate(sorted(results.topic_trend.items())):
        ax.bar(iters, values, bottom=bottom, label=topic, color=colors[idx % len(colors)])
        bottom += np.array(values)
    ax.set_xlabel('Iteration', fontsize=12)
    ax.set_ylabel('Percentage', fontsize=12)
    ax.set_title(f'Topic Distribution: {results.experiment}', fontsize=14, fontweight='bold')
    ax.legend(loc='upper right', bbox_to_anchor=(1.15, 1))
    ax.set_xticks(iters)
    plt.tight_layout()
    plt.savefig(output_dir / 'topic_distribution.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # 2. Diversity metrics
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    
    # Unique tokens
    ax = axes[0, 0]
    ax.plot(iters, results.diversity_trend['unique_tokens'], 'o-', color=colors[0], linewidth=2, markersize=8)
    ax.set_title('Unique Tokens Used', fontsize=12, fontweight='bold')
    ax.set_xlabel('Iteration')
    ax.set_ylabel('Unique Token IDs')
    ax.set_xticks(iters)
    
    # Type-token ratio
    ax = axes[0, 1]
    ax.plot(iters, results.diversity_trend['type_token_ratio'], 'o-', color=colors[1], linewidth=2, markersize=8)
    ax.set_title('Type-Token Ratio (Token Diversity)', fontsize=12, fontweight='bold')
    ax.set_xlabel('Iteration')
    ax.set_ylabel('Unique / Total Tokens')
    ax.set_xticks(iters)
    
    # Unique trigrams
    ax = axes[1, 0]
    ax.plot(iters, results.diversity_trend['unique_trigrams'], 'o-', color=colors[2], linewidth=2, markersize=8)
    ax.set_title('Unique Trigrams', fontsize=12, fontweight='bold')
    ax.set_xlabel('Iteration')
    ax.set_ylabel('Count')
    ax.set_xticks(iters)
    
    # Difficulty trend
    ax = axes[1, 1]
    ax.plot(iters, results.diversity_trend['avg_score'], 'o-', color=colors[3], linewidth=2, markersize=8, label='Avg Score')
    ax.plot(iters, [h/100 for h in results.diversity_trend['hard_pct']], 's--', color=colors[4], linewidth=2, markersize=8, label='Hard %')
    ax.set_title('Difficulty Trend', fontsize=12, fontweight='bold')
    ax.set_xlabel('Iteration')
    ax.set_ylabel('Score / Percentage')
    ax.legend()
    ax.set_xticks(iters)
    
    plt.suptitle(f'Diversity Analysis: {results.experiment}', fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(output_dir / 'diversity_metrics.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # 3. Summary table
    fig, ax = plt.subplots(figsize=(14, len(results.iterations) * 0.8 + 2))
    ax.axis('off')
    
    headers = ['Iter', 'Questions', 'Avg Score', 'Easy%', 'Hard%', 'Unique Tokens', 'TTR', 'Top Topic']
    rows = []
    for s in results.iterations:
        top_topic = max(s.topics.items(), key=lambda x: x[1])[0] if s.topics else 'N/A'
        rows.append([
            s.iteration,
            s.num_questions,
            f'{s.avg_score:.3f}',
            f'{s.easy_pct:.1f}',
            f'{s.hard_pct:.1f}',
            s.unique_tokens,
            f'{s.type_token_ratio:.4f}',
            top_topic
        ])
    
    table = ax.table(
        cellText=rows,
        colLabels=headers,
        cellLoc='center',
        loc='center',
        colColours=['#4CAF50'] * len(headers)
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1.2, 1.5)
    
    # Style header
    for i in range(len(headers)):
        table[(0, i)].set_text_props(color='white', fontweight='bold')
    
    plt.title(f'Summary: {results.experiment}', fontsize=14, fontweight='bold', pad=20)
    plt.savefig(output_dir / 'summary_table.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    print(f"Plots saved to: {output_dir}")


def print_report(results: AnalysisResults):
    """Print a text report to console."""
    print("\n" + "=" * 70)
    print(f"ANALYSIS REPORT: {results.experiment}")
    print("=" * 70)
    
    print(f"\nIterations analyzed: {len(results.iterations)}")
    
    # Summary table
    print("\n" + "-" * 70)
    print(f"{'Iter':<6}{'Qs':<8}{'Avg Score':<12}{'Easy%':<8}{'Hard%':<8}{'Tokens':<8}{'TTR':<8}")
    print("-" * 70)
    for s in results.iterations:
        print(f"{s.iteration:<6}{s.num_questions:<8}{s.avg_score:<12.3f}{s.easy_pct:<8.1f}{s.hard_pct:<8.1f}{s.unique_tokens:<8}{s.type_token_ratio:<8.4f}")
    
    # Topic trends
    print("\n" + "-" * 70)
    print("TOPIC TRENDS (% of questions)")
    print("-" * 70)
    for topic, values in sorted(results.topic_trend.items(), key=lambda x: -max(x[1])):
        trend = " → ".join(f"{v:.0f}%" for v in values)
        change = values[-1] - values[0] if len(values) > 1 else 0
        arrow = "📈" if change > 5 else "📉" if change < -5 else "➡️"
        print(f"  {topic:<15}: {trend} {arrow}")
    
    # Diversity summary per iteration
    print("\n" + "-" * 80)
    print("DIVERSITY METRICS (Token-based)")
    print("-" * 80)
    print(f"{'Iter':<6}{'Unique Tokens':<14}{'TTR':<10}{'Trigrams':<12}{'Vocab Util':<12}{'Δ Tokens':<10}")
    print("-" * 80)
    
    for i, s in enumerate(results.iterations):
        if i == 0:
            delta = "—"
        else:
            prev = results.iterations[i-1].unique_tokens
            delta = f"{(s.unique_tokens / prev - 1) * 100:+.1f}%"
        vocab_util_pct = f"{s.vocab_utilization * 100:.2f}%"
        print(f"{s.iteration:<6}{s.unique_tokens:<14}{s.type_token_ratio:<10.4f}{s.unique_trigrams:<12}{vocab_util_pct:<12}{delta:<10}")
    
    # Overall change
    token_change = (results.diversity_trend['unique_tokens'][-1] / results.diversity_trend['unique_tokens'][0] - 1) * 100
    ttr_change = (results.diversity_trend['type_token_ratio'][-1] / results.diversity_trend['type_token_ratio'][0] - 1) * 100
    trigram_change = (results.diversity_trend['unique_trigrams'][-1] / results.diversity_trend['unique_trigrams'][0] - 1) * 100
    vocab_util_change = (results.diversity_trend['vocab_utilization'][-1] / results.diversity_trend['vocab_utilization'][0] - 1) * 100
    print("-" * 80)
    print(f"Overall: Tokens {token_change:+.1f}% | TTR {ttr_change:+.1f}% | Trigrams {trigram_change:+.1f}% | Vocab Util {vocab_util_change:+.1f}%")
    
    # Mode collapse warning
    if token_change < -30 or any(v > 90 for v in results.topic_trend.get('geometry', [])):
        print("\n⚠️  WARNING: Potential mode collapse detected!")
        print("    - Consider using vocabulary constraints to increase diversity")
    
    # Novel questions
    print("\n" + "-" * 70)
    print("SAMPLE NOVEL QUESTIONS (last iteration)")
    print("-" * 70)
    last_iter = max(results.novel_questions.keys())
    for i, q in enumerate(results.novel_questions[last_iter][:3], 1):
        question_preview = q['question'][:150] + "..." if len(q['question']) > 150 else q['question']
        print(f"\n  {i}. [novelty={q.get('novelty_score', 'N/A')}] {question_preview}")
        answer = q.get('ground_truth') or q.get('answer', 'N/A')
        print(f"     Answer: {answer}, Score: {q['score']:.2f}")


def main():
    parser = argparse.ArgumentParser(description="Analyze generated questions across iterations")
    parser.add_argument("--experiment", type=str, required=True,
                       help="Experiment name (e.g., qwen3b_solver)")
    parser.add_argument("--iterations", type=int, default=10,
                       help="Maximum iterations to analyze (default: 10)")
    parser.add_argument("--tokenizer", type=str, default="Qwen/Qwen2.5-3B-Instruct",
                       help="Tokenizer to use for analysis (default: Qwen/Qwen2.5-3B-Instruct)")
    parser.add_argument("--output", type=str, default=None,
                       help="Output JSON file for results")
    parser.add_argument("--plots", type=str, default=None,
                       help="Directory for plots (default: artifacts/analysis/<experiment>)")
    parser.add_argument("--no-plots", action="store_true",
                       help="Skip generating plots")
    args = parser.parse_args()
    
    print(f"Analyzing experiment: {args.experiment}")
    
    # Initialize tokenizer
    global _tokenizer
    _tokenizer = AutoTokenizer.from_pretrained(args.tokenizer, trust_remote_code=True)
    print(f"Using tokenizer: {args.tokenizer} (vocab size: {len(_tokenizer)})")
    
    # Run analysis
    results = analyze_experiment(args.experiment, args.iterations)
    
    # Print report
    print_report(results)
    
    # Generate plots
    if not args.no_plots:
        plots_dir = Path(args.plots) if args.plots else Path(STORAGE_PATH) / "analysis" / args.experiment
        plot_results(results, plots_dir)
    
    # Save JSON results
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = Path(STORAGE_PATH) / "analysis" / args.experiment / "analysis_results.json"
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Convert to serializable format
    output_data = {
        'experiment': results.experiment,
        'iterations': [asdict(s) for s in results.iterations],
        'topic_trend': results.topic_trend,
        'diversity_trend': results.diversity_trend,
        'common_patterns': {str(k): v for k, v in results.common_patterns.items()},
        'novel_questions': {str(k): v for k, v in results.novel_questions.items()},
    }
    
    with open(output_path, 'w') as f:
        json.dump(output_data, f, indent=2)
    
    print(f"\nResults saved to: {output_path}")


if __name__ == "__main__":
    main()

