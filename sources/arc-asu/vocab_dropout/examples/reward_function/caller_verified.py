# Copyright 2024 Bytedance Ltd. and/or its affiliates
# Modified to include structure verification for guaranteed correctness

import regex as re
from typing import Dict, List
import json
from mathruler.grader import extract_boxed_content, grade_answer
import os
import time
import random
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

# Import structure verifier - use absolute import for Ray compatibility
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from structure_verifier import verify_structure, extract_structure

STORAGE_PATH = os.getenv("STORAGE_PATH")


def generate_temp_filename(prefix="temp", suffix=".json"):
    timestamp = int(time.time() * 1000) 
    rand_part = random.randint(0, 99999)
    return f"{STORAGE_PATH}/temp_results/{prefix}_{timestamp}_{rand_part}{suffix}"


def split_list(lst, n=4):
    k, m = divmod(len(lst), n)
    return [lst[i*k + min(i, m):(i+1)*k + min(i+1, m)] for i in range(n)]


os.environ["NO_PROXY"] = "0.0.0.0,127.0.0.1"

# Number of vLLM servers - use 1 for 2-GPU setup, 4 for multi-GPU
NUM_VLLM_SERVERS = int(os.getenv("NUM_VLLM_SERVERS", "1"))


def fetch(index, i):
    response = requests.get(f"http://0.0.0.0:{5000+index}/hello?name={i}")
    print(response)
    return True


def generate_results(data):
    n_servers = NUM_VLLM_SERVERS
    datas = split_list(data, n_servers)
    
    # Ensure temp_results directory exists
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


def format_reward(predict: str) -> float:
    """Original format reward for solver (think + boxed)."""
    pattern = re.compile(r"<think>.*</think>.*\\boxed\{.*\}.*", re.DOTALL)
    format_match = re.fullmatch(pattern, predict)
    return 1.0 if format_match else 0.0


def questioner_format_reward(predict: str) -> float:
    """
    Compute partial format reward for questioner outputs.
    
    Rewards each correctly formatted component:
    - 0.2 for having <question>...</question> tags
    - 0.2 for having \boxed{...} 
    - 0.2 for having <structure>...</structure> tags
    - 0.2 for having valid JSON in structure
    - 0.2 for structure being mathematically correct
    
    Total: 0.0 to 1.0
    """
    score = 0.0
    
    # Check for <question> tags
    if re.search(r"<question>.*?</question>", predict, re.DOTALL):
        score += 0.2
    
    # Check for \boxed{}
    if re.search(r"\\boxed\{.*?\}", predict, re.DOTALL):
        score += 0.2
    
    # Check for <structure> tags
    structure_match = re.search(r"<structure>(.*?)</structure>", predict, re.DOTALL)
    if structure_match:
        score += 0.2
        
        # Check for valid JSON in structure
        try:
            structure_text = structure_match.group(1).strip()
            structure_data = json.loads(structure_text)
            
            # Valid JSON
            if isinstance(structure_data, dict):
                score += 0.2
                
                # Check if structure is mathematically correct
                if all(k in structure_data for k in ["values", "ops", "result"]):
                    try:
                        values = structure_data["values"]
                        ops = structure_data["ops"]
                        result = structure_data["result"]
                        
                        # Compute expected result
                        if len(values) >= 1 and len(ops) == len(values) - 1:
                            computed = float(values[0])
                            for i, op in enumerate(ops):
                                v = float(values[i + 1])
                                if op == "+":
                                    computed += v
                                elif op == "-":
                                    computed -= v
                                elif op == "*":
                                    computed *= v
                                elif op == "/":
                                    computed = computed / v if v != 0 else float('inf')
                            
                            # Check if computed matches stated result
                            if abs(computed - float(result)) < 1e-6:
                                score += 0.2
                    except (ValueError, TypeError, IndexError, ZeroDivisionError):
                        pass
        except (json.JSONDecodeError, AttributeError):
            pass
    
    return score


def accuracy_reward(predict: str, ground_truth: str) -> float:
    answer = extract_boxed_content(predict)
    return 1.0 if grade_answer(answer, ground_truth) else 0.0


def compute_score(
    predicts: List[str], 
    ground_truths: List[str], 
    format_weight: float = 0.1, 
    file_path: str = "",
    require_structure: bool = True  # NEW: Enable structure verification
) -> List[Dict[str, float]]:
    """
    Compute reward scores for proposer outputs.
    
    With require_structure=True:
    - Outputs must include valid <structure> annotations
    - Structure must match stated answer (symbolic verification)
    - Invalid structures receive reward = -1
    - Valid structures proceed to solver evaluation
    
    This guarantees correctness: only mathematically valid problems
    are sent to the solver.
    """
    results = []
    verification_results = []  # Track verification for logging
    
    with open('test.json', 'w') as f:
        json.dump(predicts, f, indent=4)
    
    for i in range(len(predicts)):
        questions = re.findall(r"<question>(.*?)</question>", predicts[i], re.DOTALL)
        answers = extract_boxed_content(predicts[i])
        
        if questions and answers:
            try:
                question = questions[-1].strip()
                answer = answers[-1].strip()
                
                # NEW: Verify structure if required
                if require_structure:
                    is_valid, reason = verify_structure(predicts[i], answer)
                    verification_results.append({
                        "index": i,
                        "valid": is_valid,
                        "reason": reason,
                        "has_structure": extract_structure(predicts[i]) is not None
                    })
                    
                    if not is_valid:
                        # Invalid structure: don't send to solver, mark as failed
                        results.append({
                            "question": "",  # Empty = will get -1 reward
                            "answer": "",
                            "verification_failed": True,
                            "verification_reason": reason
                        })
                        continue
                
                # Valid structure (or verification disabled): proceed normally
                results.append({"question": question, "answer": answer})
                
            except Exception as e:
                results.append({"question": "", "answer": "", "error": str(e)})
        else:
            results.append({"question": "", "answer": ""})
    
    # Log verification stats
    if require_structure and verification_results:
        n_valid = sum(1 for v in verification_results if v["valid"])
        n_total = len(verification_results)
        n_with_structure = sum(1 for v in verification_results if v["has_structure"])
        print(f"[Verification] {n_valid}/{n_total} valid ({100*n_valid/n_total:.1f}%), "
              f"{n_with_structure}/{n_total} have structure")
        
        # Log failure reasons
        failure_reasons = {}
        for v in verification_results:
            if not v["valid"]:
                reason = v["reason"]
                failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
        if failure_reasons:
            print(f"[Verification] Failure reasons: {failure_reasons}")
        
        # Save verification stats to file for analysis
        try:
            stats_file = f"{STORAGE_PATH}/verification_stats.jsonl"
            import time
            stats = {
                "timestamp": time.time(),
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
            print(f"[Verification] Failed to save stats: {e}")
    
    # Only send valid results to solver
    valid_results = [r for r in results if r.get("question")]
    
    if valid_results:
        final_results = generate_results(valid_results)
    else:
        final_results = []
    
    # Reconstruct scores, inserting partial format reward for invalid results
    # This incentivizes the model to at least get the format right
    FORMAT_REWARD_WEIGHT = 0.3  # Weight for format reward in invalid cases
    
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
                    "verified": 1  # Use 0/1 instead of bool for numpy compatibility
                })
            else:
                scores.append({"overall": -1, "format": 0, "accuracy": 0, "verified": 0})
            valid_idx += 1
        else:
            # Invalid result: give partial credit based on format reward
            # This helps the model learn the correct format even when verification fails
            format_score = questioner_format_reward(predicts[i])
            
            # Scale format reward: 0 to FORMAT_REWARD_WEIGHT instead of -1
            # Full format (1.0) -> FORMAT_REWARD_WEIGHT (0.3)
            # No format (0.0) -> -1
            # This creates a gradient from -1 to 0.3 based on format compliance
            partial_reward = -1.0 + (1.0 + FORMAT_REWARD_WEIGHT) * format_score
            
            scores.append({
                "overall": partial_reward,
                "format": format_score,
                "accuracy": 0,
                "verified": 0  # Use 0/1 instead of bool for numpy compatibility
            })
    
    return scores
