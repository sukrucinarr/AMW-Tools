#!/usr/bin/env python3
"""
Controlled Test Set Generator

Generates math word problems from structure specifications for controlled evaluation.
This allows us to construct ID and OOD test sets based on structural properties
rather than relying on external benchmarks.

Usage:
    # Analyze proposer distribution and generate test sets
    python evaluation/controlled_test_generator.py \
        --experiment qwen3b_solver_v5 \
        --num_id 500 --num_ood 500

    # Generate from explicit specs
    python evaluation/controlled_test_generator.py \
        --spec '{"num_ops": [2,3], "ops": ["+", "-"], "value_range": [1, 100]}' \
        --num_samples 100
"""

import argparse
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np
from collections import Counter

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")

# Narrative templates for problem generation
TEMPLATES = [
    {
        "context": "bakery",
        "entity": "cupcakes",
        "actor": "baker",
        "verbs": {"add": "bakes", "sub": "sells", "start": "starts with"},
    },
    {
        "context": "garden",
        "entity": "flowers",
        "actor": "gardener",
        "verbs": {"add": "plants", "sub": "picks", "start": "has"},
    },
    {
        "context": "library",
        "entity": "books",
        "actor": "librarian",
        "verbs": {"add": "receives", "sub": "lends out", "start": "has"},
    },
    {
        "context": "store",
        "entity": "apples",
        "actor": "shopkeeper",
        "verbs": {"add": "restocks", "sub": "sells", "start": "has"},
    },
    {
        "context": "farm",
        "entity": "eggs",
        "actor": "farmer",
        "verbs": {"add": "collects", "sub": "gives away", "start": "has"},
    },
    {
        "context": "classroom",
        "entity": "pencils",
        "actor": "teacher",
        "verbs": {"add": "receives", "sub": "distributes", "start": "has"},
    },
    {
        "context": "warehouse",
        "entity": "boxes",
        "actor": "manager",
        "verbs": {"add": "receives", "sub": "ships", "start": "has"},
    },
    {
        "context": "kitchen",
        "entity": "cookies",
        "actor": "chef",
        "verbs": {"add": "bakes", "sub": "serves", "start": "has"},
    },
]


@dataclass
class StructureSpec:
    """Specification for generating a problem."""
    num_ops: int
    ops: List[str]  # List of operations to use
    value_range: Tuple[int, int]  # (min, max) for values
    template_idx: Optional[int] = None  # Specific template, or None for random
    
    def to_dict(self) -> Dict:
        return {
            "num_ops": self.num_ops,
            "ops": self.ops,
            "value_range": list(self.value_range),
            "template_idx": self.template_idx,
        }


def generate_problem(spec: StructureSpec, seed: Optional[int] = None, max_attempts: int = 100) -> Dict:
    """
    Generate a math word problem from a structure specification.
    
    Ensures intermediate results never go negative (you can't sell more than you have).
    
    Returns:
        {
            "question": str,
            "answer": int/float,
            "structure": {"values": [...], "ops": [...], "result": ...},
            "spec": {...}
        }
    """
    if seed is not None:
        random.seed(seed)
    
    # Select template
    if spec.template_idx is not None:
        template = TEMPLATES[spec.template_idx % len(TEMPLATES)]
    else:
        template = random.choice(TEMPLATES)
    
    # Generate values and operations, ensuring non-negative intermediate results
    for attempt in range(max_attempts):
        values = [random.randint(spec.value_range[0], spec.value_range[1])]
        ops = []
        
        running_total = values[0]
        valid = True
        
        for i in range(spec.num_ops):
            op = random.choice(spec.ops)
            ops.append(op)
            
            if op == "-":
                # For subtraction, ensure we don't go negative
                # Value must be <= current running_total
                max_subtract = max(1, min(running_total, spec.value_range[1]))
                min_subtract = min(spec.value_range[0], max_subtract)
                if min_subtract > max_subtract:
                    valid = False
                    break
                val = random.randint(min_subtract, max_subtract)
                values.append(val)
                running_total = running_total - val
            elif op == "+":
                val = random.randint(spec.value_range[0], spec.value_range[1])
                values.append(val)
                running_total = running_total + val
            elif op == "*":
                val = random.randint(spec.value_range[0], spec.value_range[1])
                values.append(val)
                running_total = running_total * val
            elif op == "/":
                # Ensure clean division and non-zero divisor
                val = random.randint(max(1, spec.value_range[0]), spec.value_range[1])
                values.append(val)
                running_total = running_total / val
        
        if valid and running_total >= 0:
            break
    
    # Compute final result
    result = values[0]
    for i, op in enumerate(ops):
        if op == "+":
            result = result + values[i + 1]
        elif op == "-":
            result = result - values[i + 1]
        elif op == "*":
            result = result * values[i + 1]
        elif op == "/":
            if values[i + 1] != 0:
                result = result / values[i + 1]
    
    # Build narrative
    actor = template["actor"].capitalize()
    entity = template["entity"]
    
    sentences = []
    sentences.append(f"A {template['actor']} {template['verbs']['start']} {values[0]} {entity}.")
    
    for i, op in enumerate(ops):
        if op == "+":
            sentences.append(f"Then, they {template['verbs']['add']} {values[i+1]} more {entity}.")
        elif op == "-":
            sentences.append(f"Then, they {template['verbs']['sub']} {values[i+1]} {entity}.")
        elif op == "*":
            sentences.append(f"This amount is multiplied by {values[i+1]}.")
        elif op == "/":
            sentences.append(f"This amount is divided by {values[i+1]}.")
    
    sentences.append(f"How many {entity} does the {template['actor']} have now?")
    
    question = " ".join(sentences)
    
    # Handle float results
    if isinstance(result, float) and result == int(result):
        result = int(result)
    
    return {
        "question": question,
        "answer": result,
        "structure": {
            "values": values,
            "ops": ops,
            "result": result,
        },
        "spec": spec.to_dict(),
        "template": template["context"],
    }


def analyze_proposer_distribution(experiment: str, iteration: int) -> Dict:
    """
    Analyze the structural distribution of proposer outputs.
    
    Returns statistics about:
    - Operation counts
    - Operation types
    - Value ranges
    """
    from scripts.compute_diversity_metrics import load_questions, extract_structure
    
    questions = load_questions(experiment, iteration)
    if not questions:
        raise ValueError(f"No questions found for {experiment} iteration {iteration}")
    
    op_counts = []
    op_types = Counter()
    value_ranges = []
    
    for q in questions:
        text = q.get("full_response", q.get("question", ""))
        structure = extract_structure(text)
        
        if structure is None:
            continue
        
        ops = structure.get("ops", [])
        values = structure.get("values", [])
        
        op_counts.append(len(ops))
        for op in ops:
            op_types[op] += 1
        
        for v in values:
            try:
                value_ranges.append(abs(float(v)))
            except:
                pass
    
    return {
        "op_count_mean": np.mean(op_counts) if op_counts else 2,
        "op_count_std": np.std(op_counts) if op_counts else 1,
        "op_count_min": min(op_counts) if op_counts else 1,
        "op_count_max": max(op_counts) if op_counts else 4,
        "op_types": dict(op_types),
        "value_mean": np.mean(value_ranges) if value_ranges else 50,
        "value_std": np.std(value_ranges) if value_ranges else 30,
        "value_min": min(value_ranges) if value_ranges else 1,
        "value_max": max(value_ranges) if value_ranges else 100,
        "num_samples": len(op_counts),
    }


def generate_id_test_set(
    proposer_stats: Dict,
    num_samples: int,
    seed: int = 42
) -> List[Dict]:
    """Generate in-distribution test set matching proposer's distribution."""
    random.seed(seed)
    
    # Sample from within proposer's distribution
    op_count_range = (
        max(1, int(proposer_stats["op_count_mean"] - proposer_stats["op_count_std"])),
        int(proposer_stats["op_count_mean"] + proposer_stats["op_count_std"]) + 1
    )
    
    # Use most common ops
    common_ops = [op for op, _ in sorted(proposer_stats["op_types"].items(), 
                                          key=lambda x: -x[1])[:2]]
    if not common_ops:
        common_ops = ["+", "-"]
    
    value_range = (
        max(1, int(proposer_stats["value_mean"] - proposer_stats["value_std"])),
        int(proposer_stats["value_mean"] + proposer_stats["value_std"]) + 1
    )
    
    problems = []
    for i in range(num_samples):
        spec = StructureSpec(
            num_ops=random.randint(*op_count_range),
            ops=common_ops,
            value_range=value_range,
        )
        problem = generate_problem(spec, seed=seed + i)
        problem["split"] = "id"
        problems.append(problem)
    
    return problems


def generate_ood_test_set(
    proposer_stats: Dict,
    num_samples: int,
    ood_type: str = "all",  # "ops", "values", "complexity", or "all"
    seed: int = 43
) -> List[Dict]:
    """Generate out-of-distribution test set outside proposer's distribution."""
    random.seed(seed)
    
    problems = []
    samples_per_type = num_samples // 3 if ood_type == "all" else num_samples
    
    # OOD by complexity (more operations)
    if ood_type in ["complexity", "all"]:
        high_op_count = max(5, int(proposer_stats["op_count_max"]) + 2)
        for i in range(samples_per_type):
            spec = StructureSpec(
                num_ops=random.randint(high_op_count, high_op_count + 2),
                ops=["+", "-"],
                value_range=(1, 100),
            )
            problem = generate_problem(spec, seed=seed + i)
            problem["split"] = "ood_complexity"
            problems.append(problem)
    
    # OOD by operation types (use ops proposer rarely used)
    if ood_type in ["ops", "all"]:
        rare_ops = ["*", "/"]  # Typically less common
        for i in range(samples_per_type):
            spec = StructureSpec(
                num_ops=random.randint(2, 3),
                ops=rare_ops,
                value_range=(1, 20),  # Smaller values for multiplication
            )
            problem = generate_problem(spec, seed=seed + 1000 + i)
            problem["split"] = "ood_ops"
            problems.append(problem)
    
    # OOD by value range (larger numbers)
    if ood_type in ["values", "all"]:
        high_value_range = (
            int(proposer_stats["value_max"]) + 100,
            int(proposer_stats["value_max"]) + 500
        )
        for i in range(samples_per_type):
            spec = StructureSpec(
                num_ops=random.randint(2, 3),
                ops=["+", "-"],
                value_range=high_value_range,
            )
            problem = generate_problem(spec, seed=seed + 2000 + i)
            problem["split"] = "ood_values"
            problems.append(problem)
    
    return problems


def main():
    parser = argparse.ArgumentParser(description="Generate controlled test sets")
    parser.add_argument("--experiment", type=str, default=None,
                       help="Experiment name to analyze for ID/OOD construction")
    parser.add_argument("--iteration", type=int, default=5,
                       help="Iteration to analyze (default: 5, final)")
    parser.add_argument("--num_id", type=int, default=500,
                       help="Number of ID test samples")
    parser.add_argument("--num_ood", type=int, default=500,
                       help="Number of OOD test samples")
    parser.add_argument("--output", type=str, default=None,
                       help="Output directory")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    
    if args.experiment:
        # Analyze proposer and generate controlled test sets
        print(f"Analyzing proposer distribution from {args.experiment}...")
        stats = analyze_proposer_distribution(args.experiment, args.iteration)
        print(f"Proposer stats: {json.dumps(stats, indent=2)}")
        
        # Generate test sets
        print(f"\nGenerating {args.num_id} ID samples...")
        id_problems = generate_id_test_set(stats, args.num_id, seed=args.seed)
        
        print(f"Generating {args.num_ood} OOD samples...")
        ood_problems = generate_ood_test_set(stats, args.num_ood, seed=args.seed + 1000)
        
        # Save
        output_dir = Path(args.output) if args.output else Path(STORAGE_PATH) / "evaluation" / "controlled"
        output_dir.mkdir(parents=True, exist_ok=True)
        
        with open(output_dir / f"{args.experiment}_id_test.json", "w") as f:
            json.dump(id_problems, f, indent=2)
        
        with open(output_dir / f"{args.experiment}_ood_test.json", "w") as f:
            json.dump(ood_problems, f, indent=2)
        
        with open(output_dir / f"{args.experiment}_proposer_stats.json", "w") as f:
            json.dump(stats, f, indent=2)
        
        print(f"\nSaved to {output_dir}/")
        print(f"  - {args.experiment}_id_test.json ({len(id_problems)} problems)")
        print(f"  - {args.experiment}_ood_test.json ({len(ood_problems)} problems)")
        
        # Summary
        print("\nID distribution:")
        print(f"  Op counts: {Counter(p['structure']['ops'].__len__() for p in id_problems)}")
        
        print("\nOOD distribution:")
        ood_splits = Counter(p['split'] for p in ood_problems)
        print(f"  Splits: {dict(ood_splits)}")
    
    else:
        # Demo: generate sample problems
        print("Demo: generating sample problems")
        for i in range(3):
            spec = StructureSpec(
                num_ops=random.randint(2, 4),
                ops=["+", "-"],
                value_range=(10, 100),
            )
            problem = generate_problem(spec, seed=i)
            print(f"\n--- Problem {i+1} ---")
            print(f"Question: {problem['question']}")
            print(f"Answer: {problem['answer']}")
            print(f"Structure: {problem['structure']}")


if __name__ == "__main__":
    main()
