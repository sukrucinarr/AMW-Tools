SEED=0
JOB_NAME=preprocessing
TIMESTAMP=$(date +"%Y.%m.%d.%H.%M.%S")
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/semantic_cache
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/$JOB_NAME/semantic_maps_rendering/$TIMESTAMP"

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=preprocessing \
seed=$SEED \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
feature_builders=semantic_maps_feature_builder \
job_name=$JOB_NAME \
output_dir=$OUTPUT_DIR \
worker.threads_per_node=16