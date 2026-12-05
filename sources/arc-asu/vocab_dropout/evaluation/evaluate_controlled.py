#!/usr/bin/env python3
"""
Controlled Evaluation for Co-Evolution Experiments

Evaluates solver on ID/OOD test sets constructed from structural specifications.
This provides controlled measurement of generalization without relying on external benchmarks.

Usage:
    python evaluation/evaluate_controlled.py \
        --solver_path /path/to/solver/model \
        --experiment_name qwen1.5b_baseline \
        --iteration 5
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional
import torch

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


def load_test_set(experiment: str, split: str) -> List[Dict]:
    """Load ID or OOD test set. Checks DAG format first, then legacy format."""
    # Try DAG format first (from dag_test_generator.py)
    dag_file = Path(STORAGE_PATH) / "evaluation" / "dag_controlled" / f"dag_{split}_test.json"
    if dag_file.exists():
        with open(dag_file) as f:
            return json.load(f)

    # Fall back to legacy format
    test_file = Path(STORAGE_PATH) / "evaluation" / "controlled" / f"{experiment}_{split}_test.json"
    if not test_file.exists():
        return []
    with open(test_file) as f:
        return json.load(f)


def evaluate_solver_on_problems(
    solver_path: str,
    problems: List[Dict],
    batch_size: int = 8,
    max_tokens: int = 2048,
    temperature: float = 0.0,
) -> List[Dict]:
    """
    Evaluate solver on a list of problems.
    
    Returns list of results with correctness info.
    """
    from vllm import LLM, SamplingParams
    
    # Initialize model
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
    
    # Format prompts
    prompts = []
    for p in problems:
        # Use standard math problem format
        prompt = f"Solve the following math problem. Show your reasoning step by step, then provide your final answer in \\boxed{{}}.\n\nProblem: {p['question']}"
        prompts.append(prompt)
    
    # Generate responses
    outputs = llm.generate(prompts, sampling_params)
    
    # Extract answers and check correctness
    results = []
    for i, output in enumerate(outputs):
        response = output.outputs[0].text
        
        # Extract boxed answer
        import re
        boxed_match = re.search(r"\\boxed\{([^}]+)\}", response)
        predicted = boxed_match.group(1).strip() if boxed_match else None
        
        # Compare to ground truth
        expected = problems[i]["answer"]
        
        # Numerical comparison with tolerance
        correct = False
        if predicted is not None:
            try:
                pred_val = float(predicted.replace(",", ""))
                exp_val = float(expected) if not isinstance(expected, (int, float)) else expected
                correct = abs(pred_val - exp_val) < 1e-6
            except (ValueError, TypeError):
                correct = str(predicted).strip() == str(expected).strip()
        
        results.append({
            "question": problems[i]["question"],
            "expected": expected,
            "predicted": predicted,
            "correct": correct,
            "split": problems[i].get("split", "unknown"),
            "structure": problems[i].get("structure", {}),
        })
    
    return results


def compute_metrics(results: List[Dict]) -> Dict:
    """Compute accuracy metrics from results."""
    if not results:
        return {"accuracy": 0.0, "n": 0}
    
    correct = sum(1 for r in results if r["correct"])
    total = len(results)
    
    # Group by split
    by_split = {}
    for r in results:
        split = r["split"]
        if split not in by_split:
            by_split[split] = {"correct": 0, "total": 0}
        by_split[split]["total"] += 1
        if r["correct"]:
            by_split[split]["correct"] += 1
    
    split_acc = {
        split: data["correct"] / data["total"] if data["total"] > 0 else 0
        for split, data in by_split.items()
    }
    
    return {
        "accuracy": correct / total,
        "n": total,
        "correct": correct,
        "by_split": split_acc,
    }


def main():
    parser = argparse.ArgumentParser(description="Controlled evaluation")
    parser.add_argument("--solver_path", type=str, required=True,
                       help="Path to solver model")
    parser.add_argument("--experiment_name", type=str, required=True,
                       help="Experiment name (for loading/saving)")
    parser.add_argument("--iteration", type=int, default=0,
                       help="Current iteration (for tracking)")
    parser.add_argument("--generate_tests", action="store_true",
                       help="Generate test sets if they don't exist")
    parser.add_argument("--num_id", type=int, default=200,
                       help="Number of ID test samples")
    parser.add_argument("--num_ood", type=int, default=200,
                       help="Number of OOD test samples")
    args = parser.parse_args()
    
    print("=" * 60)
    print("Controlled Evaluation")
    print("=" * 60)
    print(f"Solver: {args.solver_path}")
    print(f"Experiment: {args.experiment_name}")
    print(f"Iteration: {args.iteration}")
    print("=" * 60)
    
    # Generate test sets if needed
    id_tests = load_test_set(args.experiment_name, "id")
    ood_tests = load_test_set(args.experiment_name, "ood")
    
    if (not id_tests or not ood_tests) and args.generate_tests:
        print("\nGenerating test sets from proposer distribution...")
        from controlled_test_generator import (
            analyze_proposer_distribution,
            generate_id_test_set,
            generate_ood_test_set,
        )
        
        # Analyze proposer outputs
        stats = analyze_proposer_distribution(args.experiment_name, args.iteration)
        
        # Generate tests
        id_tests = generate_id_test_set(stats, args.num_id)
        ood_tests = generate_ood_test_set(stats, args.num_ood)
        
        # Save
        output_dir = Path(STORAGE_PATH) / "evaluation" / "controlled"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        with open(output_dir / f"{args.experiment_name}_id_test.json", "w") as f:
            json.dump(id_tests, f, indent=2)
        with open(output_dir / f"{args.experiment_name}_ood_test.json", "w") as f:
            json.dump(ood_tests, f, indent=2)
        
        print(f"Generated {len(id_tests)} ID and {len(ood_tests)} OOD test problems")
    
    if not id_tests and not ood_tests:
        print("ERROR: No test sets found. Run with --generate_tests or create manually.")
        return
    
    # Evaluate on ID test set
    all_results = []
    
    if id_tests:
        print(f"\nEvaluating on {len(id_tests)} ID test problems...")
        id_results = evaluate_solver_on_problems(args.solver_path, id_tests)
        id_metrics = compute_metrics(id_results)
        all_results.extend(id_results)
        print(f"ID Accuracy: {id_metrics['accuracy']:.1%} ({id_metrics['correct']}/{id_metrics['n']})")
    
    if ood_tests:
        print(f"\nEvaluating on {len(ood_tests)} OOD test problems...")
        ood_results = evaluate_solver_on_problems(args.solver_path, ood_tests)
        ood_metrics = compute_metrics(ood_results)
        all_results.extend(ood_results)
        print(f"OOD Accuracy: {ood_metrics['accuracy']:.1%} ({ood_metrics['correct']}/{ood_metrics['n']})")
        
        # Breakdown by OOD type
        print("  By type:")
        for split, acc in ood_metrics.get("by_split", {}).items():
            print(f"    {split}: {acc:.1%}")
    
    # Save results
    output_dir = Path(STORAGE_PATH) / "evaluation" / "controlled" / "results"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    results_file = output_dir / f"{args.experiment_name}_iter{args.iteration}_results.json"
    with open(results_file, "w") as f:
        json.dump({
            "experiment": args.experiment_name,
            "iteration": args.iteration,
            "solver_path": args.solver_path,
            "id_accuracy": id_metrics["accuracy"] if id_tests else None,
            "ood_accuracy": ood_metrics["accuracy"] if ood_tests else None,
            "ood_by_type": ood_metrics.get("by_split", {}) if ood_tests else {},
            "n_id": len(id_tests),
            "n_ood": len(ood_tests),
            "detailed_results": all_results,
        }, f, indent=2)
    
    print(f"\nResults saved to: {results_file}")
    
    # Summary for paper
    print("\n" + "=" * 60)
    print("SUMMARY (for paper)")
    print("=" * 60)
    if id_tests:
        print(f"ID Accuracy:  {id_metrics['accuracy']:.1%}")
    if ood_tests:
        print(f"OOD Accuracy: {ood_metrics['accuracy']:.1%}")
        gap = id_metrics['accuracy'] - ood_metrics['accuracy'] if id_tests else 0
        print(f"ID-OOD Gap:   {gap:.1%}")


if __name__ == "__main__":
    main()
