JOB_NAME=reconstruction_metrics
VOXEL_CACHE_PATH=$PRITTI_CACHE_ROOT/voxel_cache
RECONSTRUCTED_SAMPLES_CACHE_PATH=$PRITTI_EXP_ROOT/exp/training_lvae_model/voxels_caching/$LVAE_TIMESTAMP/voxels_cache
OUTPUT_DIR=$PRITTI_EXP_ROOT/exp/training_lvae_model/$JOB_NAME/$LVAE_TIMESTAMP
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_metrics.py \
py_func=voxel_metrics \
seed=$SEED \
job_name=$JOB_NAME \
cache.voxel_cache_path=$VOXEL_CACHE_PATH \
cache.reconstructed_samples_cache_path=$RECONSTRUCTED_SAMPLES_CACHE_PATH \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP \
worker.threads_per_node=16