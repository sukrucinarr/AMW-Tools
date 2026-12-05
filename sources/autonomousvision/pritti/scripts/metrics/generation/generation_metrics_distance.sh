JOB_NAME=generation_metrics
SEMANTIC_CACHE_PATH=$PRITTI_CACHE_ROOT/semantic_cache
GENERATED_SAMPLES_CACHE_PATH="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/semantic_map_rendering/$LVAE_TIMESTAMP/semantic_cache"
OUTPUT_DIR=$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/$JOB_NAME/$LVAE_TIMESTAMP
GENERATED_SAMPLES_CACHE_SIZE=50000
DISTANCE_THRESHOLD=10
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_metrics.py \
py_func=generation_distance \
seed=$SEED \
job_name=$JOB_NAME \
cache.semantic_cache_path=$SEMANTIC_CACHE_PATH \
cache.generated_samples_cache_path=$GENERATED_SAMPLES_CACHE_PATH \
cache.generated_samples_cache_size=$GENERATED_SAMPLES_CACHE_SIZE \
cache.distance_threshold=$DISTANCE_THRESHOLD \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP