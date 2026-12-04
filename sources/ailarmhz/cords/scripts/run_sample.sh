#!/bin/bash
# Quick sample run: 7B Qwen2.5-VL with CoRDS compression on the bundled sample video.
MODEL_PATH=Qwen/Qwen2.5-VL-7B-Instruct
BLOCK_SIZE=32
COMPRESS_FRAME_NUM=24
COMPRESSION_METHOD=cords
COMPRESSION_LAYER_MODE=bottom25
EXP_TAG=7B_${BLOCK_SIZE}_${COMPRESS_FRAME_NUM}_${COMPRESSION_METHOD}
MAX_FRAMES_NUM=768

CUDA_VISIBLE_DEVICES=$1 python3 inference.py \
    --dataset sample \
    --output_dir results/sample \
    --exp_tag $EXP_TAG \
    --use_block_processing \
    --block_size $BLOCK_SIZE \
    --compress_frame_num $COMPRESS_FRAME_NUM \
    --model_path $MODEL_PATH \
    --compression_method $COMPRESSION_METHOD \
    --compression_layer_mode $COMPRESSION_LAYER_MODE \
    --max_frames_num $MAX_FRAMES_NUM --verbose