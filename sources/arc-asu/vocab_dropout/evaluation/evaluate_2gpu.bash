#!/bin/bash
# Evaluation script for 2-GPU setup
# Uses GPU_TRAIN and GPU_INFERENCE environment variables
export VLLM_DISABLE_COMPILE_CACHE=1

# Ensure R-Zero modules are importable
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}/..${PYTHONPATH:+:$PYTHONPATH}"

model_name=$1
iteration=${2:-0}  # Optional iteration number for tracking progress

# Use the same GPUs as training
GPU_TRAIN=${GPU_TRAIN:-0}
GPU_INFERENCE=${GPU_INFERENCE:-1}

echo "========================================"
echo "Evaluation (2-GPU Setup)"
echo "========================================"
echo "Model: $model_name"
echo "GPU 1: $GPU_TRAIN"
echo "GPU 2: $GPU_INFERENCE"
echo "========================================"

# Tasks to run with evaluation/generate.py
TASKS=(
  "math"
  "gsm8k" 
  "amc"
  "minerva"
  "olympiad"
  "aime2024"
  "aime2025"
)

# Run generate.py tasks, alternating between the two GPUs
GPU_QUEUE=($GPU_TRAIN $GPU_INFERENCE)
declare -A pids

start_job() {
  local gpu_id="$1"
  local model="$2"
  local task="$3"

  echo "==> [$(date '+%Y-%m-%d %H:%M:%S')] Start task [${task}] on GPU [${gpu_id}] ..."
  CUDA_VISIBLE_DEVICES="${gpu_id}" python evaluation/generate.py --model "${model}" --dataset "${task}" &
  pids["${gpu_id}"]=$!
}

TASK_INDEX=0
NUM_TASKS=${#TASKS[@]}

while :; do
    # Start jobs on available GPUs
    while [ ${#GPU_QUEUE[@]} -gt 0 ] && [ ${TASK_INDEX} -lt ${NUM_TASKS} ]; do
        gpu_id="${GPU_QUEUE[0]}"
        GPU_QUEUE=("${GPU_QUEUE[@]:1}")

        task="${TASKS[${TASK_INDEX}]}"
        ((TASK_INDEX++))

        start_job "$gpu_id" "$model_name" "$task"
    done

    # Check if all done
    if [ ${TASK_INDEX} -ge ${NUM_TASKS} ] && [ ${#pids[@]} -eq 0 ]; then
        break
    fi

    # Check for completed jobs
    for gpu_id in "${!pids[@]}"; do
        pid="${pids[$gpu_id]}"
        if ! kill -0 "$pid" 2>/dev/null; then
            echo "==> [$(date '+%Y-%m-%d %H:%M:%S')] GPU [${gpu_id}] finished task (PID ${pid})"
            unset pids["$gpu_id"]
            GPU_QUEUE+=("$gpu_id")
        fi
    done

    sleep 1
done

echo "==> generate.py tasks complete"

# Run results recheck in background
python evaluation/results_recheck.py --model_name "$model_name" &

# Wait for recheck to finish before computing accuracy
wait

# Compute and store accuracies
echo "==> Computing accuracies..."
python evaluation/compute_accuracy.py --model_path "$model_name" --iteration "$iteration"

echo "==> All evaluation tasks finished!"

