#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="${PROJECT_ROOT:-$(cd "$SCRIPT_DIR/../../../../../.." && pwd)}"
DATA_ROOT="${DATA_ROOT:-$PROJECT_ROOT/3D-RFT-data}"
MODEL_ROOT="${MODEL_ROOT:-$PROJECT_ROOT/pretrained_weights}"
OUTPUT_ROOT="${OUTPUT_ROOT:-$PROJECT_ROOT/logs}"

MODEL_PATH="${MODEL_PATH:-$MODEL_ROOT/Qwen2.5-VL-3B-Instruct-ScanRefer-Scan2Cap-ScanNet-Det-Template-VGGT}"
DATASET_PATH="${DATASET_PATH:-$DATA_ROOT/ScanNetDet_train_144.16K.json}"
VGGT_PATH="${VGGT_PATH:-$MODEL_ROOT/VGGT-1B}"

RESUME_ARGS=()
if [[ -n "${RESUME_FROM_CHECKPOINT:-}" ]]; then
  RESUME_ARGS=(--resume_from_checkpoint "$RESUME_FROM_CHECKPOINT")
fi

export TRITON_CACHE_DIR="${TRITON_CACHE_DIR:-$PROJECT_ROOT/.cache/triton/${USER:-user}}"
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}"
mkdir -p "$TRITON_CACHE_DIR" "$OUTPUT_ROOT"
cd "$PROJECT_ROOT"
export DATA_ROOT
export PYTHONPATH="$PROJECT_ROOT/src/r1-v/src:${PYTHONPATH:-}"

# Run with python directly for easier pdb/traceback debugging
# Or use 'deepspeed --num_gpus=1' to test DeepSpeed logic
python "$PROJECT_ROOT/src/r1-v/src/open_r1/grpo_grounding_vgllm_threedod.py" \
  --output_dir "$OUTPUT_ROOT/debug-ScanNetDet-3D-RFT" \
  --model_name_or_path "$MODEL_PATH" \
  --dataset_name "$DATASET_PATH" \
  --max_prompt_length 20000 \
  --max_completion_length 768 \
  --per_device_train_batch_size 1 \
  --gradient_accumulation_steps 1 \
  --learning_rate 1e-6 \
  --lr_scheduler_type "cosine" \
  --weight_decay 0.01 \
  --max_pixels $((252*28*28)) \
  --min_pixels $((242*28*28)) \
  --resized_height 784 \
  --resized_width 1008 \
  --bf16 \
  --logging_steps 1 \
  --gradient_checkpointing true \
  --temporal true \
  --len_control true \
  --attn_implementation flash_attention_2 \
  --num_train_epochs 1 \
  --run_name Qwen2.5-VL-3B-Instruct-ScanRer_ScanNet_Det_Scan2Cap_GRPO_1GPU_pretrained_bbox3d_iou_frame_reward_VGGT_optimize_trainer \
  --save_steps 400 \
  --vggt_path "$VGGT_PATH" \
  --beta 0.04 \
  "${RESUME_ARGS[@]}" \
  --max_grad_norm 5 \
  --save_only_model false \
  --num_generations 8 \
  --report_to "tensorboard" \
  --use_optimize_trainer True \
  --frame_tolerance 1 \
  --reward_funcs threedod_f1 threedod_iou threedod_format \
  --micro_chunk_size 8 \
  --debug_flag False \
  --save_at_start True \
  --use_dense_supervision False \
  --reference_frame first
