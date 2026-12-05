JOB_NAME=samples_caching
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
AUTOENCODER_CHECKPOINT="$PRITTI_EXP_ROOT/exp/training_lvae_model/training_lvae_model/$LVAE_TIMESTAMP/checkpoints/epoch\=$LVAE_EPOCH-step\=$LVAE_STEP.ckpt"
RECONSTRUCTED_SAMPLES_CACHE_SPLIT="val"
OUTPUT_DIR=$PRITTI_EXP_ROOT/exp/training_lvae_model/$JOB_NAME/$LVAE_TIMESTAMP
BATCH_SIZE=64
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_autoencoder.py \
py_func=samples_caching \
seed=$SEED \
job_name=$JOB_NAME \
+autoencoder=training_lvae_model \
autoencoder_checkpoint=$AUTOENCODER_CHECKPOINT \
data_augmentation=lvae_no_augmentation \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
cache.reconstructed_samples_cache_split=$RECONSTRUCTED_SAMPLES_CACHE_SPLIT \
data_loader.params.drop_last=False \
data_loader.params.batch_size=$BATCH_SIZE \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP
