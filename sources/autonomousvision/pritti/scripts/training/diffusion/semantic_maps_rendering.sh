JOB_NAME=semantic_maps_rendering
GENERATED_SAMPLES_CACHE_PATH="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/samples_caching/$LVAE_TIMESTAMP/samples_cache"
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/$JOB_NAME/$LVAE_TIMESTAMP"
GENERATED_SAMPLES_CACHE_SIZE=50000 # 50K for generation metrics
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_diffusion.py \
py_func=semantic_maps_rendering \
seed=$SEED \
job_name=$JOB_NAME \
+diffusion=training_dit_model \
cache.generated_samples_cache_path=$GENERATED_SAMPLES_CACHE_PATH \
cache.generated_samples_cache_size=$GENERATED_SAMPLES_CACHE_SIZE \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP \
worker.threads_per_node=16
