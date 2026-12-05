JOB_NAME=samples_caching
GENERATED_SAMPLES_CACHE_PATH="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/$JOB_NAME/$LVAE_TIMESTAMP/samples_cache"
DIFFUSION_CHECKPOINT="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/training_dit_b_model/$LVAE_TIMESTAMP/checkpoint"
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/$JOB_NAME/$LVAE_TIMESTAMP"
DIFFUSION_MODEL=dit_b_model # [dit_s_model, dit_b_model, dit_l_model, dit_xl_model]
GENERATED_SAMPLES_CACHE_SIZE=100 # 50000 for generation metrics
NUM_INFERENCE_TIMESTEPS=250 # from DiT
GUIDANCE_SCALE=4.0 # [1, 1.25, 1.5] for metrics from DiT
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_diffusion.py \
py_func=samples_caching \
seed=$SEED \
job_name=$JOB_NAME \
+diffusion=training_dit_model \
diffusion_model=$DIFFUSION_MODEL \
diffusion_checkpoint=$DIFFUSION_CHECKPOINT \
cache.generated_samples_cache_path=$GENERATED_SAMPLES_CACHE_PATH \
cache.generated_samples_cache_size=$GENERATED_SAMPLES_CACHE_SIZE \
num_inference_timesteps=$NUM_INFERENCE_TIMESTEPS \
guidance_scale=$GUIDANCE_SCALE \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP
