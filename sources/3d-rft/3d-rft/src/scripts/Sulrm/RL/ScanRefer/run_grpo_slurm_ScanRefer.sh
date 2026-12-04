#!/usr/bin/env bash
#SBATCH --job-name=3D_RFT_GRPO
#SBATCH --nodes=1
#SBATCH --gpus-per-node=4
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=48:00:00
#SBATCH --output=slurm-%x-%j.out
#SBATCH --error=slurm-%x-%j.err
#SBATCH --qos=lv0b
#SBATCH --partition=DGX

set -euo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-${SLURM_SUBMIT_DIR:-$(pwd)}}"
DATA_ROOT="${DATA_ROOT:-$PROJECT_ROOT/3D-RFT-data}"
MODEL_ROOT="${MODEL_ROOT:-$PROJECT_ROOT/pretrained_weights}"
OUTPUT_ROOT="${OUTPUT_ROOT:-$PROJECT_ROOT/logs}"
DEEPSPEED_CONFIG="${DEEPSPEED_CONFIG:-$PROJECT_ROOT/src/r1-v/local_scripts/zero3.json}"

MODEL_PATH="${MODEL_PATH:-$MODEL_ROOT/Qwen2.5-VL-3B-Instruct}"
DATASET_PATH="${DATASET_PATH:-$DATA_ROOT/ScanRefer_train_64.78K.json}"

mkdir -p "$OUTPUT_ROOT"
cd "$PROJECT_ROOT"
export DATA_ROOT
export PYTHONPATH="$PROJECT_ROOT/src/r1-v/src:${PYTHONPATH:-}"

# SLURM-provided rendezvous variables for torchrun
export MASTER_ADDR="$(scontrol show hostnames "$SLURM_JOB_NODELIST" | head -n1)"
export MASTER_PORT="${MASTER_PORT:-12365}"

echo "MASTER_ADDR=$MASTER_ADDR MASTER_PORT=$MASTER_PORT"

# Run the distributed training
torchrun --nproc_per_node=4 \
    --nnodes="${SLURM_NNODES:-1}" \
    --node_rank="${SLURM_NODEID:-0}" \
    "$PROJECT_ROOT/src/r1-v/src/open_r1/grpo.py" \
    --output_dir "$OUTPUT_ROOT/Qwen2.5-VL-3B-Instruct-ScanRefer-GRPO-4GPU" \
    --model_name_or_path "$MODEL_PATH" \
    --dataset_name "$DATASET_PATH" \
    --deepspeed "$DEEPSPEED_CONFIG" \
    --max_prompt_length 16384 \
    --max_completion_length 768 \
    --per_device_train_batch_size 1 \
    --gradient_accumulation_steps 1 \
    --learning_rate 1e-6 \
    --lr_scheduler_type "cosine" \
    --weight_decay 0.01 \
    --bf16 \
    --logging_steps 1 \
    --gradient_checkpointing true \
    --temporal true \
    --len_control true \
    --attn_implementation flash_attention_2 \
    --max_pixels 401408 \
    --num_train_epochs 1 \
    --run_name 3D-RFT-ScanRefer-GRPO \
    --save_steps 200 \
    --beta 0.04 \
    --max_grad_norm 5 \
    --save_only_model false \
    --num_generations 8  # number of outputs G in grpo, reduce it would lead to faster training and smaller memory cost but higher variance  
