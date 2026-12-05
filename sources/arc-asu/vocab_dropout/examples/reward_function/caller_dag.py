"""
DAG-based reward function for proposer (drop-in replacement for caller_verified.py).

Key difference from caller_verified.py:
- The proposer outputs a DAG structure (vars + query), NOT a stated answer
- We compute the ground truth from the structure (no LLM math needed)
- This eliminates the 0% valid rate caused by models failing at arithmetic

Interface matches caller_verified.py:compute_score exactly so it can be swapped
in the training config with no other changes.
"""

import regex as re
from typing import Dict, List
import json
import os
import time
import random
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dag_evaluator import (
    extract_dag_structure,
    evaluate_structure,
    compute_complexity,
    verify_and_compute,
)

STORAGE_PATH = os.getenv("STORAGE_PATH")


def generate_temp_filename(prefix="temp", suffix=".json"):
    timestamp = int(time.time() * 1000)
    rand_part = random.randint(0, 99999)
    return f"{STORAGE_PATH}/temp_results/{prefix}_{timestamp}_{rand_part}{suffix}"


def split_list(lst, n=4):
    k, m = divmod(len(lst), n)
    return [lst[i * k + min(i, m):(i + 1) * k + min(i + 1, m)] for i in range(n)]


os.environ["NO_PROXY"] = "0.0.0.0,127.0.0.1"

NUM_VLLM_SERVERS = int(os.getenv("NUM_VLLM_SERVERS", "1"))


def fetch(index, i):
    response = requests.get(f"http://0.0.0.0:{5000 + index}/hello?name={i}")
    print(response)
    return True


def generate_results(data):
    """Send valid questions to solver vLLM server(s) for evaluation."""
    n_servers = NUM_VLLM_SERVERS
    datas = split_list(data, n_servers)

    temp_dir = f"{STORAGE_PATH}/temp_results"
    os.makedirs(temp_dir, exist_ok=True)

    random_names = [generate_temp_filename(prefix=f"temp_{i}", suffix=".json") for i in range(n_servers)]
    for i in range(n_servers):
        with open(random_names[i], 'w') as f:
            json.dump(datas[i], f, indent=4)

    final_results = []
    with ThreadPoolExecutor(max_workers=n_servers) as executor:
        futures = [executor.submit(fetch, i, random_names[i]) for i in range(n_servers)]
        for future in as_completed(futures):
            print(future.result())

    for i in range(n_servers):
        with open(random_names[i].replace('.json', '_results.json'), 'r') as f:
            final_results.extend(json.load(f))

    return final_results


def extract_question(text: str) -> str:
    """Extract question from <question>...</question> tags."""
    match = re.search(r"<question>(.*?)</question>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def format_reward(predict: str) -> float:
    """
    Partial format reward for DAG-based proposer outputs.

    Rewards each correctly formatted component:
    - 0.25 for having <question>...</question> tags
    - 0.25 for having <structure>...</structure> tags
    - 0.25 for having valid JSON in structure
    - 0.25 for structure having required fields (vars + query)

    Total: 0.0 to 1.0
    """
    score = 0.0

    if re.search(r"<question>.*?</question>", predict, re.DOTALL):
        score += 0.25

    structure_match = re.search(r"<structure>(.*?)</structure>", predict, re.DOTALL)
    if structure_match:
        score += 0.25

        try:
            structure_text = structure_match.group(1).strip()
            structure_data = json.loads(structure_text)

            if isinstance(structure_data, dict):
                score += 0.25

                if "vars" in structure_data and "query" in structure_data:
                    score += 0.25
        except (json.JSONDecodeError, AttributeError):
            pass

    return score


def compute_score(
    predicts: List[str],
    ground_truths: List[str],
    format_weight: float = 0.1,
    file_path: str = "",
    require_structure: bool = True,
) -> List[Dict[str, float]]:
    """
    Compute reward scores for proposer outputs using DAG evaluation.

    Key difference from caller_verified.py:
    - We compute the answer FROM the structure (no model arithmetic needed)
    - The proposer never needs to state \boxed{answer}
    - Valid rate is much higher because we only check structural validity

    Returns list of dicts with "overall", "format", "accuracy", "verified" keys.
    """
    results = []
    verification_results = []

    for i in range(len(predicts)):
        question = extract_question(predicts[i])

        if not question:
            results.append({
                "question": "",
                "answer": "",
                "verification_failed": True,
                "verification_reason": "no_question_tags",
            })
            verification_results.append({
                "index": i,
                "valid": False,
                "reason": "no_question_tags",
                "has_structure": False,
            })
            continue

        # Extract and evaluate DAG structure
        is_valid, computed_answer, reason = verify_and_compute(predicts[i])

        verification_results.append({
            "index": i,
            "valid": is_valid,
            "reason": reason,
            "has_structure": extract_dag_structure(predicts[i]) is not None,
        })

        if not is_valid:
            results.append({
                "question": "",
                "answer": "",
                "verification_failed": True,
                "verification_reason": reason,
            })
            continue

        # Convert computed answer to string for solver evaluation
        answer_str = str(computed_answer)
        if isinstance(computed_answer, float) and computed_answer == int(computed_answer):
            answer_str = str(int(computed_answer))

        results.append({"question": question, "answer": answer_str})

    # Log verification stats
    if verification_results:
        n_valid = sum(1 for v in verification_results if v["valid"])
        n_total = len(verification_results)
        n_with_structure = sum(1 for v in verification_results if v["has_structure"])
        print(f"[DAG Verification] {n_valid}/{n_total} valid ({100 * n_valid / n_total:.1f}%), "
              f"{n_with_structure}/{n_total} have structure")

        failure_reasons = {}
        for v in verification_results:
            if not v["valid"]:
                reason = v["reason"]
                failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
        if failure_reasons:
            print(f"[DAG Verification] Failure reasons: {failure_reasons}")

        # Save verification stats
        try:
            stats_file = f"{STORAGE_PATH}/verification_stats.jsonl"
            stats = {
                "timestamp": time.time(),
                "format": "dag",
                "n_valid": n_valid,
                "n_total": n_total,
                "n_with_structure": n_with_structure,
                "valid_rate": n_valid / n_total if n_total > 0 else 0,
                "structure_rate": n_with_structure / n_total if n_total > 0 else 0,
                "failure_reasons": failure_reasons,
            }
            with open(stats_file, "a") as f:
                f.write(json.dumps(stats) + "\n")
        except Exception as e:
            print(f"[DAG Verification] Failed to save stats: {e}")

    # Send valid results to solver
    valid_results = [r for r in results if r.get("question")]

    if valid_results:
        final_results = generate_results(valid_results)
    else:
        final_results = []

    # Reconstruct scores
    FORMAT_REWARD_WEIGHT = 0.3

    scores = []
    valid_idx = 0
    for i, r in enumerate(results):
        if r.get("question"):
            # Valid result: use solver score
            if valid_idx < len(final_results):
                item = final_results[valid_idx]
                score = min(item["score"], 1 - item["score"]) if item.get('question') else -1
                scores.append({
                    "overall": score,
                    "format": 1.0,
                    "accuracy": 1 if item.get('solver_answer') or item.get('answer') else 0,
                    "verified": 1,
                })
            else:
                scores.append({"overall": -1, "format": 0, "accuracy": 0, "verified": 0})
            valid_idx += 1
        else:
            # Invalid result: partial credit based on format
            fmt_score = format_reward(predicts[i])
            partial_reward = -1.0 + (1.0 + FORMAT_REWARD_WEIGHT) * fmt_score
            scores.append({
                "overall": partial_reward,
                "format": fmt_score,
                "accuracy": 0,
                "verified": 0,
            })

    return scores
