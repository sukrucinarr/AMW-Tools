SEED=0
JOB_NAME=preprocessing
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/voxel_cache

python $PRITTI_DEVKIT_ROOT/pritti/script/run_preprocessing.py \
py_func=preprocessing \
seed=$SEED \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
feature_builders=voxel_feature_builder \
job_name=$JOB_NAME \
worker.threads_per_node=16