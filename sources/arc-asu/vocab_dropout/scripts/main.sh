#!/bin/bash
# Co-evolution training loop (2 GPUs: one for GRPO training, one for the
# vLLM inference server used in reward computation).
# Usage: bash scripts/main.sh <Base_Model> <Model_Abbr> [GPU_TRAIN] [GPU_INFERENCE]
# Example: VOCAB_METHOD=vocab_dropout QGEN_VOCAB_METHOD=vocab_dropout VOCAB_RATIO=0.75 \
#          bash scripts/main.sh Qwen/Qwen3-8B-Base vd75_8b 0 1

set -e
export HF_TOKEN=${HF_TOKEN}
# export WANDB_API_KEY=${WANDB_API_KEY}
unset WANDB_MODE

export STORAGE_PATH="${STORAGE_PATH:-./rzero_artifacts}"
# HF namespace that generated curricula and checkpoints are pushed under.
# The solver phase reads the curriculum back from the Hub, so this is
# required for a full run.
export HUGGINGFACENAME="${HUGGINGFACENAME:-}"

# ============================================
# Cleanup function to kill orphaned processes
# ============================================
cleanup_all() {
    echo "Cleaning up any orphaned vLLM/Ray processes..."
    pkill -9 -f "start_vllm_server.py" 2>/dev/null || true
    pkill -9 -f "question_generate" 2>/dev/null || true
    pkill -9 -f "evaluate.py.*--model" 2>/dev/null || true
    sleep 2
    echo "Cleanup complete."
}

# Run initial cleanup to ensure clean state
cleanup_all

# Set trap to cleanup on script exit
trap cleanup_all EXIT INT TERM

mkdir -p \
  "$STORAGE_PATH/evaluation" \
  "$STORAGE_PATH/models" \
  "$STORAGE_PATH/generated_question" \
  "$STORAGE_PATH/temp_results"

export HF_HOME="${STORAGE_PATH}/hf_cache"
export HF_HUB_CACHE="${STORAGE_PATH}/hf_cache/hub"
export HF_DATASETS_CACHE="${STORAGE_PATH}/hf_cache/datasets"
export TRANSFORMERS_CACHE="${STORAGE_PATH}/hf_cache/transformers"
export HUGGINGFACE_HUB_CACHE="${STORAGE_PATH}/hf_cache/hub"

# RM-based ground truth verification
export RM_MODEL_PATH="${STORAGE_PATH}/models/Skywork-Reward-V2-Llama-3.2-3B"
export RM_THRESHOLD=${RM_THRESHOLD:--0.98}

# Ray cache: data lives in STORAGE_PATH (project tree); short symlink at /tmp
# for AF_UNIX socket path limit. RAY_NICK suffix (default empty) lets
# multiple parallel R-Zero runs use isolated /tmp/rj* dirs so their ray
# sessions don't collide.
RAY_SHORTNAME="/tmp/rj${RAY_NICK:+_${RAY_NICK}}"
RAY_DATA_DIR="${STORAGE_PATH}/ray_cache${RAY_NICK:+_${RAY_NICK}}"
mkdir -p "${RAY_DATA_DIR}"
ln -sfn "${RAY_DATA_DIR}" "${RAY_SHORTNAME}"
export TMPDIR="${RAY_SHORTNAME}"
export TMP="${RAY_SHORTNAME}"
export RAY_TMPDIR="${RAY_SHORTNAME}"

# W&B: redirect all writes to shared storage
export WANDB_DIR="${STORAGE_PATH}/wandb"
export WANDB_CACHE_DIR="${STORAGE_PATH}/wandb/cache"
export WANDB_DATA_DIR="${STORAGE_PATH}/wandb/data"
mkdir -p "${WANDB_DIR}" "${WANDB_CACHE_DIR}" "${WANDB_DATA_DIR}"

# Set PYTHONPATH to include R-Zero root for all Python imports
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="${SCRIPT_DIR}/..${PYTHONPATH:+:$PYTHONPATH}"

Base_model=$1
Model_abbr=$2
GPU_TRAIN=${3:-0}        # GPU for training (default: 0)
GPU_INFERENCE=${4:-1}    # GPU for vLLM inference server (default: 1)

# Optional: use a different base model for the solver (defaults to Base_model)
SOLVER_BASE_MODEL=${SOLVER_BASE_MODEL:-$Base_model}

# GPU memory utilization (configurable, default 0.6)
export GPU_MEM_UTIL=${GPU_MEM_UTIL:-0.6}
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

# Number of vLLM servers for reward computation (1 for 2-GPU setup)
export NUM_VLLM_SERVERS=${NUM_VLLM_SERVERS:-1}

# Vocabulary constraint settings for diversity control (proposer)
# Methods: "none", "topk", "random", "adaptive", "rotating", "vocab_dropout"
# Defaults reproduce the R-Zero baseline (no constraint). For vocabulary
# dropout, set VOCAB_METHOD=vocab_dropout QGEN_VOCAB_METHOD=vocab_dropout
# and VOCAB_RATIO to the retention probability alpha (paper: 0.75 at 8B).
export VOCAB_METHOD=${VOCAB_METHOD:-"none"}
export VOCAB_RATIO=${VOCAB_RATIO:-1.0}
export VOCAB_SEED=${VOCAB_SEED:-42}
export VOCAB_ALPHA_END=${VOCAB_ALPHA_END:-"-1.0"}  # Target alpha for proposer annealing (-1 = static)

# Solver-side vocab dropout (independent from proposer constraints)
# Set SOLVER_VOCAB_METHOD to apply dropout during solver GRPO training
# Set SOLVER_VOCAB_ALPHA_END to linearly anneal alpha from SOLVER_VOCAB_RATIO → SOLVER_VOCAB_ALPHA_END
# across TOTAL_ITERATIONS (e.g. 0.75 → 1.0 relaxes masking as training progresses; -1 = static)
export SOLVER_VOCAB_METHOD=${SOLVER_VOCAB_METHOD:-"none"}
export SOLVER_VOCAB_RATIO=${SOLVER_VOCAB_RATIO:-1.0}
export SOLVER_VOCAB_ALPHA_END=${SOLVER_VOCAB_ALPHA_END:-"-1.0"}
export QGEN_VOCAB_ALPHA_END=${QGEN_VOCAB_ALPHA_END:-"-1.0"}  # Target alpha for qgen annealing (-1 = static)

# Training duration settings
export TOTAL_EPOCHS=${TOTAL_EPOCHS:-10}      # Number of epochs per training phase
export TOTAL_ITERATIONS=${TOTAL_ITERATIONS:-5}  # Total number of co-evolution iterations
export START_ITER=${START_ITER:-1}             # Iteration to resume from (1 = full run)

# Difficulty progression: tighten the solver's curriculum filter each iteration
# Set USE_DIFFICULTY_PROGRESSION=true to enable
# Each iteration, max_score decreases and min_score increases, narrowing toward harder problems
export USE_DIFFICULTY_PROGRESSION=${USE_DIFFICULTY_PROGRESSION:-"false"}
export DIFFICULTY_MIN_START=${DIFFICULTY_MIN_START:-0.3}
export DIFFICULTY_MAX_START=${DIFFICULTY_MAX_START:-0.7}
export DIFFICULTY_MIN_END=${DIFFICULTY_MIN_END:-0.3}
export DIFFICULTY_MAX_END=${DIFFICULTY_MAX_END:-0.5}
# MAX_STEPS: Overrides default max steps per training phase
# Default: 6 for questioner, 20 for solver
# Example: export MAX_STEPS=10 to change questioner training to 10 steps

# Batch size settings for solver
export SOLVER_BATCH_SIZE=${SOLVER_BATCH_SIZE:-32}
export SOLVER_UPDATE_MICRO_BATCH_SIZE=${SOLVER_UPDATE_MICRO_BATCH_SIZE:-8}
export SOLVER_EXPERIENCE_MICRO_BATCH_SIZE=${SOLVER_EXPERIENCE_MICRO_BATCH_SIZE:-16}

# Diversity Controller settings (self-regulating, adaptive)
# Uses compression ratio (Kolmogorov complexity) as diversity metric
# Set USE_DIVERSITY_CONTROLLER=true to enable
export USE_DIVERSITY_CONTROLLER=${USE_DIVERSITY_CONTROLLER:-"false"}
export DIVERSITY_KP=${DIVERSITY_KP:-2.0}
export DIVERSITY_MIN_RATIO=${DIVERSITY_MIN_RATIO:-0.1}
export DIVERSITY_MAX_RATIO=${DIVERSITY_MAX_RATIO:-1.0}
export DIVERSITY_BUFFER_SIZE=${DIVERSITY_BUFFER_SIZE:-50}
export DIVERSITY_BATCH_SIZE=${DIVERSITY_BATCH_SIZE:-256}

if [ -z "$Base_model" ] || [ -z "$Model_abbr" ]; then
    echo "Usage: bash scripts/main.sh <Base_Model> <Model_Abbr> [GPU_TRAIN] [GPU_INFERENCE]"
    echo "Example: VOCAB_METHOD=vocab_dropout QGEN_VOCAB_METHOD=vocab_dropout VOCAB_RATIO=0.75 \\"
    echo "         bash scripts/main.sh Qwen/Qwen3-8B-Base vd75_8b"
    echo ""
    echo "Environment variables:"
    echo "  HUGGINGFACENAME: HF namespace for pushing curricula/checkpoints (required)"
    echo "  HF_TOKEN: HuggingFace access token (required)"
    echo "  VOCAB_METHOD: Vocabulary constraint method (none, topk, random, adaptive, rotating, vocab_dropout) [default: none]"
    echo "  VOCAB_RATIO:  Fraction of vocabulary to retain, alpha (0.0-1.0) [default: 1.0]"
    echo "  TOTAL_EPOCHS: Number of epochs per training phase [default: 10]"
    echo "  TOTAL_ITERATIONS: Total co-evolution iterations [default: 5]"
    echo "  START_ITER: Iteration to resume from, skips earlier iters [default: 4]"
    echo "  MAX_STEPS: Max steps (default: 6 for questioner, 20 for solver)"
    echo "  USE_DIVERSITY_CONTROLLER: Enable self-regulating diversity (true/false)"
    echo "  DIVERSITY_KP: Proportional gain for control (default: 2.0)"
    exit 1
fi

echo "========================================"
echo "R-Zero 2-GPU Training Configuration"
echo "========================================"
echo "Proposer Base:  $Base_model"
echo "Solver Base:    $SOLVER_BASE_MODEL"
echo "Model Abbr:     $Model_abbr"
echo "Training GPU:   $GPU_TRAIN"
echo "Inference GPU:  $GPU_INFERENCE"
echo "GPU Mem Util:   $GPU_MEM_UTIL"
echo "Vocab Method:   $VOCAB_METHOD"
echo "Vocab Ratio:    $VOCAB_RATIO"
echo "Solver Vocab:   $SOLVER_VOCAB_METHOD (ratio=$SOLVER_VOCAB_RATIO)"
echo "Total Epochs:   ${TOTAL_EPOCHS:-10}"
echo "Total Iterations: ${TOTAL_ITERATIONS:-5}"
echo "Start Iteration: $START_ITER"
echo "Diversity Ctrl: $USE_DIVERSITY_CONTROLLER"
if [ "$USE_DIVERSITY_CONTROLLER" = "true" ]; then
    echo "  k_p:          $DIVERSITY_KP"
    echo "  min_ratio:    $DIVERSITY_MIN_RATIO"
    echo "  max_ratio:    $DIVERSITY_MAX_RATIO"
fi
echo "Storage Path:   $STORAGE_PATH"
echo "========================================"

# Verify STORAGE_PATH is set
if [ -z "$STORAGE_PATH" ]; then
    echo "ERROR: STORAGE_PATH environment variable not set"
    echo "Please run: export STORAGE_PATH=/path/to/your/storage"
    exit 1
fi

# Fail fast on missing HF credentials: the solver phase pushes the filtered
# curriculum to the Hub and reads it back, so a run without these dies hours
# in at the upload step.
if [ -z "$HUGGINGFACENAME" ]; then
    echo "ERROR: HUGGINGFACENAME is not set (your HuggingFace username or org)"
    echo "Please run: export HUGGINGFACENAME=your-hf-user"
    exit 1
fi
if [ -z "${HF_TOKEN:-}" ]; then
    echo "ERROR: HF_TOKEN is not set"
    echo "Please run: export HF_TOKEN=your-hf-access-token"
    exit 1
fi

# Create necessary directories
mkdir -p "$STORAGE_PATH/models"
mkdir -p "$STORAGE_PATH/generated_question"
mkdir -p "$STORAGE_PATH/temp_results"

# Export GPU configuration for child scripts
export GPU_TRAIN
export GPU_INFERENCE

# Helper function to get the latest checkpoint path for a model
get_latest_ckpt() {
    local model_dir="$1"
    local last_step="$(cat "${model_dir}/latest_global_step.txt")"
    echo "${model_dir}/global_step_${last_step}/actor/huggingface"
}

# Check if a checkpoint is fully merged (has safetensors weights)
is_checkpoint_ready() {
    local model_dir="$1"
    if [ ! -f "${model_dir}/latest_global_step.txt" ]; then
        return 1
    fi
    local last_step="$(cat "${model_dir}/latest_global_step.txt")"
    local hf_dir="${model_dir}/global_step_${last_step}/actor/huggingface"
    if ls "${hf_dir}"/*.safetensors 1>/dev/null 2>&1; then
        return 0
    fi
    # No safetensors — try merging
    local actor_dir="${model_dir}/global_step_${last_step}/actor"
    if ls "${actor_dir}"/model_world_size_*.pt 1>/dev/null 2>&1; then
        echo "Checkpoint exists but merger incomplete, running merger..."
        python scripts/model_merger.py --local_dir "${actor_dir}"
        if ls "${hf_dir}"/*.safetensors 1>/dev/null 2>&1; then
            return 0
        fi
    fi
    return 1
}

# ============================================
# Helper function: Run controlled evaluation for an iteration
# ============================================
run_eval() {
    local iter=$1
    local solver_ckpt=$2
    
    echo ""
    echo "--- Running embedding-based evaluation for iteration $iter ---"

    echo "Waiting for GPU memory to stabilize..."
    sleep 10
    CUDA_VISIBLE_DEVICES=$GPU_INFERENCE python -c "import torch; torch.cuda.empty_cache(); torch.cuda.synchronize()" 2>/dev/null || true
    sleep 2

    # Precompute reference embeddings if not cached
    if [ ! -f "${STORAGE_PATH}/evaluation/bigmath_reference.npz" ]; then
        echo "Precomputing Big-Math reference embeddings (one-time)..."
        python evaluation/embedding_eval.py --precompute --samples_per_domain 200
    fi

    CUDA_VISIBLE_DEVICES=$GPU_INFERENCE python evaluation/embedding_eval.py \
        --solver_path "$solver_ckpt" \
        --experiment_name ${Model_abbr}_solver \
        --iteration $iter \
        --k 200
    
    echo "--- Embedding-based evaluation for iteration $iter complete ---"
}

# ============================================
# Helper: compute difficulty window for a given iteration
# ============================================
set_difficulty_window() {
    local iter=$1
    if [ "$USE_DIFFICULTY_PROGRESSION" = "true" ]; then
        # Linear interpolation from start to end over iterations
        export DIFFICULTY_MIN=$(python3 -c "
s, e, i, n = $DIFFICULTY_MIN_START, $DIFFICULTY_MIN_END, $iter, $TOTAL_ITERATIONS
print(f'{s + (e - s) * (i - 1) / max(n - 1, 1):.2f}')
")
        export DIFFICULTY_MAX=$(python3 -c "
s, e, i, n = $DIFFICULTY_MAX_START, $DIFFICULTY_MAX_END, $iter, $TOTAL_ITERATIONS
print(f'{s + (e - s) * (i - 1) / max(n - 1, 1):.2f}')
")
        echo "  Difficulty window: [$DIFFICULTY_MIN, $DIFFICULTY_MAX] (iter $iter/$TOTAL_ITERATIONS)"
    else
        export DIFFICULTY_MIN=0.3
        export DIFFICULTY_MAX=0.7
    fi
}

# ============================================
# ITERATION 1: Initialize from base model
# ============================================
if [ "$START_ITER" -le 1 ]; then
    echo ""
    echo "========== ITERATION 1 =========="

    if is_checkpoint_ready "${STORAGE_PATH}/models/${Model_abbr}_questioner_v1"; then
        echo "Questioner v1 checkpoint found, skipping training."
    else
        echo "Training Challenger v1..."
        bash scripts/questioner_train.sh $Base_model $Base_model ${Model_abbr}_questioner_v1 1
    fi

    QUESTIONER_V1_CKPT="$(get_latest_ckpt "${STORAGE_PATH}/models/${Model_abbr}_questioner_v1")"
    echo "Using Questioner v1 checkpoint: $QUESTIONER_V1_CKPT"

    if is_checkpoint_ready "${STORAGE_PATH}/models/${Model_abbr}_solver_v1"; then
        echo "Solver v1 checkpoint found, skipping training."
    else
        echo "Training Solver v1..."
        set_difficulty_window 1
        bash scripts/solver_train.sh $SOLVER_BASE_MODEL "$QUESTIONER_V1_CKPT" ${Model_abbr}_solver_v1 1
    fi

    echo "Iteration 1 complete."
else
    echo ""
    echo "========== Skipping iterations 1-$((START_ITER-1)) (resuming from $START_ITER) =========="
fi

# ============================================
# ITERATIONS 2-${TOTAL_ITERATIONS}: Co-evolution loop
# ============================================
LOOP_START=$((START_ITER > 2 ? START_ITER : 2))
for i in $(seq $LOOP_START $TOTAL_ITERATIONS); do
    prev=$((i-1))
    
    echo ""
    echo "========== ITERATION $i =========="
    
    # Get previous iteration checkpoints
    SOLVER_PREV_CKPT="$(get_latest_ckpt "${STORAGE_PATH}/models/${Model_abbr}_solver_v${prev}")"
    QUESTIONER_PREV_CKPT="$(get_latest_ckpt "${STORAGE_PATH}/models/${Model_abbr}_questioner_v${prev}")"
    
    # Skip questioner training if checkpoint already exists and is merged
    if is_checkpoint_ready "${STORAGE_PATH}/models/${Model_abbr}_questioner_v${i}"; then
        echo "Questioner v${i} checkpoint found, skipping training."
    else
        echo "Training Challenger v${i}..."
        bash scripts/questioner_train.sh "$SOLVER_PREV_CKPT" "$QUESTIONER_PREV_CKPT" ${Model_abbr}_questioner_v${i} $i
    fi

    QUESTIONER_CUR_CKPT="$(get_latest_ckpt "${STORAGE_PATH}/models/${Model_abbr}_questioner_v${i}")"

    # Skip solver training if checkpoint already exists and is merged
    if is_checkpoint_ready "${STORAGE_PATH}/models/${Model_abbr}_solver_v${i}"; then
        echo "Solver v${i} checkpoint found, skipping training."
    else
        echo "Training Solver v${i}..."
        set_difficulty_window $i
        bash scripts/solver_train.sh "$SOLVER_PREV_CKPT" "$QUESTIONER_CUR_CKPT" ${Model_abbr}_solver_v${i} $i
    fi

    # End-of-iter cleanup: iter ${prev}'s checkpoints are no longer needed
    # by any future iteration (iter $((i+1)) will use solver_v${i} and
    # questioner_v${i} as its inputs, not v${prev}).
    #
    # Two triggers:
    #   AUTO_PUSH_HF=1               -> intermediates are on the Hub, safe to delete
    #   LOCAL_CLEANUP_INTERMEDIATE=1 -> delete intermediates anyway (local-only training);
    #                                   use this when AUTO_PUSH_HF is disabled but disk is tight.
    # KEEP_ITER_1=1 (default) preserves iter 1 as a reference snapshot;
    # set KEEP_ITER_1=0 to allow deleting it after iter 2 completes.
    SHOULD_CLEANUP=0
    if [ "${AUTO_PUSH_HF:-0}" = "1" ] || [ "${LOCAL_CLEANUP_INTERMEDIATE:-0}" = "1" ]; then
        SHOULD_CLEANUP=1
    fi
    if [ "$SHOULD_CLEANUP" = "1" ] && [ "$prev" -ge 1 ]; then
        if [ "$prev" -eq 1 ] && [ "${KEEP_ITER_1:-1}" = "1" ]; then
            echo "Keeping iter 1 checkpoints (KEEP_ITER_1=1)."
        else
            echo "Cleaning up local iter ${prev} checkpoints..."
            rm -rf "${STORAGE_PATH}/models/${Model_abbr}_questioner_v${prev}" || true
            rm -rf "${STORAGE_PATH}/models/${Model_abbr}_solver_v${prev}" || true
        fi
    fi

    echo "Iteration $i complete."
done

echo ""
echo "========================================"
echo "R-Zero training complete!"
echo "Final models saved at:"
echo "  Challenger: ${STORAGE_PATH}/models/${Model_abbr}_questioner_v${TOTAL_ITERATIONS}"
echo "  Solver:     ${STORAGE_PATH}/models/${Model_abbr}_solver_v${TOTAL_ITERATIONS}"
echo "========================================"

# ============================================
# Compute diversity metrics across iterations
# ============================================
echo ""
echo "Computing diversity metrics..."
# Note: Questions are saved during solver training, so the experiment prefix is _solver
python scripts/compute_diversity_metrics.py \
    --experiment ${Model_abbr}_solver \
    --iterations $TOTAL_ITERATIONS \
    --output "${STORAGE_PATH}/analysis/${Model_abbr}/diversity_metrics.json"

echo ""
echo "========================================"
echo "All done! Results at:"
echo "  Diversity: ${STORAGE_PATH}/analysis/${Model_abbr}/diversity_metrics.json"
echo "========================================"
