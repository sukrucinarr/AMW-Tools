SEED=0
JOB_NAME=preprocessing
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
VISUALIZATION_SPLIT="val"
VISUALIZATION_NUM_SAMPLES=100
TIMESTAMP=$(date +"%Y.%m.%d.%H.%M.%S")
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/$JOB_NAME/samples_visualization/$TIMESTAMP"

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=samples_visualization \
seed=$SEED \
job_name=$JOB_NAME \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
visualization_split=$VISUALIZATION_SPLIT \
visualization_num_samples=$VISUALIZATION_NUM_SAMPLES \
output_dir=$OUTPUT_DIR \
experiment_uid=$TIMESTAMP
