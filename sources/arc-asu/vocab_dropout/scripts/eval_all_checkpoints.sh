#!/bin/bash
# Evaluate all solver checkpoints against the R-Zero benchmark suite.
# Usage: bash scripts/eval_all_checkpoints.sh [GPU_ID_LIST]
#   GPU_ID_LIST: comma-separated GPU indices (default: auto-detect all GPUs)
#   Example: bash scripts/eval_all_checkpoints.sh 0,1
#            bash scripts/eval_all_checkpoints.sh 0,1,2,3
set -uo pipefail

export VLLM_DISABLE_COMPILE_CACHE=1
export STORAGE_PATH="${STORAGE_PATH:-./rzero_artifacts}"

_CACHE="${STORAGE_PATH}/hf_cache"
mkdir -p "${_CACHE}/hub" "${_CACHE}/datasets" "${_CACHE}/transformers"
export HF_HOME="${_CACHE}"
export HF_HUB_CACHE="${_CACHE}/hub"
export HF_DATASETS_CACHE="${_CACHE}/datasets"
export HUGGINGFACE_HUB_CACHE="${_CACHE}/hub"
export TRANSFORMERS_CACHE="${_CACHE}/transformers"
unset XDG_CACHE_HOME 2>/dev/null

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
export PYTHONPATH="${REPO_DIR}${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO_DIR"

MODELS_DIR="${STORAGE_PATH}/models"

# ---------------------------------------------------------------------------
# GPUs
# ---------------------------------------------------------------------------
if [ -n "${1:-}" ]; then
    IFS=',' read -ra GPUS <<< "$1"
else
    mapfile -t GPUS < <(nvidia-smi --query-gpu=index --format=csv,noheader)
fi
echo "Using GPUs: ${GPUS[*]}"

# ---------------------------------------------------------------------------
# Benchmarks
# ---------------------------------------------------------------------------
TASKS=("math" "gsm8k" "amc" "minerva" "olympiad" "aime2024" "aime2025")

# ---------------------------------------------------------------------------
# Discover all solver checkpoints (merged HuggingFace dirs)
# ---------------------------------------------------------------------------
CHECKPOINTS=()
for model_dir in "${MODELS_DIR}"/qwen1.5b_rzero_*_solver_*/; do
    [ -d "$model_dir" ] || continue
    step=$(cat "${model_dir}/latest_global_step.txt" 2>/dev/null) || continue
    hf_dir="${model_dir}/global_step_${step}/actor/huggingface"
    if [ -f "${hf_dir}/model.safetensors" ] || [ -f "${hf_dir}/model.safetensors.index.json" ]; then
        CHECKPOINTS+=("$hf_dir")
    else
        echo "WARN: skipping $(basename "$model_dir") — no merged weights at ${hf_dir}"
    fi
done

TOTAL_CKPTS=${#CHECKPOINTS[@]}
TOTAL_TASKS=${#TASKS[@]}
echo "Found ${TOTAL_CKPTS} checkpoints, ${TOTAL_TASKS} benchmarks each = $((TOTAL_CKPTS * TOTAL_TASKS)) jobs"
echo "========================================="

# ---------------------------------------------------------------------------
# GPU-pool job scheduler
# ---------------------------------------------------------------------------
declare -A gpu_pid
GPU_QUEUE=("${GPUS[@]}")

wait_for_gpu() {
    while [ ${#GPU_QUEUE[@]} -eq 0 ]; do
        for gid in "${!gpu_pid[@]}"; do
            if ! kill -0 "${gpu_pid[$gid]}" 2>/dev/null; then
                wait "${gpu_pid[$gid]}" 2>/dev/null
                unset gpu_pid["$gid"]
                GPU_QUEUE+=("$gid")
            fi
        done
        sleep 2
    done
}

drain_all() {
    for gid in "${!gpu_pid[@]}"; do
        wait "${gpu_pid[$gid]}" 2>/dev/null
        unset gpu_pid["$gid"]
    done
}

JOB_NUM=0
TOTAL_JOBS=$((TOTAL_CKPTS * TOTAL_TASKS))

for ckpt in "${CHECKPOINTS[@]}"; do
    label=$(echo "$ckpt" | grep -oP 'qwen1\.5b_rzero_\w+')

    for task in "${TASKS[@]}"; do
        ((JOB_NUM++))
        wait_for_gpu

        gpu_id="${GPU_QUEUE[0]}"
        GPU_QUEUE=("${GPU_QUEUE[@]:1}")

        echo "[$(date '+%H:%M:%S')] (${JOB_NUM}/${TOTAL_JOBS}) ${label} / ${task}  →  GPU ${gpu_id}"

        CUDA_VISIBLE_DEVICES="${gpu_id}" GPU_MEM_UTIL=0.85 \
            python evaluation/generate.py --model "${ckpt}" --dataset "${task}" &
        gpu_pid["${gpu_id}"]=$!
    done
done

drain_all
echo ""
echo "========================================="
echo "All generation jobs complete. Computing accuracy summaries..."
echo "========================================="

# ---------------------------------------------------------------------------
# Aggregate results
# ---------------------------------------------------------------------------
for ckpt in "${CHECKPOINTS[@]}"; do
    python evaluation/compute_accuracy.py --model_path "${ckpt}"
done

echo ""
echo "========================================="
echo "Final summary (all checkpoints × benchmarks)"
echo "========================================="

python3 - "${CHECKPOINTS[@]}" <<'PYEOF'
import json, sys, os

STORAGE_PATH = os.environ["STORAGE_PATH"]
TASKS = ["math", "gsm8k", "amc", "minerva", "olympiad", "aime2024", "aime2025"]

header = f"{'Model':<45}" + "".join(f"{t:>10}" for t in TASKS) + f"{'avg':>10}"
print(header)
print("-" * len(header))

for ckpt in sys.argv[1:]:
    model_key = ckpt.replace("/", "_")
    eval_dir = f"{STORAGE_PATH}/evaluation/{model_key}"
    # Friendly label from the path
    import re
    m = re.search(r'(qwen1\.5b_rzero_\w+)', ckpt)
    label = m.group(1) if m else os.path.basename(ckpt)

    scores = []
    row = f"{label:<45}"
    for task in TASKS:
        fpath = f"{eval_dir}/results_{task}.json"
        try:
            data = json.load(open(fpath))
            avg_entries = [d for d in data if "average_score" in d]
            if avg_entries:
                acc = avg_entries[0]["average_score"] * 100
            else:
                correct = sum(1 for d in data if d.get("score") == 1)
                total = sum(1 for d in data if "score" in d)
                acc = correct / total * 100 if total else 0
            scores.append(acc)
            row += f"{acc:>9.1f}%"
        except Exception:
            row += f"{'N/A':>10}"
    if scores:
        row += f"{sum(scores)/len(scores):>9.1f}%"
    else:
        row += f"{'N/A':>10}"
    print(row)
PYEOF
