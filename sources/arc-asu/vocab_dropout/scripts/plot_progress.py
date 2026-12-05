#!/usr/bin/env python3
"""Plot training progress from evaluation results."""

import json
import os
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import matplotlib.pyplot as plt
import numpy as np

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


def load_progress(file_path):
    with open(file_path, 'r') as f:
        return json.load(f)


def plot_progress(data, output_path=None):
    runs = data["runs"]
    
    # Filter out empty runs and sort by iteration
    valid_runs = [r for r in runs if r["accuracies"]]
    valid_runs.sort(key=lambda x: x["iteration"])
    
    # Separate base model (iteration 0) from trained models
    base_model = [r for r in valid_runs if r["iteration"] == 0]
    trained = [r for r in valid_runs if r["iteration"] > 0]
    
    if not trained:
        print("No trained model results found!")
        return
    
    # Get all datasets
    all_datasets = set()
    for run in valid_runs:
        all_datasets.update(run["accuracies"].keys())
    datasets = sorted(all_datasets)
    
    # Prepare data for plotting
    iterations = [r["iteration"] for r in trained]
    
    # Create figure with two subplots
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6))
    
    # Color palette
    colors = plt.cm.tab10(np.linspace(0, 1, len(datasets)))
    
    # Plot 1: Line chart showing progress over iterations
    for i, dataset in enumerate(datasets):
        accuracies = []
        for run in trained:
            acc = run["accuracies"].get(dataset, {}).get("accuracy", None)
            accuracies.append(acc)
        
        # Plot trained model progress
        valid_acc = [(it, acc) for it, acc in zip(iterations, accuracies) if acc is not None]
        if valid_acc:
            its, accs = zip(*valid_acc)
            ax1.plot(its, accs, 'o-', label=dataset, color=colors[i], linewidth=2, markersize=8)
            
            # Add baseline if available
            if base_model:
                base_acc = base_model[-1]["accuracies"].get(dataset, {}).get("accuracy")
                if base_acc is not None:
                    ax1.axhline(y=base_acc, color=colors[i], linestyle='--', alpha=0.4)
    
    ax1.set_xlabel("Iteration", fontsize=12)
    ax1.set_ylabel("Accuracy (%)", fontsize=12)
    ax1.set_title("Training Progress by Dataset", fontsize=14, fontweight='bold')
    ax1.legend(loc='center left', bbox_to_anchor=(1.02, 0.5))
    ax1.grid(True, alpha=0.3)
    ax1.set_xticks(iterations)
    
    # Plot 2: Bar chart comparing final model vs base model
    if base_model:
        final_run = trained[-1]
        base_run = base_model[-1]
        
        x = np.arange(len(datasets))
        width = 0.35
        
        base_accs = [base_run["accuracies"].get(d, {}).get("accuracy", 0) for d in datasets]
        final_accs = [final_run["accuracies"].get(d, {}).get("accuracy", 0) for d in datasets]
        
        bars1 = ax2.bar(x - width/2, base_accs, width, label='Base Model', color='steelblue', alpha=0.7)
        bars2 = ax2.bar(x + width/2, final_accs, width, label=f'Trained (v{final_run["iteration"]})', color='coral', alpha=0.7)
        
        # Add value labels on bars
        for bar, val in zip(bars1, base_accs):
            if val > 0:
                ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, 
                        f'{val:.1f}', ha='center', va='bottom', fontsize=8)
        for bar, val in zip(bars2, final_accs):
            if val > 0:
                ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1, 
                        f'{val:.1f}', ha='center', va='bottom', fontsize=8)
        
        ax2.set_xlabel("Dataset", fontsize=12)
        ax2.set_ylabel("Accuracy (%)", fontsize=12)
        ax2.set_title("Base Model vs Final Trained Model", fontsize=14, fontweight='bold')
        ax2.set_xticks(x)
        ax2.set_xticklabels(datasets, rotation=45, ha='right')
        ax2.legend()
        ax2.grid(True, alpha=0.3, axis='y')
    
    plt.tight_layout()
    
    # Save or show
    if output_path:
        plt.savefig(output_path, dpi=150, bbox_inches='tight')
        print(f"Plot saved to: {output_path}")
    else:
        plt.show()
    
    # Print summary table
    print("\n" + "=" * 70)
    print("ACCURACY SUMMARY")
    print("=" * 70)
    print(f"{'Dataset':<12} {'Base':>8} " + " ".join([f"{'v'+str(r['iteration']):>8}" for r in trained]))
    print("-" * 70)
    
    for dataset in datasets:
        base_acc = base_model[-1]["accuracies"].get(dataset, {}).get("accuracy", "-") if base_model else "-"
        row = f"{dataset:<12} {base_acc:>8.1f} " if isinstance(base_acc, float) else f"{dataset:<12} {base_acc:>8} "
        for run in trained:
            acc = run["accuracies"].get(dataset, {}).get("accuracy", "-")
            if isinstance(acc, float):
                row += f"{acc:>8.1f} "
            else:
                row += f"{acc:>8} "
        print(row)
    print("=" * 70)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, default=f"{STORAGE_PATH}/evaluation/training_progress.json")
    parser.add_argument("--output", type=str, default=f"{STORAGE_PATH}/evaluation/training_progress.png")
    args = parser.parse_args()
    
    data = load_progress(args.input)
    plot_progress(data, args.output)

