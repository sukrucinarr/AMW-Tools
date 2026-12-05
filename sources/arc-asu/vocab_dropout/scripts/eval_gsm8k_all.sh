#!/bin/bash
# Run GSM8K evaluation on all solver checkpoints from baseline and vocab01 runs.
# Uses 2 GPUs in parallel.
set -euo pipefail

export VLLM_DISABLE_COMPILE_CACHE=1
export STORAGE_PATH="${STORAGE_PATH:-./rzero_artifacts}"
_CACHE="${STORAGE_PATH}/hf_cache"
mkdir -p "${_CACHE}/hub" "${_CACHE}/datasets" "${_CACHE}/transformers"
export HF_HOME="${_CACHE}"
export HF_HUB_CACHE="${_CACHE}/hub"
export HF_DATASETS_CACHE="${_CACHE}/datasets"
export HUGGINGFACE_HUB_CACHE="${_CACHE}/hub"
export TRANSFORMERS_CACHE="${_CACHE}/transformers"
unset XDG_CACHE_HOME

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
export PYTHONPATH="${REPO_DIR}${PYTHONPATH:+:$PYTHONPATH}"

GPU=${1:-1}
MODELS_DIR="${STORAGE_PATH}/models"

CHECKPOINTS=(
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v1/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v2/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v3/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v4/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v5/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_baseline_solver_v6/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_vocab01_solver_v1/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_vocab01_solver_v2/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_vocab01_solver_v3/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_vocab01_solver_v4/global_step_20/actor/huggingface"
    "${MODELS_DIR}/qwen1.5b_vocab01_solver_v5/global_step_20/actor/huggingface"
)

TOTAL=${#CHECKPOINTS[@]}

for ((IDX=0; IDX<TOTAL; IDX++)); do
    ckpt="${CHECKPOINTS[$IDX]}"
    label=$(basename "$(dirname "$(dirname "$(dirname "$ckpt")")")" 2>/dev/null || echo "$ckpt")
    echo "[$(date '+%H:%M:%S')] (${IDX}/${TOTAL}) Starting: ${label}"
    CUDA_VISIBLE_DEVICES="${GPU}" GPU_MEM_UTIL=0.85 \
        python "${REPO_DIR}/evaluation/generate.py" \
        --model "${ckpt}" --dataset gsm8k
    echo "[$(date '+%H:%M:%S')] (${IDX}/${TOTAL}) Finished: ${label}"
    echo ""
done

echo ""
echo "========================================="
echo "GSM8K results summary"
echo "========================================="
for ckpt in "${CHECKPOINTS[@]}"; do
    model_key="${ckpt//\//_}"
    result_file="${STORAGE_PATH}/evaluation/${model_key}/results_gsm8k.json"
    if [ -f "$result_file" ]; then
        score=$(python3 -c "
import json
data = json.load(open('${result_file}'))
avg = [d for d in data if 'average_score' in d]
if avg:
    print(f'{avg[0][\"average_score\"]*100:.1f}%')
else:
    correct = sum(1 for d in data if d.get('score') == 1)
    total = sum(1 for d in data if 'score' in d)
    print(f'{correct/total*100:.1f}%' if total else 'N/A')
")
        echo "  ${ckpt##*/../../}: ${score}"
    else
        echo "  ${ckpt}: NO RESULTS"
    fi
done
