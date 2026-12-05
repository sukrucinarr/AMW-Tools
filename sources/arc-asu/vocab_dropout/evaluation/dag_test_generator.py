#!/usr/bin/env python3
"""
DAG-based Test Set Generator

Generates math word problems with DAG structures for controlled evaluation.
Similar to controlled_test_generator.py but using the new DAG format.

This allows us to construct ID and OOD test sets with:
- Guaranteed correct answers (computed from structure)
- Fine-grained complexity control
- Multi-entity problems
- Multiplication and division
"""

import argparse
import json
import os
import random
import sys
import ast
import operator
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from collections import Counter

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


# Inline DAG evaluator (to avoid import issues)
SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}

def _eval_node(node):
    if isinstance(node, ast.Num):
        return node.n
    elif isinstance(node, ast.Constant):
        return node.value
    elif isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        op_func = SAFE_OPS.get(type(node.op))
        if op_func is None:
            raise ValueError(f"Unsupported op: {type(node.op)}")
        return op_func(left, right)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand)
    elif isinstance(node, ast.Expression):
        return _eval_node(node.body)
    else:
        raise ValueError(f"Unsupported node: {type(node)}")

def safe_eval_expr(expr, env):
    for var_name in sorted(env.keys(), key=len, reverse=True):
        expr = re.sub(rf'\b{re.escape(var_name)}\b', str(env[var_name]), expr)
    tree = ast.parse(expr, mode='eval')
    return _eval_node(tree)

def evaluate_structure(structure):
    """Evaluate structure, return (is_valid, answer, reason)."""
    if not isinstance(structure, dict) or "vars" not in structure or "query" not in structure:
        return False, None, "invalid_structure"
    
    vars_def = structure["vars"]
    query = structure["query"]
    env = {}
    
    for var_name, var_value in vars_def.items():
        try:
            if isinstance(var_value, (int, float)):
                env[var_name] = float(var_value)
            else:
                result = safe_eval_expr(var_value, env)
                env[var_name] = result
        except Exception as e:
            return False, None, f"eval_error: {e}"
    
    answer = env.get(query)
    if answer is not None and abs(answer - round(answer)) < 1e-9:
        answer = int(round(answer))
    
    return True, answer, "ok"


# Templates for problem generation
SCENARIO_TEMPLATES = [
    {
        "context": "bakery",
        "entities": ["cupcakes", "cookies", "pastries"],
        "containers": ["trays", "boxes", "bags"],
        "actor": "baker",
        "verbs": {
            "start": "has",
            "add": "bakes",
            "remove": "sells",
            "multiply": "packs into",
        },
    },
    {
        "context": "farm",
        "entities": ["apples", "oranges", "eggs"],
        "containers": ["trees", "baskets", "crates"],
        "actor": "farmer",
        "verbs": {
            "start": "has",
            "add": "harvests",
            "remove": "sells",
            "multiply": "collects from",
        },
    },
    {
        "context": "school",
        "entities": ["students", "books", "pencils"],
        "containers": ["classrooms", "shelves", "boxes"],
        "actor": "teacher",
        "verbs": {
            "start": "has",
            "add": "receives",
            "remove": "distributes",
            "multiply": "assigns to",
        },
    },
    {
        "context": "zoo",
        "entities": ["lions", "tigers", "elephants"],
        "containers": ["enclosures", "sections", "areas"],
        "actor": "zookeeper",
        "verbs": {
            "start": "cares for",
            "add": "receives",
            "remove": "transfers",
            "multiply": "feeds",
        },
    },
    {
        "context": "library",
        "entities": ["books", "magazines", "DVDs"],
        "containers": ["shelves", "sections", "racks"],
        "actor": "librarian",
        "verbs": {
            "start": "has",
            "add": "receives",
            "remove": "lends out",
            "multiply": "organizes into",
        },
    },
]


@dataclass
class DAGSpec:
    """Specification for generating a DAG problem."""
    num_ops: int                    # Number of computed variables
    allowed_ops: List[str]          # +, -, *, /
    value_range: Tuple[int, int]    # (min, max) for constants
    require_multiplication: bool = False
    require_division: bool = False
    multi_entity: bool = False      # Use multiple entity types
    
    def to_dict(self) -> Dict:
        return {
            "num_ops": self.num_ops,
            "allowed_ops": self.allowed_ops,
            "value_range": list(self.value_range),
            "require_multiplication": self.require_multiplication,
            "require_division": self.require_division,
            "multi_entity": self.multi_entity,
        }


def generate_simple_problem(spec: DAGSpec, seed: Optional[int] = None) -> Dict:
    """
    Generate a simple linear DAG problem (rate problems).
    
    Pattern: initial * rate - adjustment = result
    """
    if seed is not None:
        random.seed(seed)
    
    template = random.choice(SCENARIO_TEMPLATES)
    entity = random.choice(template["entities"])
    container = random.choice(template["containers"])
    actor = template["actor"]
    
    # Generate values ensuring positive results
    containers_count = random.randint(max(2, spec.value_range[0] // 10), min(10, spec.value_range[1] // 10))
    per_container = random.randint(max(2, spec.value_range[0] // 5), min(20, spec.value_range[1] // 5))
    initial = containers_count * per_container
    
    adjustment = random.randint(1, max(1, initial // 3))
    
    # Build structure
    vars_dict = {
        f"num_{container}": containers_count,
        f"{entity}_per_{container[:-1]}": per_container,  # Remove plural 's'
        f"total_{entity}": f"num_{container} * {entity}_per_{container[:-1]}",
    }
    
    if random.random() < 0.5:
        vars_dict["sold"] = adjustment
        vars_dict[f"remaining_{entity}"] = f"total_{entity} - sold"
        query = f"remaining_{entity}"
    else:
        vars_dict["received"] = adjustment
        vars_dict[f"final_{entity}"] = f"total_{entity} + received"
        query = f"final_{entity}"
    
    structure = {"vars": vars_dict, "query": query}
    
    # Compute answer
    is_valid, answer, reason = evaluate_structure(structure)
    
    # Generate narrative
    sentences = []
    sentences.append(f"A {actor} has {containers_count} {container}.")
    sentences.append(f"Each {container[:-1]} contains {per_container} {entity}.")
    
    if "sold" in vars_dict:
        sentences.append(f"The {actor} {template['verbs']['remove']} {adjustment} {entity}.")
        sentences.append(f"How many {entity} does the {actor} have now?")
    else:
        sentences.append(f"The {actor} {template['verbs']['add']} {adjustment} more {entity}.")
        sentences.append(f"How many {entity} does the {actor} have in total?")
    
    question = " ".join(sentences)
    
    return {
        "question": question,
        "answer": answer,
        "structure": structure,
        "spec": spec.to_dict(),
        "template": template["context"],
    }


def generate_multi_entity_problem(spec: DAGSpec, seed: Optional[int] = None) -> Dict:
    """
    Generate a multi-entity DAG problem.
    
    Pattern: entity1 + entity2 + entity3 = total
    """
    if seed is not None:
        random.seed(seed)
    
    template = random.choice(SCENARIO_TEMPLATES)
    entities = random.sample(template["entities"], min(3, len(template["entities"])))
    locations = ["location_A", "location_B"]
    actor = template["actor"]
    
    vars_dict = {}
    
    # Generate values for each entity at each location
    totals_by_location = []
    for loc in locations:
        loc_vars = []
        for ent in entities:
            var_name = f"{ent}_{loc}"
            value = random.randint(spec.value_range[0], spec.value_range[1])
            vars_dict[var_name] = value
            loc_vars.append(var_name)
        
        # Total for this location
        total_var = f"total_{loc}"
        vars_dict[total_var] = " + ".join(loc_vars)
        totals_by_location.append(total_var)
    
    # Grand total
    vars_dict["grand_total"] = " + ".join(totals_by_location)
    query = "grand_total"
    
    structure = {"vars": vars_dict, "query": query}
    
    # Compute answer
    is_valid, answer, reason = evaluate_structure(structure)
    
    # Generate narrative
    sentences = []
    for loc in locations:
        loc_name = loc.replace("_", " ").title()
        parts = []
        for ent in entities:
            var_name = f"{ent}_{loc}"
            parts.append(f"{vars_dict[var_name]} {ent}")
        sentences.append(f"{loc_name} has {', '.join(parts[:-1])}, and {parts[-1]}.")
    
    sentences.append(f"How many animals are there in total across both locations?")
    
    question = " ".join(sentences)
    
    return {
        "question": question,
        "answer": answer,
        "structure": structure,
        "spec": spec.to_dict(),
        "template": template["context"],
    }


def generate_division_problem(spec: DAGSpec, seed: Optional[int] = None) -> Dict:
    """
    Generate a problem involving division.
    
    Pattern: total / groups = per_group, then some additional operation
    """
    if seed is not None:
        random.seed(seed)
    
    template = random.choice(SCENARIO_TEMPLATES)
    entity = random.choice(template["entities"])
    actor = template["actor"]
    
    # Generate values that divide evenly
    divisor = random.randint(2, 12)
    quotient = random.randint(spec.value_range[0] // divisor, spec.value_range[1] // divisor)
    total = divisor * quotient
    
    # Additional operation
    multiplier = random.randint(2, 5)
    
    vars_dict = {
        f"total_{entity}": total,
        "num_groups": divisor,
        f"{entity}_per_group": f"total_{entity} / num_groups",
        "groups_selected": multiplier,
        f"selected_{entity}": f"{entity}_per_group * groups_selected",
    }
    
    query = f"selected_{entity}"
    structure = {"vars": vars_dict, "query": query}
    
    # Compute answer
    is_valid, answer, reason = evaluate_structure(structure)
    
    # Generate narrative
    sentences = [
        f"A {actor} has {total} {entity} in total.",
        f"They divide the {entity} equally into {divisor} groups.",
        f"A customer buys {multiplier} groups.",
        f"How many {entity} did the customer get?",
    ]
    
    question = " ".join(sentences)
    
    return {
        "question": question,
        "answer": answer,
        "structure": structure,
        "spec": spec.to_dict(),
        "template": template["context"],
    }


def generate_problem(spec: DAGSpec, seed: Optional[int] = None) -> Dict:
    """Generate a problem based on spec."""
    if spec.require_division:
        return generate_division_problem(spec, seed)
    elif spec.multi_entity:
        return generate_multi_entity_problem(spec, seed)
    else:
        return generate_simple_problem(spec, seed)


def generate_id_test_set(num_samples: int, seed: int = 42) -> List[Dict]:
    """Generate in-distribution test set (moderate complexity)."""
    random.seed(seed)
    
    problems = []
    for i in range(num_samples):
        spec = DAGSpec(
            num_ops=random.randint(2, 4),
            allowed_ops=["+", "-", "*"],
            value_range=(5, 50),
            require_multiplication=True,
        )
        problem = generate_problem(spec, seed=seed + i)
        problem["split"] = "id"
        problems.append(problem)
    
    return problems


def generate_ood_test_set(num_samples: int, seed: int = 43) -> List[Dict]:
    """Generate out-of-distribution test set (higher complexity)."""
    random.seed(seed)
    
    problems = []
    samples_per_type = num_samples // 3
    
    # OOD: Division problems
    for i in range(samples_per_type):
        spec = DAGSpec(
            num_ops=random.randint(3, 5),
            allowed_ops=["+", "-", "*", "/"],
            value_range=(10, 100),
            require_division=True,
        )
        problem = generate_problem(spec, seed=seed + i)
        problem["split"] = "ood_division"
        problems.append(problem)
    
    # OOD: Multi-entity problems
    for i in range(samples_per_type):
        spec = DAGSpec(
            num_ops=random.randint(4, 6),
            allowed_ops=["+", "-"],
            value_range=(10, 50),
            multi_entity=True,
        )
        problem = generate_problem(spec, seed=seed + 1000 + i)
        problem["split"] = "ood_multi_entity"
        problems.append(problem)
    
    # OOD: Large values
    for i in range(samples_per_type):
        spec = DAGSpec(
            num_ops=random.randint(2, 4),
            allowed_ops=["+", "-", "*"],
            value_range=(100, 500),
            require_multiplication=True,
        )
        problem = generate_problem(spec, seed=seed + 2000 + i)
        problem["split"] = "ood_large_values"
        problems.append(problem)
    
    return problems


def main():
    parser = argparse.ArgumentParser(description="Generate DAG-based test sets")
    parser.add_argument("--num_id", type=int, default=200, help="Number of ID samples")
    parser.add_argument("--num_ood", type=int, default=200, help="Number of OOD samples")
    parser.add_argument("--output", type=str, default=None, help="Output directory")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    
    print(f"Generating {args.num_id} ID samples...")
    id_problems = generate_id_test_set(args.num_id, seed=args.seed)
    
    print(f"Generating {args.num_ood} OOD samples...")
    ood_problems = generate_ood_test_set(args.num_ood, seed=args.seed + 1000)
    
    # Save
    output_dir = Path(args.output) if args.output else Path(STORAGE_PATH) / "evaluation" / "dag_controlled"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    with open(output_dir / "dag_id_test.json", "w") as f:
        json.dump(id_problems, f, indent=2)
    
    with open(output_dir / "dag_ood_test.json", "w") as f:
        json.dump(ood_problems, f, indent=2)
    
    print(f"\nSaved to {output_dir}/")
    print(f"  - dag_id_test.json ({len(id_problems)} problems)")
    print(f"  - dag_ood_test.json ({len(ood_problems)} problems)")
    
    # Show examples
    print("\nExample ID problem:")
    ex = id_problems[0]
    print(f"  Question: {ex['question']}")
    print(f"  Answer: {ex['answer']}")
    print(f"  Structure: {json.dumps(ex['structure'], indent=4)}")
    
    print("\nExample OOD (division) problem:")
    ex = [p for p in ood_problems if p['split'] == 'ood_division'][0]
    print(f"  Question: {ex['question']}")
    print(f"  Answer: {ex['answer']}")
    print(f"  Structure: {json.dumps(ex['structure'], indent=4)}")


if __name__ == "__main__":
    main()
