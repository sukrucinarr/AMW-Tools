JOB_NAME=voxels_caching
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
RECONSTRUCTED_SAMPLES_CACHE_PATH="$PRITTI_EXP_ROOT/exp/training_lvae_model/samples_caching/$LVAE_TIMESTAMP/samples_cache"
RECONSTRUCTED_SAMPLES_CACHE_SPLIT="val"
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/training_lvae_model/$JOB_NAME/$LVAE_TIMESTAMP"
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_autoencoder.py \
py_func=voxels_caching \
seed=$SEED \
job_name=$JOB_NAME \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
cache.reconstructed_samples_cache_path=$RECONSTRUCTED_SAMPLES_CACHE_PATH \
cache.reconstructed_samples_cache_split=$RECONSTRUCTED_SAMPLES_CACHE_SPLIT \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP \
worker.threads_per_node=16
