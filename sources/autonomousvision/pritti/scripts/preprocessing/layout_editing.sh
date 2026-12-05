SEED=0
JOB_NAME=preprocessing
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/$JOB_NAME/layout_editing"

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=layout_editing \
seed=$SEED \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
output_dir=$OUTPUT_DIR \
job_name=$JOB_NAME