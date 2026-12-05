#!/usr/bin/env python3
"""Compute accuracy for evaluation results and store in a cumulative JSON file."""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


def calculate_accuracy(file_path):
    """Calculate accuracy from a results JSON file."""
    try:
        with open(file_path, 'r') as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None, None, None

    correct = sum(1 for item in data if item.get('score') == 1)
    total = len([item for item in data if 'score' in item])
    accuracy = (correct / total * 100) if total > 0 else 0
    return accuracy, correct, total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model_path", type=str, required=True, help="Path to the model checkpoint")
    parser.add_argument("--iteration", type=int, default=0, help="Current iteration/epoch number")
    parser.add_argument("--output_file", type=str, default=None, help="Path to cumulative results JSON")
    args = parser.parse_args()

    # Determine model name from path
    model_name = args.model_path.replace('/', '_')
    
    # Default output file
    if args.output_file is None:
        args.output_file = f"{STORAGE_PATH}/evaluation/training_progress.json"
    
    # Find evaluation results directory
    eval_dir = Path(STORAGE_PATH) / "evaluation" / model_name
    
    # Datasets to check (core math benchmarks only)
    datasets = ["math", "gsm8k", "amc", "minerva", "olympiad", "aime2024", "aime2025"]
    
    # Compute accuracies
    results = {
        "model_path": args.model_path,
        "iteration": args.iteration,
        "timestamp": datetime.now().isoformat(),
        "accuracies": {}
    }
    
    for dataset in datasets:
        file_path = eval_dir / f"results_{dataset}.json"
        accuracy, correct, total = calculate_accuracy(file_path)
        
        if accuracy is not None:
            results["accuracies"][dataset] = {
                "accuracy": round(accuracy, 2),
                "correct": correct,
                "total": total
            }
            print(f"  {dataset}: {accuracy:.2f}% ({correct}/{total})")
        else:
            print(f"  {dataset}: N/A")
    
    # Load existing progress file or create new
    progress_file = Path(args.output_file)
    if progress_file.exists():
        with open(progress_file, 'r') as f:
            all_results = json.load(f)
    else:
        all_results = {"runs": []}
    
    # Append new results
    all_results["runs"].append(results)
    
    # Save updated progress
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    with open(progress_file, 'w') as f:
        json.dump(all_results, f, indent=2)
    
    print(f"\nResults saved to: {args.output_file}")
    
    # Also print summary
    print("\n" + "=" * 50)
    print(f"Iteration {args.iteration} Summary:")
    print("=" * 50)
    for dataset, data in results["accuracies"].items():
        print(f"  {dataset:<15} {data['accuracy']:>6.2f}%")


if __name__ == "__main__":
    main()

