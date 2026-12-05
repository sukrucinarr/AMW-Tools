# Copyright 2024 Bytedance Ltd. and/or its affiliates
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
2-GPU version of the reward function.
Uses a single vLLM server instead of 4 parallel servers.
"""

import regex as re
from typing import Dict, List
import json
from mathruler.grader import extract_boxed_content, grade_answer
import os
import time
import random
import requests

from collections import Counter
from nltk.translate.bleu_score import sentence_bleu, SmoothingFunction
from sklearn.cluster import AgglomerativeClustering
import numpy as np

STORAGE_PATH = os.getenv("STORAGE_PATH", "/tmp")

def _bleu_distance_matrix(sentences):
    """Compute pairwise BLEU-based distance matrix for clustering."""
    n = len(sentences)
    dist = np.zeros((n, n))
    smoother = SmoothingFunction().method1
    for i in range(n):
        for j in range(i, n):
            if i == j:
                score = 1.0
            else:
                ref = [sentences[j].split()]
                hyp = sentences[i].split()
                score = sentence_bleu(ref, hyp, smoothing_function=smoother)
            dist[i, j] = dist[j, i] = 1 - score
    return dist

def cluster_share_per_problem(
        problems,
        distance_threshold: float = 0.5,
        linkage: str = "average"):
    """
    Cluster similar questions and return the proportion of each cluster.
    Used as repetition penalty - questions in larger clusters get penalized.
    """
    if not problems:
        return []
    
    # Filter out empty problems
    valid_problems = [p for p in problems if p and len(p.strip()) > 0]
    if len(valid_problems) < 2:
        return [0.0] * len(problems)
    
    print(f'[cluster] Starting clustering of {len(valid_problems)} problems...')
    start_time = time.time()
    
    try:
        dist_mat = _bleu_distance_matrix(valid_problems)
        
        clustering = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=distance_threshold,
            metric="precomputed",
            linkage=linkage
        )
        labels = clustering.fit_predict(dist_mat)
        print(f'[cluster] Clustering complete in {time.time() - start_time:.2f}s')
        
        total = len(valid_problems)
        cluster_size = Counter(labels)
        cluster_ratio = {lab: sz / total for lab, sz in cluster_size.items()}
        
        # Map back to original list (including empty problems)
        proportions = []
        valid_idx = 0
        for p in problems:
            if p and len(p.strip()) > 0:
                proportions.append(cluster_ratio[labels[valid_idx]])
                valid_idx += 1
            else:
                proportions.append(1.0)  # Max penalty for empty
        
        return proportions
    except Exception as e:
        print(f'[cluster] Error during clustering: {e}')
        return [0.0] * len(problems)


def generate_temp_filename(prefix="temp", suffix=".json"):
    """Generate a unique temporary filename."""
    timestamp = int(time.time() * 1000)
    rand_part = random.randint(0, 99999)
    return f"{STORAGE_PATH}/temp_results/{prefix}_{timestamp}_{rand_part}{suffix}"


os.environ["NO_PROXY"] = "0.0.0.0,127.0.0.1"


def generate_results(data):
    """
    2-GPU version: Send all data to a single vLLM server.
    The server computes self-consistency scores for each question.
    """
    random_name = generate_temp_filename(prefix="temp_single", suffix=".json")
    
    # Write all data to one file
    os.makedirs(os.path.dirname(random_name), exist_ok=True)
    with open(random_name, 'w') as f:
        json.dump(data, f, indent=4)
    
    print(f'[reward] Sending {len(data)} questions to vLLM server...')
    
    # Call single server on port 5000
    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = requests.get(
                f"http://0.0.0.0:5000/hello?name={random_name}",
                timeout=3600  # 1 hour timeout for large batches
            )
            if response.status_code == 200:
                break
        except requests.exceptions.RequestException as e:
            print(f'[reward] Request attempt {attempt + 1} failed: {e}')
            if attempt < max_retries - 1:
                time.sleep(10)
            else:
                raise
    
    # Read results
    results_file = random_name.replace('.json', '_results.json')
    with open(results_file, 'r') as f:
        final_results = json.load(f)
    
    # Cleanup
    try:
        os.remove(results_file)
    except:
        pass
    
    print(f'[reward] Received {len(final_results)} scored questions.')
    return final_results


def format_reward(predict: str) -> float:
    """Check if output follows the expected format."""
    pattern = re.compile(r"<think>.*</think>.*\\boxed\{.*\}.*", re.DOTALL)
    format_match = re.fullmatch(pattern, predict)
    return 1.0 if format_match else 0.0


def accuracy_reward(predict: str, ground_truth: str) -> float:
    """Check if the extracted answer matches ground truth."""
    answer = extract_boxed_content(predict)
    return 1.0 if grade_answer(answer, ground_truth) else 0.0


def compute_score(
    predicts: List[str],
    ground_truths: List[str],
    format_weight: float = 0.1,
    file_path: str = ""
) -> List[Dict[str, float]]:
    """
    Compute reward scores for Challenger (question generator).
    
    Reward = min(consistency, 1-consistency) - repetition_penalty
    
    This encourages questions at the "edge" of Solver's capability:
    - consistency=0.5 (50% of Solver's attempts agree) → max reward
    - consistency=1.0 (too easy) → low reward
    - consistency=0.0 (too hard) → low reward
    """
    results = []
    
    # Debug: save predictions
    with open('test.json', 'w') as f:
        json.dump(predicts, f, indent=4)
    
    # Extract questions and answers from predictions
    for i in range(len(predicts)):
        questions = re.findall(r"<question>(.*?)</question>", predicts[i], re.DOTALL)
        answers = extract_boxed_content(predicts[i])
        
        if questions and answers:
            try:
                question = questions[-1].strip()
                answer = answers[-1].strip() if isinstance(answers, list) else answers.strip()
                results.append({"question": question, "answer": answer})
            except:
                results.append({"question": "", "answer": ""})
        else:
            results.append({"question": "", "answer": ""})
    
    # Get self-consistency scores from vLLM server
    final_results = generate_results(results)
    
    # Compute repetition penalty via BLEU clustering
    questions_for_clustering = [r.get('question', '') for r in final_results]
    penalty = cluster_share_per_problem(questions_for_clustering, distance_threshold=0.5)
    
    assert len(penalty) == len(final_results), f"Penalty length mismatch: {len(penalty)} vs {len(final_results)}"
    
    # Compute final scores
    scores = []
    for i in range(len(final_results)):
        item = final_results[i]
        question = item.get('question', '')
        consistency_score = item.get('score', -1)
        
        if question and consistency_score >= 0:
            # Key insight: min(score, 1-score) peaks at 0.5
            # This rewards questions at the edge of Solver's capability
            difficulty_reward = min(consistency_score, 1 - consistency_score)
            final_score = difficulty_reward - penalty[i]
        else:
            final_score = -1  # Invalid question
        
        scores.append({
            "overall": final_score,
            "format": 1 if question else 0,
            "accuracy": penalty[i]  # Using this field to log penalty
        })
    
    return scores

