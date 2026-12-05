SEED=0
JOB_NAME=preprocessing
TIMESTAMP=$(date +"%Y.%m.%d.%H.%M.%S")
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/$JOB_NAME/dataset_statistics/$TIMESTAMP"


python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=dataset_statistics \
seed=$SEED \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
job_name=$JOB_NAME \
output_dir=$OUTPUT_DIR