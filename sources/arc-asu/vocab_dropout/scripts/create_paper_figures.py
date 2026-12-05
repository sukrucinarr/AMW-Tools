#!/usr/bin/env python3
"""
Create publication-quality figures showing mode collapse in R-Zero.

This script generates several complementary visualizations:
1. Similarity heatmap showing increasing question similarity
2. Cross-iteration similarity matrix
3. Question diversity trajectory (complement to existing plots)
4. Sample question examples showing collapse
"""

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.gridspec import GridSpec
import seaborn as sns
from sklearn.metrics.pairwise import cosine_similarity
from collections import Counter

# Try to import sentence-transformers
try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False
    print("Warning: sentence-transformers not available. Using TF-IDF embeddings instead.")

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")

# Publication-quality style
plt.style.use('seaborn-v0_8-whitegrid')
sns.set_palette("husl")
PUBLICATION_DPI = 300
FONT_SIZE = 11
TITLE_SIZE = 12


def load_questions(experiment: str, iteration: int) -> Optional[List[Dict]]:
    """Load questions for a specific iteration."""
    all_questions = []
    for shard in range(10):
        file_path = Path(STORAGE_PATH) / "generated_question" / f"{experiment}_v{iteration}_{shard}_results.json"
        if file_path.exists():
            with open(file_path) as f:
                all_questions.extend(json.load(f))
    return all_questions if all_questions else None


def get_embeddings(questions: List[str], device: Optional[str] = None) -> np.ndarray:
    """Get semantic embeddings."""
    if HAS_SENTENCE_TRANSFORMERS:
        if device is None:
            import torch
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        model = SentenceTransformer('all-MiniLM-L6-v2', device=device)
        return np.array(model.encode(questions, show_progress_bar=False, batch_size=64))
    else:
        from sklearn.feature_extraction.text import TfidfVectorizer
        vectorizer = TfidfVectorizer(max_features=500, stop_words='english', ngram_range=(1, 2))
        return vectorizer.fit_transform(questions).toarray()


def plot_similarity_heatmap(
    experiment: str,
    max_iterations: int = 5,
    sample_size: int = 100,
    output_dir: Path = None
):
    """
    Create similarity heatmaps for each iteration showing pairwise question similarity.
    Shows how questions become more similar over time.
    """
    print("Creating similarity heatmaps...")
    
    # Load and sample questions
    all_questions = {}
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        if len(questions) > sample_size:
            import random
            random.seed(42)
            questions = random.sample(questions, sample_size)
        all_questions[i] = questions
    
    if not all_questions:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    # Get embeddings
    embeddings_by_iter = {}
    for iteration, questions in all_questions.items():
        texts = [q['question'] for q in questions]
        print(f"  Computing embeddings for iteration {iteration}...")
        embeddings_by_iter[iteration] = get_embeddings(texts)
    
    # Create figure with subplots
    n_iters = len(embeddings_by_iter)
    fig, axes = plt.subplots(1, n_iters, figsize=(4 * n_iters, 4))
    if n_iters == 1:
        axes = [axes]
    
    for idx, (iteration, embeddings) in enumerate(sorted(embeddings_by_iter.items())):
        # Compute similarity matrix
        sim_matrix = cosine_similarity(embeddings)
        
        # Plot heatmap
        im = axes[idx].imshow(sim_matrix, cmap='YlOrRd', vmin=0, vmax=1, aspect='auto')
        axes[idx].set_title(f'Iteration {iteration}\nAvg Similarity: {sim_matrix.mean():.3f}',
                           fontsize=TITLE_SIZE, fontweight='bold')
        axes[idx].set_xlabel('Question Index', fontsize=FONT_SIZE)
        if idx == 0:
            axes[idx].set_ylabel('Question Index', fontsize=FONT_SIZE)
        
        # Add colorbar
        cbar = plt.colorbar(im, ax=axes[idx], fraction=0.046, pad=0.04)
        cbar.set_label('Cosine Similarity', fontsize=9)
    
    plt.suptitle(f'Question Similarity Heatmaps: {experiment}', 
                 fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    
    output_file = output_dir / 'similarity_heatmaps.png'
    plt.savefig(output_file, dpi=PUBLICATION_DPI, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {output_file}")


def plot_cross_iteration_similarity(
    experiment: str,
    max_iterations: int = 5,
    sample_size: int = 50,
    output_dir: Path = None
):
    """
    Create a matrix showing average similarity between questions from different iterations.
    Shows that later iterations are more similar to each other than to early iterations.
    """
    print("Creating cross-iteration similarity matrix...")
    
    # Load and sample questions
    all_questions = {}
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        if len(questions) > sample_size:
            import random
            random.seed(42)
            questions = random.sample(questions, sample_size)
        all_questions[i] = questions
    
    if not all_questions:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    # Get embeddings for each iteration
    embeddings_by_iter = {}
    for iteration, questions in all_questions.items():
        texts = [q['question'] for q in questions]
        print(f"  Computing embeddings for iteration {iteration}...")
        embeddings_by_iter[iteration] = get_embeddings(texts)
    
    # Compute cross-iteration similarity matrix
    iterations = sorted(embeddings_by_iter.keys())
    n = len(iterations)
    cross_sim = np.zeros((n, n))
    
    for i, iter_i in enumerate(iterations):
        for j, iter_j in enumerate(iterations):
            emb_i = embeddings_by_iter[iter_i]
            emb_j = embeddings_by_iter[iter_j]
            # Average pairwise similarity between iterations
            sim_matrix = cosine_similarity(emb_i, emb_j)
            cross_sim[i, j] = sim_matrix.mean()
    
    # Plot
    fig, ax = plt.subplots(figsize=(6, 5))
    im = ax.imshow(cross_sim, cmap='YlOrRd', vmin=0, vmax=1, aspect='auto')
    
    # Set labels
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    ax.set_xticklabels([f'Iter {i}' for i in iterations], fontsize=FONT_SIZE)
    ax.set_yticklabels([f'Iter {i}' for i in iterations], fontsize=FONT_SIZE)
    ax.set_xlabel('Iteration', fontsize=FONT_SIZE)
    ax.set_ylabel('Iteration', fontsize=FONT_SIZE)
    ax.set_title(f'Cross-Iteration Question Similarity: {experiment}',
                 fontsize=TITLE_SIZE, fontweight='bold')
    
    # Add text annotations
    for i in range(n):
        for j in range(n):
            text = ax.text(j, i, f'{cross_sim[i, j]:.2f}',
                          ha="center", va="center", color="black" if cross_sim[i, j] < 0.5 else "white",
                          fontsize=9, fontweight='bold')
    
    # Colorbar
    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label('Average Cosine Similarity', fontsize=10)
    
    plt.tight_layout()
    output_file = output_dir / 'cross_iteration_similarity.png'
    plt.savefig(output_file, dpi=PUBLICATION_DPI, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {output_file}")


def plot_diversity_trajectory(
    experiment: str,
    max_iterations: int = 5,
    sample_size: int = 200,
    output_dir: Path = None
):
    """
    Create a clean trajectory plot showing diversity metrics over iterations.
    Publication-quality version of the diversity metrics plot.
    """
    print("Creating diversity trajectory plot...")
    
    # Load questions
    all_questions = {}
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        if len(questions) > sample_size:
            import random
            random.seed(42)
            questions = random.sample(questions, sample_size)
        all_questions[i] = questions
    
    if not all_questions:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    # Get embeddings and compute metrics
    iterations = sorted(all_questions.keys())
    similarities = []
    variances = []
    
    for iteration in iterations:
        questions = all_questions[iteration]
        texts = [q['question'] for q in questions]
        embeddings = get_embeddings(texts)
        
        # Average pairwise similarity
        sim_matrix = cosine_similarity(embeddings)
        np.fill_diagonal(sim_matrix, np.nan)
        similarities.append(np.nanmean(sim_matrix))
        
        # Embedding variance
        variances.append(np.var(embeddings, axis=0).mean())
    
    # Normalize variances to [0, 1] for comparison
    var_norm = np.array(variances)
    var_norm = (var_norm - var_norm.min()) / (var_norm.max() - var_norm.min() + 1e-8)
    
    # Create publication-quality plot
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4))
    
    # Plot 1: Similarity (should increase)
    ax1.plot(iterations, similarities, 'o-', linewidth=2.5, markersize=8,
             color='#e74c3c', markerfacecolor='white', markeredgewidth=2)
    ax1.set_xlabel('Iteration', fontsize=FONT_SIZE)
    ax1.set_ylabel('Average Pairwise Similarity', fontsize=FONT_SIZE)
    ax1.set_title('Question Similarity Over Time', fontsize=TITLE_SIZE, fontweight='bold')
    ax1.grid(True, alpha=0.3, linestyle='--')
    ax1.set_xticks(iterations)
    ax1.set_ylim([0, max(similarities) * 1.1])
    
    # Add trend annotation
    if len(similarities) > 1:
        trend = (similarities[-1] - similarities[0]) / similarities[0] * 100
        ax1.text(0.05, 0.95, f'Increase: {trend:+.1f}%', 
                transform=ax1.transAxes, fontsize=9,
                verticalalignment='top', bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
    
    # Plot 2: Normalized variance (should decrease)
    ax2.plot(iterations, var_norm, 's-', linewidth=2.5, markersize=8,
             color='#3498db', markerfacecolor='white', markeredgewidth=2)
    ax2.set_xlabel('Iteration', fontsize=FONT_SIZE)
    ax2.set_ylabel('Normalized Embedding Variance', fontsize=FONT_SIZE)
    ax2.set_title('Semantic Spread Over Time', fontsize=TITLE_SIZE, fontweight='bold')
    ax2.grid(True, alpha=0.3, linestyle='--')
    ax2.set_xticks(iterations)
    ax2.set_ylim([0, 1.1])
    
    # Add trend annotation
    if len(var_norm) > 1:
        trend = (var_norm[-1] - var_norm[0]) / var_norm[0] * 100
        ax2.text(0.05, 0.95, f'Decrease: {trend:+.1f}%', 
                transform=ax2.transAxes, fontsize=9,
                verticalalignment='top', bbox=dict(boxstyle='round', facecolor='lightblue', alpha=0.5))
    
    plt.suptitle(f'Diversity Trajectory: {experiment}', 
                 fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    
    output_file = output_dir / 'diversity_trajectory.png'
    plt.savefig(output_file, dpi=PUBLICATION_DPI, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {output_file}")


def plot_sample_questions(
    experiment: str,
    max_iterations: int = 5,
    output_dir: Path = None
):
    """
    Create a figure showing sample questions from early vs late iterations
    to visually demonstrate collapse.
    """
    print("Creating sample questions figure...")
    
    # Load questions
    all_questions = {}
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        all_questions[i] = questions
    
    if not all_questions:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    iterations = sorted(all_questions.keys())
    early_iter = iterations[0]
    late_iter = iterations[-1]
    
    # Sample questions
    import random
    random.seed(42)
    early_questions = random.sample(all_questions[early_iter], min(5, len(all_questions[early_iter])))
    late_questions = random.sample(all_questions[late_iter], min(5, len(all_questions[late_iter])))
    
    # Create figure
    fig = plt.figure(figsize=(14, 8))
    gs = GridSpec(2, 1, height_ratios=[1, 1], hspace=0.3)
    
    # Early iteration
    ax1 = fig.add_subplot(gs[0])
    ax1.axis('off')
    ax1.text(0.5, 0.95, f'Iteration {early_iter} (Early Training)', 
            ha='center', va='top', fontsize=TITLE_SIZE, fontweight='bold',
            transform=ax1.transAxes)
    
    y_pos = 0.85
    for i, q in enumerate(early_questions, 1):
        question_text = q['question'][:200] + "..." if len(q['question']) > 200 else q['question']
        ax1.text(0.05, y_pos, f"{i}. {question_text}", 
                transform=ax1.transAxes, fontsize=9, 
                verticalalignment='top', wrap=True,
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightgreen', alpha=0.3))
        y_pos -= 0.15
    
    # Late iteration
    ax2 = fig.add_subplot(gs[1])
    ax2.axis('off')
    ax2.text(0.5, 0.95, f'Iteration {late_iter} (Late Training)', 
            ha='center', va='top', fontsize=TITLE_SIZE, fontweight='bold',
            transform=ax2.transAxes)
    
    y_pos = 0.85
    for i, q in enumerate(late_questions, 1):
        question_text = q['question'][:200] + "..." if len(q['question']) > 200 else q['question']
        ax2.text(0.05, y_pos, f"{i}. {question_text}", 
                transform=ax2.transAxes, fontsize=9, 
                verticalalignment='top', wrap=True,
                bbox=dict(boxstyle='round,pad=0.5', facecolor='lightcoral', alpha=0.3))
        y_pos -= 0.15
    
    plt.suptitle(f'Sample Questions: {experiment}', 
                 fontsize=14, fontweight='bold', y=0.98)
    
    output_file = output_dir / 'sample_questions.png'
    plt.savefig(output_file, dpi=PUBLICATION_DPI, bbox_inches='tight')
    plt.close()
    print(f"  Saved: {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Create publication-quality collapse visualizations")
    parser.add_argument("--experiment", type=str, required=True,
                       help="Experiment name (e.g., qwen3b_solver)")
    parser.add_argument("--iterations", type=int, default=5,
                       help="Maximum iterations to analyze")
    parser.add_argument("--sample", type=int, default=100,
                       help="Sample size per iteration for heatmaps")
    parser.add_argument("--output", type=str, default=None,
                       help="Output directory")
    parser.add_argument("--gpu", type=int, default=None,
                       help="GPU device ID")
    args = parser.parse_args()
    
    # Set GPU if specified
    if args.gpu is not None:
        os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
    
    output_dir = Path(args.output) if args.output else Path(STORAGE_PATH) / "analysis" / args.experiment / "paper_figures"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Creating paper figures for: {args.experiment}")
    print(f"Output directory: {output_dir}\n")
    
    # Create all visualizations
    plot_similarity_heatmap(args.experiment, args.iterations, args.sample, output_dir)
    plot_cross_iteration_similarity(args.experiment, args.iterations, args.sample, output_dir)
    plot_diversity_trajectory(args.experiment, args.iterations, args.sample * 2, output_dir)
    plot_sample_questions(args.experiment, args.iterations, output_dir)
    
    print(f"\nAll figures saved to: {output_dir}")


if __name__ == "__main__":
    main()
