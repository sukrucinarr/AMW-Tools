#!/bin/bash
# Eval driver:
#   bash scripts/run_ovu.sh [GPU_ID] [MODEL_SIZE] [BLOCK_SIZE] [COMPRESS_FRAMES] [METHOD] [DATASET] [MAX_FRAMES] [DATA_PATH?]
# Defaults to Qwen2-VL-{MODEL_SIZE}B-Instruct unless OVU_MODEL_PATH is set.
MODEL_PATH=${OVU_MODEL_PATH:-Qwen/Qwen2-VL-${2}B-Instruct}
BLOCK_SIZE=$3
COMPRESS_FRAME_NUM=$4
COMPRESSION_METHOD=$5
COMPRESSION_LAYER_MODE=${OVU_COMPRESSION_LAYER_MODE:-bottom25}
if [ -n "${OVU_EXP_TAG:-}" ]; then
  EXP_TAG="${OVU_EXP_TAG}"
else
  EXP_TAG=${2}B_${BLOCK_SIZE}_${COMPRESS_FRAME_NUM}_${COMPRESSION_METHOD}
fi
MAX_FRAMES_NUM=$7
DATA_PATH=${8:-}
DATA_ARG=""
[ -n "$DATA_PATH" ] && DATA_ARG="--data_path $DATA_PATH"

# Hugging Face defaults to ~/.cache/huggingface — often hits $HOME disk quota on clusters.
# Override unless the user already set HF_HOME / HF_HUB_CACHE.
if [ -z "${HF_HOME:-}" ] && [ -z "${HF_HUB_CACHE:-}" ]; then
  if [ -n "${SCRATCH:-}" ]; then
    export HF_HOME="${SCRATCH}/.cache/huggingface"
  else
    export HF_HOME="$(cd "$(dirname "$0")/.." && pwd)/.hf_cache/huggingface"
  fi
  export HF_HUB_CACHE="${HF_HOME}/hub"
fi
mkdir -p "${HF_HUB_CACHE:-$HF_HOME/hub}" 2>/dev/null || true

PYTHON="${PYTHON:-python3}"
# Avoid broken Pillow in ~/.local shadowing conda (e.g. missing libjpeg.so.62).
export PYTHONNOUSERSITE="${PYTHONNOUSERSITE:-1}"
# Optional: EXTRA_PY_ARGS="--max_eval_samples 200" bash scripts/run_ovu.sh ...
CUDA_VISIBLE_DEVICES=$1 "$PYTHON" inference.py \
    --dataset $6 \
    $DATA_ARG \
    --output_dir results/ovu \
    --exp_tag $EXP_TAG \
    --use_block_processing \
    --block_size $BLOCK_SIZE \
    --compress_frame_num $COMPRESS_FRAME_NUM \
    --model_path $MODEL_PATH \
    --load_dumped \
    --compression_method $COMPRESSION_METHOD \
    --compression_layer_mode $COMPRESSION_LAYER_MODE \
    --max_frames_num $MAX_FRAMES_NUM \
    ${EXTRA_PY_ARGS:-}