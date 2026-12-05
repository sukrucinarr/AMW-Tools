#!/bin/bash
# R-Zero Challenger (Questioner) Training - 2 GPU Setup
# Uses GPU_TRAIN for training and GPU_INFERENCE for vLLM server

set -e

solver_model_path=$1
questioner_model_path=$2
save_path=$3
iteration=${4:-0}  # Current iteration for adaptive vocab constraint

# Use environment variables or defaults
GPU_TRAIN=${GPU_TRAIN:-0}
GPU_INFERENCE=${GPU_INFERENCE:-1}

# Optional multi-GPU expansion (comma-separated). When set, overrides
# GPU_TRAIN / GPU_INFERENCE and lets us run e.g. 2 train + 2 vLLM servers
# on 4 GPUs total. Backwards compatible: if unset, falls back to the
# single-GPU GPU_TRAIN / GPU_INFERENCE layout above.
TRAIN_GPUS="${TRAIN_GPUS:-$GPU_TRAIN}"
INFER_GPUS="${INFER_GPUS:-$GPU_INFERENCE}"
N_TRAIN_GPUS=$(echo "$TRAIN_GPUS" | awk -F, '{print NF}')
N_INFER_GPUS=$(echo "$INFER_GPUS" | awk -F, '{print NF}')
export NUM_VLLM_SERVERS=$N_INFER_GPUS
VOCAB_METHOD=${VOCAB_METHOD:-"none"}
VOCAB_RATIO=${VOCAB_RATIO:-1.0}
VOCAB_SEED=${VOCAB_SEED:-42}
VOCAB_ALPHA_END=${VOCAB_ALPHA_END:-"-1.0"}

# Diversity controller settings
USE_DIVERSITY_CONTROLLER=${USE_DIVERSITY_CONTROLLER:-"false"}
DIVERSITY_BUFFER_SIZE=${DIVERSITY_BUFFER_SIZE:-50}
DIVERSITY_KP=${DIVERSITY_KP:-2.0}
DIVERSITY_MIN_RATIO=${DIVERSITY_MIN_RATIO:-0.1}
DIVERSITY_MAX_RATIO=${DIVERSITY_MAX_RATIO:-1.0}

# KL-Cov / Clip-Cov (Cui et al. 2025) — questioner-side entropy-collapse
# baselines. LOSS_MODE=kl_cov uses K_PERCENT / PPO_KL_COEF; LOSS_MODE=clip_cov
# uses CLIP_COV_RATIO / CLIP_COV_LB / CLIP_COV_UB. Cui's 7B defaults:
# k_percent=0.2 (% of tokens), ppo_kl_coef=1.0, clip_cov_ratio=2e-4 (fraction
# of tokens), clip_cov_lb=1.0, clip_cov_ub=5.0.
LOSS_MODE=${LOSS_MODE:-"vanilla"}
K_PERCENT=${K_PERCENT:-0.2}
PPO_KL_COEF=${PPO_KL_COEF:-1.0}
CLIP_COV_RATIO=${CLIP_COV_RATIO:-2e-4}
CLIP_COV_LB=${CLIP_COV_LB:-1.0}
CLIP_COV_UB=${CLIP_COV_UB:-5.0}

# Proposer sampling temperature for verl RL rollouts. Acts as the
# temperature-noise comparator to VD. Default 1.0 = R-Zero stock.
PROPOSER_TEMP=${PROPOSER_TEMP:-1.0}

echo "========================================"
echo "Challenger Training (2-GPU)"
echo "========================================"
echo "Solver Model:      $solver_model_path"
echo "Questioner Model:  $questioner_model_path"
echo "Save Path:         $save_path"
echo "Iteration:         $iteration"
echo "Training GPU:      $GPU_TRAIN"
echo "Inference GPU:     $GPU_INFERENCE"
echo "Vocab Method:      $VOCAB_METHOD"
echo "Vocab Ratio:       $VOCAB_RATIO"
echo "Proposer Temp:     $PROPOSER_TEMP"
echo "Loss Mode:         $LOSS_MODE"
if [ "$LOSS_MODE" = "kl_cov" ]; then
    echo "  k_percent:       $K_PERCENT"
    echo "  ppo_kl_coef:     $PPO_KL_COEF"
fi
if [ "$LOSS_MODE" = "clip_cov" ]; then
    echo "  clip_cov_ratio:  $CLIP_COV_RATIO"
    echo "  clip_cov_lb:     $CLIP_COV_LB"
    echo "  clip_cov_ub:     $CLIP_COV_UB"
fi
echo "Diversity Ctrl:    $USE_DIVERSITY_CONTROLLER"
if [ "$USE_DIVERSITY_CONTROLLER" = "true" ]; then
    echo "  Buffer Size:     $DIVERSITY_BUFFER_SIZE"
    echo "  K_p:             $DIVERSITY_KP"
    echo "  Min/Max Ratio:   $DIVERSITY_MIN_RATIO / $DIVERSITY_MAX_RATIO"
fi
echo "========================================"

# ============================================
# Cleanup function to kill vLLM and all children
# ============================================
VLLM_PID=""
cleanup_vllm() {
    if [ -n "${VLLM_PIDS:-}" ]; then
        echo "Cleaning up ${#VLLM_PIDS[@]} vLLM server(s)..."
        for pid in "${VLLM_PIDS[@]}"; do
            pkill -TERM -P "$pid" 2>/dev/null || true
            kill -TERM "$pid" 2>/dev/null || true
        done
        sleep 2
        for pid in "${VLLM_PIDS[@]}"; do
            pkill -9 -P "$pid" 2>/dev/null || true
            kill -9 "$pid" 2>/dev/null || true
        done
        # Kill any orphaned vLLM processes on our port range (only this run's)
        base="${FLASK_PORT:-5050}"
        for i in $(seq 0 $((${N_INFER_GPUS:-1}-1))); do
            pkill -9 -f "start_vllm_server.py.*--port $((base+i))" 2>/dev/null || true
        done
        echo "vLLM cleanup complete."
    fi
}

# Set trap to cleanup on exit (normal, error, or interrupt)
trap cleanup_vllm EXIT INT TERM

# Generate unique run ID
RUN_ID=$(date +%s%N)
export RUN_ID
echo "RUN_ID=$RUN_ID"

# Start N_INFER_GPUS vLLM servers, one per inference GPU.
# Caller's caller_no_rm.py hits ports FLASK_PORT_BASE+0, +1, ... +N-1.
FLASK_PORT_BASE=${FLASK_PORT:-5050}
VLLM_PIDS=()
echo "Starting $N_INFER_GPUS vLLM server(s) on GPU(s) $INFER_GPUS..."
for i in $(seq 0 $((N_INFER_GPUS-1))); do
    INFER_GPU=$(echo "$INFER_GPUS" | cut -d, -f$((i+1)))
    PORT=$((FLASK_PORT_BASE + i))
    echo "  -> vLLM server $((i+1))/$N_INFER_GPUS on GPU $INFER_GPU, port $PORT"
    CUDA_VISIBLE_DEVICES=$INFER_GPU python3 vllm_service_init/start_vllm_server.py \
        --port $PORT \
        --model_path $solver_model_path \
        --gpu_mem_util ${GPU_MEM_UTIL:-0.6} &
    VLLM_PIDS+=($!)
done
VLLM_PID="${VLLM_PIDS[0]}"  # backward-compat for cleanup_vllm trap

# Wait for servers to start
echo "Waiting for vLLM server(s) to initialize..."
sleep 30

# Check if all servers are running
for pid in "${VLLM_PIDS[@]}"; do
    if ! kill -0 "$pid" 2>/dev/null; then
        echo "ERROR: vLLM server (PID: $pid) failed to start"
        # Kill any survivors
        for p in "${VLLM_PIDS[@]}"; do kill -9 "$p" 2>/dev/null || true; done
        exit 1
    fi
done
echo "All $N_INFER_GPUS vLLM server(s) started (PIDs: ${VLLM_PIDS[*]})"

# Train Questioner on TRAIN_GPUS
echo "Starting Challenger training on GPU(s) $TRAIN_GPUS (n_train=$N_TRAIN_GPUS)..."
CUDA_VISIBLE_DEVICES=$TRAIN_GPUS python3 -m verl.trainer.main \
    config=examples/config.yaml \
    data.max_response_length=2048 \
    worker.actor.model.model_path=$questioner_model_path \
    worker.actor.optim.strategy=${QUESTIONER_OPTIM:-adamw} \
    trainer.experiment_name=$save_path \
    trainer.save_checkpoint_path=${STORAGE_PATH}/models/$save_path \
    trainer.total_epochs=${TOTAL_EPOCHS:-10} \
    worker.reward.reward_function=./examples/reward_function/caller_no_rm.py:compute_score \
    trainer.val_freq=-1 \
    trainer.val_before_train=false \
    trainer.n_gpus_per_node=$N_TRAIN_GPUS \
    data.format_prompt=./examples/format_prompt/${QUESTIONER_JINJA:-questioner.jinja} \
    worker.rollout.n=4 \
    worker.rollout.tensor_parallel_size=1 \
    worker.rollout.gpu_memory_utilization=${GPU_MEM_UTIL:-0.6} \
    worker.rollout.max_model_len=8192 \
    worker.rollout.max_num_batched_tokens=8192 \
    worker.rollout.enable_chunked_prefill=true \
    worker.rollout.vocab_constraint_method=${VOCAB_METHOD} \
    worker.rollout.vocab_constraint_ratio=${VOCAB_RATIO} \
    worker.rollout.vocab_constraint_seed=${VOCAB_SEED} \
    worker.rollout.vocab_constraint_alpha_end=${VOCAB_ALPHA_END} \
    worker.rollout.vocab_constraint_iteration=${iteration} \
    worker.rollout.vocab_constraint_total_iterations=${TOTAL_ITERATIONS:-10} \
    worker.rollout.vocab_constraint_decay=${VOCAB_DECAY:-0.9} \
    worker.rollout.use_diversity_controller=${USE_DIVERSITY_CONTROLLER} \
    worker.rollout.diversity_controller_buffer_size=${DIVERSITY_BUFFER_SIZE} \
    worker.rollout.diversity_controller_kp=${DIVERSITY_KP} \
    worker.rollout.diversity_controller_min_ratio=${DIVERSITY_MIN_RATIO} \
    worker.rollout.diversity_controller_max_ratio=${DIVERSITY_MAX_RATIO} \
    worker.actor.loss_mode=${LOSS_MODE} \
    worker.actor.k_percent=${K_PERCENT} \
    worker.actor.ppo_kl_coef=${PPO_KL_COEF} \
    worker.actor.clip_cov_ratio=${CLIP_COV_RATIO} \
    worker.actor.clip_cov_lb=${CLIP_COV_LB} \
    worker.actor.clip_cov_ub=${CLIP_COV_UB} \
    worker.rollout.temperature=${PROPOSER_TEMP} \
    worker.actor.global_batch_size=16 \
    worker.actor.micro_batch_size_per_device_for_update=2 \
    worker.actor.micro_batch_size_per_device_for_experience=4 \
    data.rollout_batch_size=16 \
    trainer.max_steps=${MAX_STEPS:-6} \
    trainer.save_freq=${MAX_STEPS:-6} \
    trainer.save_limit=1

echo "Training complete. Cleaning up..."

# Kill vLLM server and all child processes (cleanup_vllm will also run on exit via trap)
cleanup_vllm
sleep 3

# Merge model checkpoint
echo "Merging model checkpoint..."
LAST_STEP="$(cat "${STORAGE_PATH}/models/${save_path}/latest_global_step.txt")"
echo "Last checkpoint step: $LAST_STEP"
python scripts/model_merger.py --local_dir "${STORAGE_PATH}/models/${save_path}/global_step_${LAST_STEP}/actor"

# Clean up raw FSDP shards to save disk space (keep only huggingface folder)
echo "Cleaning up raw FSDP shards to save disk space..."
CKPT_DIR="${STORAGE_PATH}/models/${save_path}/global_step_${LAST_STEP}/actor"
if [ -d "${CKPT_DIR}/huggingface" ]; then
    # Delete everything in actor/ except huggingface/
    find "${CKPT_DIR}" -maxdepth 1 -type f -delete
    for dir in "${CKPT_DIR}"/*/; do
        if [ "$(basename "$dir")" != "huggingface" ]; then
            rm -rf "$dir"
        fi
    done
    echo "Cleaned up raw shards. Kept only huggingface folder."
else
    echo "WARNING: huggingface folder not found, skipping cleanup"
fi

# Push to HuggingFace Hub if AUTO_PUSH_HF=1. Failure here is fatal: we must
# NOT let the orchestrator delete prior iterations until the push is
# verified.
if [ "${AUTO_PUSH_HF:-0}" = "1" ]; then
    if [ -z "${HUGGINGFACENAME:-}" ]; then
        echo "ERROR: AUTO_PUSH_HF=1 but HUGGINGFACENAME is not set" >&2
        exit 1
    fi
    HF_REPO_ID="${HUGGINGFACENAME}/${save_path}"
    echo "Pushing questioner checkpoint to ${HF_REPO_ID}..."
    python scripts/push_and_verify.py "${CKPT_DIR}/huggingface" "${HF_REPO_ID}"
fi

sleep 2

echo "Challenger training finished: $save_path"

