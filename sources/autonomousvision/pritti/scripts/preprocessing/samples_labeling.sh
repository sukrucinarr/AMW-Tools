SEED=0
JOB_NAME=preprocessing
TIMESTAMP=$(date +"%Y.%m.%d.%H.%M.%S")
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/$JOB_NAME/samples_labeling/$TIMESTAMP"


python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=samples_labeling \
seed=$SEED \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
job_name=$JOB_NAME \
output_dir=$OUTPUT_DIR \
worker.threads_per_node=16