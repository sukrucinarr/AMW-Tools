"""
Free-form reward function for proposer (drop-in replacement for caller_dag.py).

The proposer outputs free-form math problems with stated answers.
RM scoring is handled by the solver vLLM server (GPU_INFERENCE) via
its /rm_score endpoint -- no model loading happens here.

Interface matches caller_dag.py:compute_score exactly.
"""

import regex as re
from typing import Dict, List
import json
import os
import time
import random
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

STORAGE_PATH = os.getenv("STORAGE_PATH")
RM_THRESHOLD = float(os.getenv("RM_THRESHOLD", "4.91"))

os.environ["NO_PROXY"] = "0.0.0.0,127.0.0.1"

NUM_VLLM_SERVERS = int(os.getenv("NUM_VLLM_SERVERS", "1"))
RM_SERVER_PORT = 5050


def generate_temp_filename(prefix="temp", suffix=".json"):
    timestamp = int(time.time() * 1000)
    rand_part = random.randint(0, 99999)
    return f"{STORAGE_PATH}/temp_results/{prefix}_{timestamp}_{rand_part}{suffix}"


def split_list(lst, n=4):
    k, m = divmod(len(lst), n)
    return [lst[i * k + min(i, m):(i + 1) * k + min(i + 1, m)] for i in range(n)]


def fetch(index, i):
    response = requests.get(
        f"http://0.0.0.0:{5050 + index}/hello?name={i}",
        timeout=600,
    )
    response.raise_for_status()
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


def score_with_rm_server(pairs: List[dict]) -> List[float]:
    """Score (question, solution) pairs via the vLLM server's /rm_score endpoint."""
    resp = requests.post(
        f"http://0.0.0.0:{RM_SERVER_PORT}/rm_score",
        json={"pairs": pairs},
        timeout=300,
    )
    resp.raise_for_status()
    return resp.json()["scores"]


def extract_question(text: str) -> str:
    """Extract question from <question>...</question> tags."""
    match = re.search(r"<question>(.*?)</question>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def extract_answer(text: str) -> str:
    r"""Extract final answer from \boxed{...} or <answer>...</answer> tags."""
    match = re.search(r"\\boxed\{([^}]+)\}", text)
    if match:
        return match.group(1).strip()
    match = re.search(r"<answer>(.*?)</answer>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def extract_solution(text: str) -> str:
    """Extract the full solution text (everything after the question)."""
    match = re.search(r"</question>(.*)", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text


def format_reward(predict: str) -> float:
    """
    Partial format reward for free-form proposer outputs.

    - 0.33 for having <question>...</question> tags
    - 0.33 for having a solution after the question
    - 0.34 for having a boxed answer
    """
    score = 0.0

    if re.search(r"<question>.*?</question>", predict, re.DOTALL):
        score += 0.33

    solution = extract_solution(predict)
    if solution and len(solution) > 20:
        score += 0.33

    if extract_answer(predict):
        score += 0.34

    return score


def compute_score(
    predicts: List[str],
    ground_truths: List[str],
    format_weight: float = 0.1,
    file_path: str = "",
    require_structure: bool = True,
) -> List[Dict[str, float]]:
    """
    Compute reward scores for proposer outputs using RM-based verification.

    The proposer generates free-form problems with stated answers.
    The RM (running on the solver vLLM server) scores each (question,
    solution) pair; scores above the calibrated threshold are accepted.

    Returns list of dicts with "overall", "format", "accuracy", "verified" keys.
    """
    print(f"[RM] compute_score called with {len(predicts)} predictions")

    results = []
    rm_pairs = []
    rm_indices = []

    for i, predict in enumerate(predicts):
        question = extract_question(predict)
        answer = extract_answer(predict)
        solution = extract_solution(predict)

        if not question or not answer:
            results.append({
                "question": "",
                "answer": "",
                "verification_failed": True,
                "verification_reason": "missing_question_or_answer",
            })
            continue

        results.append({
            "question": question,
            "answer": answer,
            "solution": solution,
            "_pending_rm": True,
        })
        rm_pairs.append({"question": question, "solution": solution})
        rm_indices.append(i)

    n_total = len(predicts)
    n_format_ok = len(rm_pairs)
    print(f"[RM] Format check: {n_format_ok}/{n_total} have question + answer")

    if rm_pairs:
        print(f"[RM] Scoring {len(rm_pairs)} pairs via server...")
        rm_scores = score_with_rm_server(rm_pairs)
        print(f"[RM] Scoring complete. min={min(rm_scores):.2f}, "
              f"max={max(rm_scores):.2f}, mean={sum(rm_scores)/len(rm_scores):.2f}")

        for idx, rm_score in zip(rm_indices, rm_scores):
            if rm_score < RM_THRESHOLD:
                results[idx] = {
                    "question": "",
                    "answer": "",
                    "verification_failed": True,
                    "verification_reason": f"rm_below_threshold ({rm_score:.2f} < {RM_THRESHOLD})",
                }
            else:
                results[idx].pop("_pending_rm", None)
                results[idx]["rm_score"] = rm_score

    n_rm_pass = sum(1 for r in results if r.get("question") and not r.get("verification_failed"))
    print(f"[RM] Verification: {n_rm_pass}/{n_total} accepted ({100 * n_rm_pass / n_total:.1f}%)")

    failure_reasons = {}
    for r in results:
        reason = r.get("verification_reason", "")
        if reason:
            failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
    if failure_reasons:
        print(f"[RM] Failure reasons: {failure_reasons}")

    try:
        stats_file = f"{STORAGE_PATH}/verification_stats.jsonl"
        stats = {
            "timestamp": time.time(),
            "format": "rm",
            "n_rm_pass": n_rm_pass,
            "n_format_ok": n_format_ok,
            "n_total": n_total,
            "rm_threshold": RM_THRESHOLD,
            "accept_rate": n_rm_pass / n_total if n_total > 0 else 0,
            "failure_reasons": failure_reasons,
        }
        with open(stats_file, "a") as f:
            f.write(json.dumps(stats) + "\n")
    except Exception as e:
        print(f"[RM] Failed to save stats: {e}")

    # Send valid results to solver
    valid_results = [r for r in results if r.get("question") and not r.get("verification_failed")]

    print(f"[RM] Sending {len(valid_results)} questions to solver...")
    if valid_results:
        solver_input = [{"question": r["question"], "answer": r["answer"]} for r in valid_results]
        final_results = generate_results(solver_input)
    else:
        final_results = []
    print(f"[RM] Got {len(final_results)} results from solver")

    # Reconstruct scores
    FORMAT_REWARD_WEIGHT = 0.3
    scores = []
    valid_idx = 0

    for i, r in enumerate(results):
        if r.get("question") and not r.get("verification_failed"):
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
            fmt_score = format_reward(predicts[i])
            partial_reward = -1.0 + (1.0 + FORMAT_REWARD_WEIGHT) * fmt_score
            scores.append({
                "overall": partial_reward,
                "format": fmt_score,
                "accuracy": 0,
                "verified": 0,
            })

    print(f"[RM] Returning {len(scores)} scores")
    return scores
