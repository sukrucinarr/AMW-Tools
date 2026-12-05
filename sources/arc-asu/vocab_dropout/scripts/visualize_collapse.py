#!/usr/bin/env python3
"""
Visualize mode collapse in R-Zero using UMAP and semantic embeddings.

This script creates visualizations showing how questions cluster semantically
across iterations, demonstrating mode collapse as questions converge to fewer
semantic clusters.

Usage:
    python scripts/visualize_collapse.py --experiment qwen3b_solver
    python scripts/visualize_collapse.py --experiment qwen3b_solver --iterations 5 --sample 200
    python scripts/visualize_collapse.py --experiment qwen3b_solver --gpu 7
"""

import argparse
import json
import os
from pathlib import Path
from typing import Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.preprocessing import StandardScaler

# Try to import umap, fall back to PCA if not available
try:
    import umap
    HAS_UMAP = True
except ImportError:
    HAS_UMAP = False
    from sklearn.decomposition import PCA
    print("Warning: umap-learn not available. Using PCA for dimensionality reduction instead.")
    print("  For better visualizations, install with: uv pip install umap-learn")

# Try to import sentence-transformers, fall back to simple embeddings if not available
try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False
    print("Warning: sentence-transformers not available. Using TF-IDF embeddings instead.")

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


def load_questions(experiment: str, iteration: int) -> Optional[List[Dict]]:
    """Load questions for a specific iteration (all shards)."""
    all_questions = []
    
    # Try loading all available shards (0, 1, 2, ...)
    for shard in range(10):
        file_path = Path(STORAGE_PATH) / "generated_question" / f"{experiment}_v{iteration}_{shard}_results.json"
        if file_path.exists():
            with open(file_path) as f:
                all_questions.extend(json.load(f))
    
    if not all_questions:
        return None
    return all_questions


def get_embeddings(questions: List[str], method: str = 'sentence-transformers', device: Optional[str] = None) -> np.ndarray:
    """Get semantic embeddings for questions."""
    if method == 'sentence-transformers' and HAS_SENTENCE_TRANSFORMERS:
        # Auto-detect device if not specified
        if device is None:
            import torch
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        
        model = SentenceTransformer('all-MiniLM-L6-v2', device=device)  # Fast, good quality
        if device and device.startswith('cuda'):
            print(f"Using GPU: {device}")
        else:
            print(f"Using CPU")
        embeddings = model.encode(questions, show_progress_bar=True, batch_size=64 if device and device.startswith('cuda') else 32)
        return np.array(embeddings)
    else:
        # Fallback: simple TF-IDF-like approach
        print("Using simple bag-of-words embeddings (install sentence-transformers for better results)")
        from sklearn.feature_extraction.text import TfidfVectorizer
        
        vectorizer = TfidfVectorizer(max_features=500, stop_words='english', ngram_range=(1, 2))
        embeddings = vectorizer.fit_transform(questions).toarray()
        return embeddings


def compute_diversity_metrics(embeddings: np.ndarray) -> Dict[str, float]:
    """Compute diversity metrics from embeddings."""
    # Average pairwise cosine similarity (higher = less diverse)
    similarity_matrix = cosine_similarity(embeddings)
    # Exclude diagonal (self-similarity)
    np.fill_diagonal(similarity_matrix, np.nan)
    avg_similarity = np.nanmean(similarity_matrix)
    
    # Embedding variance (lower = less diverse)
    embedding_variance = np.var(embeddings, axis=0).mean()
    
    # Effective number of clusters using k-means elbow
    from sklearn.cluster import KMeans
    inertias = []
    for k in range(2, min(21, len(embeddings) // 10 + 1)):
        kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
        kmeans.fit(embeddings)
        inertias.append(kmeans.inertia_)
    
    # Simple heuristic: number of clusters before inertia plateaus
    # (difference between consecutive inertias drops below threshold)
    if len(inertias) > 1:
        diffs = np.diff(inertias)
        if len(diffs) > 0:
            # Find where the rate of decrease drops significantly
            threshold = diffs[0] * 0.1
            n_clusters_estimate = np.argmax(diffs < threshold) + 2 if np.any(diffs < threshold) else min(10, len(inertias) + 1)
        else:
            n_clusters_estimate = 2
    else:
        n_clusters_estimate = 2
    
    return {
        'avg_similarity': float(avg_similarity),
        'embedding_variance': float(embedding_variance),
        'estimated_clusters': int(n_clusters_estimate)
    }


def visualize_collapse(
    experiment: str,
    max_iterations: int = 10,
    sample_size: Optional[int] = None,
    output_dir: Optional[Path] = None,
    gpu: Optional[int] = None
):
    """Visualize mode collapse across iterations using UMAP."""
    
    # Load all questions
    all_questions = {}
    for i in range(1, max_iterations + 1):
        questions = load_questions(experiment, i)
        if questions is None:
            break
        # Sample if requested
        if sample_size and len(questions) > sample_size:
            import random
            random.seed(42)
            questions = random.sample(questions, sample_size)
        all_questions[i] = questions
    
    if not all_questions:
        raise ValueError(f"No data found for experiment: {experiment}")
    
    print(f"Loaded {len(all_questions)} iterations")
    
    # Extract question texts
    question_texts = {}
    for iteration, questions in all_questions.items():
        question_texts[iteration] = [q['question'] for q in questions]
    
    # Get embeddings for each iteration
    print("Computing embeddings...")
    # Set device for GPU (CUDA_VISIBLE_DEVICES should already be set in main())
    # After CUDA_VISIBLE_DEVICES is set, the specified GPU becomes cuda:0
    device = None
    if gpu is not None:
        device = 'cuda:0'  # After setting CUDA_VISIBLE_DEVICES, use index 0
    
    embeddings_by_iter = {}
    for iteration, texts in question_texts.items():
        print(f"  Iteration {iteration}: {len(texts)} questions")
        embeddings_by_iter[iteration] = get_embeddings(texts, device=device)
    
    # Compute diversity metrics per iteration
    print("\nComputing diversity metrics...")
    diversity_metrics = {}
    for iteration, embeddings in embeddings_by_iter.items():
        metrics = compute_diversity_metrics(embeddings)
        diversity_metrics[iteration] = metrics
        print(f"  Iter {iteration}: avg_sim={metrics['avg_similarity']:.3f}, "
              f"variance={metrics['embedding_variance']:.3f}, "
              f"clusters≈{metrics['estimated_clusters']}")
    
    # Combine all embeddings for UMAP
    print("\nComputing UMAP reduction...")
    all_embeddings = np.vstack(list(embeddings_by_iter.values()))
    
    # Standardize embeddings
    scaler = StandardScaler()
    all_embeddings_scaled = scaler.fit_transform(all_embeddings)
    
    # Dimensionality reduction (UMAP preferred, PCA fallback)
    if HAS_UMAP:
        reducer = umap.UMAP(
            n_components=2,
            n_neighbors=15,
            min_dist=0.1,
            metric='cosine',
            random_state=42
        )
        print("Using UMAP for dimensionality reduction")
    else:
        reducer = PCA(n_components=2, random_state=42)
        print("Using PCA for dimensionality reduction (install umap-learn for better results)")
    
    embedding_2d = reducer.fit_transform(all_embeddings_scaled)
    
    # Split back by iteration
    embedding_2d_by_iter = {}
    start_idx = 0
    for iteration in sorted(embeddings_by_iter.keys()):
        n = len(embeddings_by_iter[iteration])
        embedding_2d_by_iter[iteration] = embedding_2d[start_idx:start_idx + n]
        start_idx += n
    
    # Create visualizations
    if output_dir is None:
        output_dir = Path(STORAGE_PATH) / "analysis" / experiment / "collapse_visualization"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"\nGenerating visualizations...")
    
    # 1. Combined UMAP plot showing all iterations
    fig, ax = plt.subplots(figsize=(14, 10))
    colors = plt.cm.viridis(np.linspace(0, 1, len(embeddings_by_iter)))
    
    for idx, (iteration, points_2d) in enumerate(sorted(embedding_2d_by_iter.items())):
        ax.scatter(
            points_2d[:, 0],
            points_2d[:, 1],
            label=f'Iter {iteration}',
            alpha=0.6,
            s=20,
            c=[colors[idx]]
        )
    
    dim_name = 'UMAP' if HAS_UMAP else 'PCA'
    ax.set_xlabel(f'{dim_name} Dimension 1', fontsize=12)
    ax.set_ylabel(f'{dim_name} Dimension 2', fontsize=12)
    ax.set_title(f'Semantic Clustering Across Iterations: {experiment}', fontsize=14, fontweight='bold')
    ax.legend(title='Iteration', bbox_to_anchor=(1.05, 1), loc='upper left')
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(output_dir / 'umap_all_iterations.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # 2. Side-by-side comparison: early vs late iterations
    fig, axes = plt.subplots(1, 2, figsize=(16, 7))
    
    iterations_list = sorted(embeddings_by_iter.keys())
    early_iter = iterations_list[0]
    late_iter = iterations_list[-1]
    
    for ax_idx, (iteration, title) in enumerate([(early_iter, f'Iteration {early_iter} (Early)'),
                                                  (late_iter, f'Iteration {late_iter} (Late)')]):
        points_2d = embedding_2d_by_iter[iteration]
        metrics = diversity_metrics[iteration]
        
        scatter = axes[ax_idx].scatter(
            points_2d[:, 0],
            points_2d[:, 1],
            c=points_2d[:, 0],  # Color by UMAP dimension 1
            cmap='viridis',
            alpha=0.7,
            s=30
        )
        
        dim_name = 'UMAP' if HAS_UMAP else 'PCA'
        axes[ax_idx].set_xlabel(f'{dim_name} Dimension 1', fontsize=11)
        axes[ax_idx].set_ylabel(f'{dim_name} Dimension 2', fontsize=11)
        axes[ax_idx].set_title(
            f'{title}\nAvg Similarity: {metrics["avg_similarity"]:.3f}, '
            f'Est. Clusters: {metrics["estimated_clusters"]}',
            fontsize=12,
            fontweight='bold'
        )
        axes[ax_idx].grid(True, alpha=0.3)
        plt.colorbar(scatter, ax=axes[ax_idx])
    
    plt.suptitle(f'Mode Collapse Visualization: {experiment}', fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(output_dir / 'umap_early_vs_late.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # 3. Diversity metrics over time
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    
    iterations = sorted(diversity_metrics.keys())
    
    # Average similarity (should increase with collapse)
    ax = axes[0, 0]
    similarities = [diversity_metrics[i]['avg_similarity'] for i in iterations]
    ax.plot(iterations, similarities, 'o-', linewidth=2, markersize=8, color='#e74c3c')
    ax.set_xlabel('Iteration', fontsize=11)
    ax.set_ylabel('Average Pairwise Similarity', fontsize=11)
    ax.set_title('Question Similarity Over Time', fontsize=12, fontweight='bold')
    ax.grid(True, alpha=0.3)
    ax.set_xticks(iterations)
    
    # Embedding variance (should decrease with collapse)
    ax = axes[0, 1]
    variances = [diversity_metrics[i]['embedding_variance'] for i in iterations]
    ax.plot(iterations, variances, 's-', linewidth=2, markersize=8, color='#3498db')
    ax.set_xlabel('Iteration', fontsize=11)
    ax.set_ylabel('Embedding Variance', fontsize=11)
    ax.set_title('Semantic Spread Over Time', fontsize=12, fontweight='bold')
    ax.grid(True, alpha=0.3)
    ax.set_xticks(iterations)
    
    # Estimated number of clusters
    ax = axes[1, 0]
    n_clusters = [diversity_metrics[i]['estimated_clusters'] for i in iterations]
    ax.plot(iterations, n_clusters, '^-', linewidth=2, markersize=8, color='#9b59b6')
    ax.set_xlabel('Iteration', fontsize=11)
    ax.set_ylabel('Estimated Number of Clusters', fontsize=11)
    ax.set_title('Semantic Cluster Count', fontsize=12, fontweight='bold')
    ax.grid(True, alpha=0.3)
    ax.set_xticks(iterations)
    ax.set_ylim(bottom=0)
    
    # Combined collapse indicator
    ax = axes[1, 1]
    # Normalize metrics to [0, 1] for comparison
    sim_norm = np.array(similarities)
    sim_norm = (sim_norm - sim_norm.min()) / (sim_norm.max() - sim_norm.min() + 1e-8)
    
    var_norm = np.array(variances)
    var_norm = (var_norm - var_norm.min()) / (var_norm.max() - var_norm.min() + 1e-8)
    
    clusters_norm = np.array(n_clusters)
    clusters_norm = (clusters_norm - clusters_norm.min()) / (clusters_norm.max() - clusters_norm.min() + 1e-8)
    
    # Collapse score: high similarity + low variance + low cluster count
    collapse_score = (sim_norm + (1 - var_norm) + (1 - clusters_norm)) / 3
    
    ax.plot(iterations, collapse_score, 'o-', linewidth=2, markersize=8, color='#e67e22', label='Collapse Score')
    ax.axhline(y=0.5, color='r', linestyle='--', alpha=0.5, label='Warning Threshold')
    ax.set_xlabel('Iteration', fontsize=11)
    ax.set_ylabel('Normalized Collapse Score', fontsize=11)
    ax.set_title('Mode Collapse Indicator', fontsize=12, fontweight='bold')
    ax.legend()
    ax.grid(True, alpha=0.3)
    ax.set_xticks(iterations)
    ax.set_ylim([0, 1])
    
    plt.suptitle(f'Diversity Metrics Over Time: {experiment}', fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(output_dir / 'diversity_metrics.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # 4. Per-iteration UMAP plots in a grid
    n_iters = len(embeddings_by_iter)
    n_cols = min(3, n_iters)
    n_rows = (n_iters + n_cols - 1) // n_cols
    
    fig, axes = plt.subplots(n_rows, n_cols, figsize=(5 * n_cols, 5 * n_rows))
    if n_iters == 1:
        axes = [axes]
    else:
        axes = axes.flatten()
    
    for idx, iteration in enumerate(sorted(embeddings_by_iter.keys())):
        points_2d = embedding_2d_by_iter[iteration]
        metrics = diversity_metrics[iteration]
        
        scatter = axes[idx].scatter(
            points_2d[:, 0],
            points_2d[:, 1],
            c=points_2d[:, 0],
            cmap='viridis',
            alpha=0.7,
            s=25
        )
        
        dim_name = 'UMAP' if HAS_UMAP else 'PCA'
        axes[idx].set_title(
            f'Iter {iteration}\n'
            f'Sim: {metrics["avg_similarity"]:.3f}, '
            f'Clusters: {metrics["estimated_clusters"]}',
            fontsize=10,
            fontweight='bold'
        )
        axes[idx].set_xlabel(f'{dim_name} 1', fontsize=9)
        axes[idx].set_ylabel(f'{dim_name} 2', fontsize=9)
        axes[idx].grid(True, alpha=0.3)
    
    # Hide extra subplots
    for idx in range(n_iters, len(axes)):
        axes[idx].axis('off')
    
    plt.suptitle(f'Evolution of Question Clustering: {experiment}', fontsize=14, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(output_dir / 'umap_per_iteration.png', dpi=150, bbox_inches='tight')
    plt.close()
    
    # Save metrics
    metrics_file = output_dir / 'collapse_metrics.json'
    with open(metrics_file, 'w') as f:
        json.dump(diversity_metrics, f, indent=2)
    
    print(f"\nVisualizations saved to: {output_dir}")
    print(f"Metrics saved to: {metrics_file}")
    
    # Print summary
    print("\n" + "=" * 70)
    print("MODE COLLAPSE SUMMARY")
    print("=" * 70)
    print(f"{'Iter':<6}{'Avg Sim':<10}{'Variance':<12}{'Clusters':<10}{'Collapse Score':<15}")
    print("-" * 70)
    
    for iteration in iterations:
        metrics = diversity_metrics[iteration]
        sim_norm = (metrics['avg_similarity'] - similarities[0]) / (similarities[-1] - similarities[0] + 1e-8)
        var_norm = (variances[0] - metrics['embedding_variance']) / (variances[0] - variances[-1] + 1e-8)
        clusters_norm = (n_clusters[0] - metrics['estimated_clusters']) / (n_clusters[0] - n_clusters[-1] + 1e-8)
        collapse = (sim_norm + var_norm + clusters_norm) / 3 if n_iters > 1 else 0.5
        
        print(f"{iteration:<6}{metrics['avg_similarity']:<10.3f}{metrics['embedding_variance']:<12.3f}"
              f"{metrics['estimated_clusters']:<10}{collapse:<15.3f}")
    
    if n_iters > 1:
        sim_change = (similarities[-1] - similarities[0]) / similarities[0] * 100
        var_change = (variances[-1] - variances[0]) / variances[0] * 100
        cluster_change = (n_clusters[-1] - n_clusters[0]) / n_clusters[0] * 100
        
        print("-" * 70)
        print(f"Change: Similarity {sim_change:+.1f}%, Variance {var_change:+.1f}%, "
              f"Clusters {cluster_change:+.1f}%")
        
        if sim_change > 10 or var_change < -20 or cluster_change < -30:
            print("\n⚠️  WARNING: Significant mode collapse detected!")
            print("    Questions are converging to fewer semantic clusters.")


def main():
    parser = argparse.ArgumentParser(description="Visualize mode collapse using UMAP")
    parser.add_argument("--experiment", type=str, required=True,
                       help="Experiment name (e.g., qwen3b_solver)")
    parser.add_argument("--iterations", type=int, default=10,
                       help="Maximum iterations to analyze (default: 10)")
    parser.add_argument("--sample", type=int, default=None,
                       help="Sample size per iteration (default: use all)")
    parser.add_argument("--output", type=str, default=None,
                       help="Output directory for visualizations")
    parser.add_argument("--gpu", type=int, default=None,
                       help="GPU device ID to use (e.g., 7 for GPU 7). If not specified, auto-detect.")
    args = parser.parse_args()
    
    # Set CUDA_VISIBLE_DEVICES BEFORE importing PyTorch/sentence-transformers
    # This must be done before any CUDA imports
    if args.gpu is not None:
        os.environ['CUDA_VISIBLE_DEVICES'] = str(args.gpu)
        print(f"Using GPU {args.gpu} (visible as cuda:0)")
    
    output_dir = Path(args.output) if args.output else None
    
    visualize_collapse(
        experiment=args.experiment,
        max_iterations=args.iterations,
        sample_size=args.sample,
        output_dir=output_dir,
        gpu=args.gpu
    )


if __name__ == "__main__":
    main()
