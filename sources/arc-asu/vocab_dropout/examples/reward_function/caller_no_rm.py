"""
Reward function for proposer — no RM, matching the original R-Zero caller.py.

Format check (question tags + boxed answer) → solver self-consistency scoring
with BLEU-based intra-batch repetition penalty (paper Section 2.2).
Adapted from upstream R-Zero for 2-GPU setup (single vLLM server).
"""

import regex as re
from typing import Dict, List
import json
import os
import time
import random
import requests
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from nltk.translate.bleu_score import SmoothingFunction, sentence_bleu
from sklearn.cluster import AgglomerativeClustering

STORAGE_PATH = os.getenv("STORAGE_PATH")

os.environ["NO_PROXY"] = "0.0.0.0,127.0.0.1"

NUM_VLLM_SERVERS = int(os.getenv("NUM_VLLM_SERVERS", "1"))


def generate_temp_filename(prefix="temp", suffix=".json"):
    timestamp = int(time.time() * 1000)
    rand_part = random.randint(0, 99999)
    return f"{STORAGE_PATH}/temp_results/{prefix}_{timestamp}_{rand_part}{suffix}"


def split_list(lst, n=1):
    k, m = divmod(len(lst), n)
    return [lst[i * k + min(i, m):(i + 1) * k + min(i + 1, m)] for i in range(n)]


_VLLM_PORT_BASE = int(os.environ.get("FLASK_PORT", "5050"))


def fetch(index, i):
    response = requests.get(
        f"http://0.0.0.0:{_VLLM_PORT_BASE + index}/hello?name={i}",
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
        results_file = random_names[i].replace('.json', '_results.json')
        with open(results_file, 'r') as f:
            final_results.extend(json.load(f))

    return final_results


def _bleu_distance_matrix(sentences: List[str]) -> np.ndarray:
    n = len(sentences)
    dist = np.zeros((n, n))
    smoother = SmoothingFunction().method1
    for i in range(n):
        for j in range(i + 1, n):
            ref = [sentences[j].split()]
            hyp = sentences[i].split()
            bleu = sentence_bleu(ref, hyp, smoothing_function=smoother)
            dist[i, j] = dist[j, i] = 1.0 - bleu
    return dist


def _repetition_penalties(questions: List[str], distance_threshold: float = 0.5) -> List[float]:
    """Compute per-question repetition penalty via agglomerative BLEU clustering.

    Penalty = cluster_size / batch_size, matching paper Section 2.2 / Appendix B.4.
    Returns a list of zeros for empty or single-item batches.
    """
    n = len(questions)
    if n == 0:
        return []
    if n == 1:
        return [1.0 / n]

    print(f"[caller_no_rm] Computing repetition penalties for {n} questions...")
    start = time.time()
    dist_mat = _bleu_distance_matrix(questions)
    clustering = AgglomerativeClustering(
        n_clusters=None,
        distance_threshold=distance_threshold,
        metric="precomputed",
        linkage="average",
    )
    labels = clustering.fit_predict(dist_mat)
    print(f"[caller_no_rm] Clustering done in {time.time() - start:.1f}s")

    cluster_sizes = Counter(labels)
    return [cluster_sizes[label] / n for label in labels]


def extract_question(text: str) -> str:
    """Extract question from <question>...</question> tags."""
    match = re.search(r"<question>(.*?)</question>", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""


def extract_answer(text: str) -> str:
    r"""Extract final answer from \boxed{...}."""
    match = re.search(r"\\boxed\{([^}]+)\}", text)
    if match:
        return match.group(1).strip()
    return ""


def compute_score(
    predicts: List[str],
    ground_truths: List[str],
    format_weight: float = 0.1,
    file_path: str = "",
) -> List[Dict[str, float]]:
    """
    Compute reward scores for proposer outputs.

    No RM verification — format check only, then solver self-consistency.
    Matches the original R-Zero caller.py interface.
    """
    print(f"[caller_no_rm] compute_score called with {len(predicts)} predictions")

    results = []
    for predict in predicts:
        question = extract_question(predict)
        answer = extract_answer(predict)
        if question and answer:
            results.append({"question": question, "answer": answer})
        else:
            results.append({"question": "", "answer": ""})

    n_total = len(predicts)
    n_valid = sum(1 for r in results if r["question"])
    print(f"[caller_no_rm] Format check: {n_valid}/{n_total} have question + boxed answer")

    if n_valid > 0:
        final_results = generate_results(results)
    else:
        final_results = results

    questions = [item.get("question", "") for item in final_results]
    penalties = _repetition_penalties(questions)

    scores = []
    for item, penalty in zip(final_results, penalties):
        if item.get("question"):
            uncertainty = min(item["score"], 1 - item["score"])
            overall = max(0.0, uncertainty - penalty)
            scores.append({
                "overall": overall,
                "format": 1.0,
                "accuracy": 1 if item.get("answer") else 0,
            })
        else:
            scores.append({
                "overall": -1,
                "format": 0.0,
                "accuracy": 0,
            })

    print(f"[caller_no_rm] Returning {len(scores)} scores")
    return scores
