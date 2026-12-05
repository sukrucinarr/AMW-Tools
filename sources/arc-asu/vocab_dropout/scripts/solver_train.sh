#!/bin/bash
# R-Zero Solver Training - 2 GPU Setup
# Uses GPU_TRAIN for training/generation and GPU_INFERENCE as backup

set -e

solver_model_path=$1
questioner_model_path=$2
experiment_name=$3
iteration=${4:-0}  # Optional iteration number for progress tracking

# Use environment variables or defaults
GPU_TRAIN=${GPU_TRAIN:-0}
GPU_INFERENCE=${GPU_INFERENCE:-1}
VOCAB_METHOD=${VOCAB_METHOD:-"none"}
VOCAB_RATIO=${VOCAB_RATIO:-1.0}
VOCAB_SEED=${VOCAB_SEED:-42}
SOLVER_VOCAB_METHOD=${SOLVER_VOCAB_METHOD:-"none"}
SOLVER_VOCAB_RATIO=${SOLVER_VOCAB_RATIO:-1.0}
SOLVER_VOCAB_ALPHA_END=${SOLVER_VOCAB_ALPHA_END:-"-1.0"}

# Question generation vocab constraints (defaults to proposer's settings)
QGEN_VOCAB_METHOD=${QGEN_VOCAB_METHOD:-$VOCAB_METHOD}
QGEN_VOCAB_RATIO=${QGEN_VOCAB_RATIO:-$VOCAB_RATIO}
QGEN_VOCAB_ALPHA_END=${QGEN_VOCAB_ALPHA_END:-"-1.0"}

# Proposer sampling temperature for curriculum generation. Acts as the
# temperature-noise comparator to VD: bumping this is "more sampling noise"
# instead of "restrict the vocab". Default 1.0 = R-Zero stock.
PROPOSER_TEMP=${PROPOSER_TEMP:-1.0}

# Step 2 (question evaluation) runs the solver via vLLM as the only process
# on its GPU, so we can use a much higher memory-utilization budget than
# training (which has to share the GPU with FSDP+optimizer).
EVAL_GPU_MEM_UTIL=${EVAL_GPU_MEM_UTIL:-0.9}

# Number of questions the proposer generates per GPU shard in Step 1.
# Defaults: parallel mode → 4000 per shard (8000 total across 2 GPUs);
# diversity-controller single-shard mode → 2000. Override both with
# QGEN_NUM_SAMPLES_PARALLEL / QGEN_NUM_SAMPLES_SINGLE.
QGEN_NUM_SAMPLES_PARALLEL=${QGEN_NUM_SAMPLES_PARALLEL:-4000}
QGEN_NUM_SAMPLES_SINGLE=${QGEN_NUM_SAMPLES_SINGLE:-2000}

# Diversity controller settings (set USE_DIVERSITY_CONTROLLER=true to enable)
# Uses compression ratio (Kolmogorov complexity) as diversity metric
USE_DIVERSITY_CONTROLLER=${USE_DIVERSITY_CONTROLLER:-"false"}
DIVERSITY_KP=${DIVERSITY_KP:-2.0}
DIVERSITY_MIN_RATIO=${DIVERSITY_MIN_RATIO:-0.1}
DIVERSITY_MAX_RATIO=${DIVERSITY_MAX_RATIO:-1.0}
DIVERSITY_BUFFER_SIZE=${DIVERSITY_BUFFER_SIZE:-50}
DIVERSITY_BATCH_SIZE=${DIVERSITY_BATCH_SIZE:-256}

echo "========================================"
echo "Solver Training (2-GPU)"
echo "========================================"
echo "Solver Model:      $solver_model_path"
echo "Questioner Model:  $questioner_model_path"
echo "Experiment Name:   $experiment_name"
echo "Iteration:         $iteration"
echo "Training GPU:      $GPU_TRAIN"
echo "Inference GPU:     $GPU_INFERENCE"
echo "Vocab Method:      $VOCAB_METHOD"
echo "Vocab Ratio:       $VOCAB_RATIO"
echo "Solver Vocab:      $SOLVER_VOCAB_METHOD (ratio=$SOLVER_VOCAB_RATIO, alpha_end=$SOLVER_VOCAB_ALPHA_END)"
echo "Diversity Ctrl:    $USE_DIVERSITY_CONTROLLER"
echo "========================================"

export VLLM_DISABLE_COMPILE_CACHE=1

# Ensure R-Zero modules are importable
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}/..${PYTHONPATH:+:$PYTHONPATH}"

# ============================================
# Cleanup function to kill orphaned vLLM processes
# ============================================
cleanup_vllm_processes() {
    echo "Cleaning up any orphaned vLLM processes..."
    # Kill any lingering vLLM-related processes that might be holding GPU memory
    pkill -9 -f "question_generate" 2>/dev/null || true
    pkill -9 -f "evaluate.py.*--model" 2>/dev/null || true
    # Give GPU memory time to be released
    sleep 2
    echo "Cleanup complete."
}

# Set trap to cleanup on exit (error or interrupt)
trap cleanup_vllm_processes EXIT INT TERM

# Initial cleanup to ensure clean state
cleanup_vllm_processes

# ============================================
# Step 1: Generate questions using Challenger
# ============================================
echo ""

if [ "$USE_DIVERSITY_CONTROLLER" = "true" ]; then
    # Diversity controller: single GPU, tracks diversity across batches
    echo "Step 1: Generating questions with Diversity Controller (single GPU)..."
    CUDA_VISIBLE_DEVICES=$GPU_TRAIN python question_generate/question_generate_freeform.py \
        --model $questioner_model_path \
        --suffix 0 \
        --num_samples ${QGEN_NUM_SAMPLES_SINGLE} \
        --save_name $experiment_name \
        --gpu_memory_utilization ${GPU_MEM_UTIL:-0.6} \
        --temperature $PROPOSER_TEMP \
        --use_diversity_controller \
        --diversity_kp $DIVERSITY_KP \
        --diversity_min_ratio $DIVERSITY_MIN_RATIO \
        --diversity_max_ratio $DIVERSITY_MAX_RATIO \
        --diversity_buffer_size $DIVERSITY_BUFFER_SIZE \
        --diversity_batch_size $DIVERSITY_BATCH_SIZE
    
    echo "Question generation complete (${QGEN_NUM_SAMPLES_SINGLE} samples with diversity control)."
    
    # Set num_shards to 1 for upload
    NUM_SHARDS=1
else
    # Standard mode: parallel generation across SHARD_GPUS (defaults to GPU_TRAIN,GPU_INFERENCE)
    # so a 4-GPU launcher can set SHARD_GPUS=0,1,2,3 and get 4-way fan-out.
    SHARD_GPUS="${SHARD_GPUS:-$GPU_TRAIN,$GPU_INFERENCE}"
    N_SHARDS=$(echo "$SHARD_GPUS" | awk -F, '{print NF}')
    echo "Step 1: Generating questions on $N_SHARDS GPU(s) [$SHARD_GPUS] in parallel..."

    GEN_PIDS=()
    for i in $(seq 0 $((N_SHARDS-1))); do
        SHARD_GPU=$(echo "$SHARD_GPUS" | cut -d, -f$((i+1)))
        CUDA_VISIBLE_DEVICES=$SHARD_GPU python question_generate/question_generate_freeform.py \
            --model $questioner_model_path \
            --suffix $i \
            --num_samples ${QGEN_NUM_SAMPLES_PARALLEL} \
            --save_name $experiment_name \
            --gpu_memory_utilization ${QGEN_GPU_MEM_UTIL:-0.85} \
            --vocab_method $QGEN_VOCAB_METHOD \
            --vocab_ratio $QGEN_VOCAB_RATIO \
            --vocab_alpha_end $QGEN_VOCAB_ALPHA_END \
            --vocab_iteration $iteration \
            --vocab_total_iterations ${TOTAL_ITERATIONS:-10} \
            --vocab_seed $((VOCAB_SEED + i)) \
            --temperature $PROPOSER_TEMP &
        GEN_PIDS+=($!)
        # Stagger launch to avoid vLLM memory profiling race condition
        sleep 30
    done

    echo "Waiting for question generation to complete..."
    for pid in "${GEN_PIDS[@]}"; do
        wait "$pid" || { echo "Question generation pid=$pid failed"; exit 1; }
    done

    echo "Question generation complete ($((N_SHARDS * QGEN_NUM_SAMPLES_PARALLEL)) samples across $N_SHARDS GPUs)."

    NUM_SHARDS=$N_SHARDS
fi

# ============================================
# Step 2: Evaluate questions with Solver
# ============================================
echo ""

if [ "$NUM_SHARDS" = "1" ]; then
    # Single shard (diversity controller mode)
    echo "Step 2: Evaluating generated questions (single shard, mem_util=$EVAL_GPU_MEM_UTIL)..."
    CUDA_VISIBLE_DEVICES=$GPU_TRAIN GPU_MEM_UTIL=$EVAL_GPU_MEM_UTIL python question_evaluate/evaluate.py \
        --model $solver_model_path \
        --suffix 0 \
        --save_name $experiment_name
    echo "Question evaluation complete (1 shard)."
else
    # Parallel eval across the same SHARD_GPUS used in Step 1
    SHARD_GPUS="${SHARD_GPUS:-$GPU_TRAIN,$GPU_INFERENCE}"
    echo "Step 2: Evaluating $NUM_SHARDS shards across [$SHARD_GPUS] in parallel (mem_util=$EVAL_GPU_MEM_UTIL)..."

    # Wallclock timeout per shard — guards against math_verify infinite-loop bug
    # noted in R-Zero README. If a shard exceeds EVAL_SHARD_TIMEOUT_SEC, it's
    # killed; the remaining shards' results.json files are still uploaded.
    EVAL_TIMEOUT_SEC="${EVAL_SHARD_TIMEOUT_SEC:-1800}"  # 30 min default
    EVAL_PIDS=()
    for i in $(seq 0 $((NUM_SHARDS-1))); do
        SHARD_GPU=$(echo "$SHARD_GPUS" | cut -d, -f$((i+1)))
        CUDA_VISIBLE_DEVICES=$SHARD_GPU GPU_MEM_UTIL=$EVAL_GPU_MEM_UTIL \
            timeout --signal=KILL "$EVAL_TIMEOUT_SEC" \
            python question_evaluate/evaluate.py \
                --model $solver_model_path \
                --suffix $i \
                --save_name $experiment_name &
        EVAL_PIDS+=($!)
    done

    echo "Waiting for question evaluation to complete (timeout=${EVAL_TIMEOUT_SEC}s/shard)..."
    failed_shards=0
    for pid in "${EVAL_PIDS[@]}"; do
        if ! wait "$pid"; then
            echo "Question evaluation pid=$pid failed/timed out (continuing with surviving shards)"
            failed_shards=$((failed_shards + 1))
        fi
    done
    if [ "$failed_shards" -ge "$NUM_SHARDS" ]; then
        echo "ALL eval shards failed — aborting"
        exit 1
    fi

    echo "Question evaluation complete ($((NUM_SHARDS - failed_shards))/$NUM_SHARDS shards succeeded)."
fi

# ============================================
# Step 3: Filter and upload dataset
# ============================================
echo ""
echo "Step 3: Filtering and uploading dataset..."
python question_evaluate/upload.py \
    --repo_name ${experiment_name} \
    --max_score ${DIFFICULTY_MAX:-0.8} \
    --min_score ${DIFFICULTY_MIN:-0.3} \
    --experiment_name ${experiment_name} \
    --num_shards $NUM_SHARDS

echo "Dataset uploaded."

# ============================================
# Step 4: Train Solver (using both GPUs)
# ============================================
echo ""
# SOLVER_GPUS env var lets a 4-GPU launcher (e.g. main_general.sh) widen
# the FSDP world for the solver training step beyond GPU_TRAIN,GPU_INFERENCE.
SOLVER_GPUS="${SOLVER_GPUS:-$GPU_TRAIN,$GPU_INFERENCE}"
N_SOLVER_GPUS=$(echo "$SOLVER_GPUS" | awk -F, '{print NF}')
echo "Step 4: Training Solver on GPU(s) $SOLVER_GPUS (n=$N_SOLVER_GPUS)..."
CUDA_VISIBLE_DEVICES=$SOLVER_GPUS python3 -m verl.trainer.main \
    config=examples/config.yaml \
    data.max_response_length=2048 \
    worker.actor.model.model_path=$solver_model_path \
    trainer.experiment_name=${experiment_name} \
    trainer.save_checkpoint_path=${STORAGE_PATH}/models/${experiment_name}/ \
    data.train_files=${HUGGINGFACENAME}/${experiment_name}@train \
    trainer.total_epochs=${TOTAL_EPOCHS:-10} \
    trainer.max_steps=${MAX_STEPS:-20} \
    trainer.n_gpus_per_node=$N_SOLVER_GPUS \
    worker.rollout.tensor_parallel_size=1 \
    worker.rollout.gpu_memory_utilization=${GPU_MEM_UTIL:-0.6} \
    worker.rollout.max_model_len=8192 \
    worker.rollout.max_num_batched_tokens=8192 \
    worker.rollout.enable_chunked_prefill=true \
    worker.rollout.vocab_constraint_method=${SOLVER_VOCAB_METHOD} \
    worker.rollout.vocab_constraint_ratio=${SOLVER_VOCAB_RATIO} \
    worker.rollout.vocab_constraint_seed=${VOCAB_SEED} \
    worker.rollout.vocab_constraint_alpha_end=${SOLVER_VOCAB_ALPHA_END} \
    worker.rollout.vocab_constraint_iteration=${iteration} \
    worker.rollout.vocab_constraint_total_iterations=${TOTAL_ITERATIONS:-5} \
    worker.actor.global_batch_size=${SOLVER_BATCH_SIZE:-8} \
    worker.actor.micro_batch_size_per_device_for_update=${SOLVER_UPDATE_MICRO_BATCH_SIZE:-2} \
    worker.actor.micro_batch_size_per_device_for_experience=${SOLVER_EXPERIENCE_MICRO_BATCH_SIZE:-4} \
    data.rollout_batch_size=${SOLVER_BATCH_SIZE:-8} \
    data.format_prompt=./examples/format_prompt/solver.jinja \
    trainer.val_freq=5 \
    trainer.val_before_train=false \
    trainer.save_freq=${MAX_STEPS:-20} \
    trainer.save_limit=1

echo "Training complete."

# ============================================
# Step 5: Merge model checkpoint
# ============================================
echo ""
echo "Step 5: Merging model checkpoint..."
LAST_STEP="$(cat "${STORAGE_PATH}/models/${experiment_name}/latest_global_step.txt")"
echo "Last checkpoint step: $LAST_STEP"
python scripts/model_merger.py --local_dir "${STORAGE_PATH}/models/${experiment_name}/global_step_${LAST_STEP}/actor"

# Clean up raw FSDP shards to save disk space (keep only huggingface folder)
echo "Cleaning up raw FSDP shards to save disk space..."
CKPT_DIR="${STORAGE_PATH}/models/${experiment_name}/global_step_${LAST_STEP}/actor"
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
    HF_REPO_ID="${HUGGINGFACENAME}/${experiment_name}"
    echo "Pushing solver checkpoint to ${HF_REPO_ID}..."
    python scripts/push_and_verify.py "${CKPT_DIR}/huggingface" "${HF_REPO_ID}"
fi

sleep 2

echo "Solver training finished: $experiment_name"

# NOTE: Standard benchmark eval (AIME, GSM8K, etc.) disabled.
# Controlled eval runs at the end of main.sh instead.

