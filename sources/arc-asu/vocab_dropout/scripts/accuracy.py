#!/usr/bin/env python3
"""Calculate accuracy from all evaluation results."""

import json
import os
from pathlib import Path

# Use STORAGE_PATH env var or default to artifacts directory
storage_path = os.getenv("STORAGE_PATH", Path(__file__).parent.parent / "artifacts")
eval_dir = Path(storage_path) / "evaluation"

# Collect all results
results_by_model = {}

for model_dir in sorted(eval_dir.iterdir()):
    if not model_dir.is_dir():
        continue
    
    # Extract model name from directory (handle various path encodings)
    name = model_dir.name
    # Remove common path prefixes that get encoded
    for prefix in [p for p in [__import__("os").getenv("MODEL_NAME_PREFIX","")] if p]:
        name = name.replace(prefix, "")
    name = name.replace("_global_step_20_actor_huggingface", "").replace("_actor_huggingface", "")
    
    results_by_model[name] = {}
    
    for results_file in sorted(model_dir.glob("results_*.json")):
        dataset = results_file.stem.replace("results_", "")
        
        with open(results_file) as f:
            results = json.load(f)
        
        correct = sum(1 for r in results if r.get("score") == 1)
        total = len(results)
        accuracy = correct / total * 100 if total > 0 else 0
        
        results_by_model[name][dataset] = (accuracy, correct, total)

# Get all datasets
all_datasets = sorted(set(d for m in results_by_model.values() for d in m.keys()))

# Print header
header = f"{'Model':<25}" + "".join(f"{d:>15}" for d in all_datasets)
print(header)
print("-" * len(header))

# Print each model
for model in sorted(results_by_model.keys()):
    row = f"{model:<25}"
    for dataset in all_datasets:
        if dataset in results_by_model[model]:
            acc, correct, total = results_by_model[model][dataset]
            row += f"{acc:>14.2f}%"
        else:
            row += f"{'N/A':>15}"
    print(row)


