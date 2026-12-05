SEED=0
TIMESTAMP=$(date +"%Y.%m.%d.%H.%M.%S")
AUTOENCODER_CACHE_PATH=$PRITTI_CACHE_ROOT/autoencoder_cache
JOB_NAME=training_lvae_model
AUTOENCODER_CHECKPOINT=null
OUTPUT_DIR=$PRITTI_EXP_ROOT/exp/training_lvae_model/$JOB_NAME/$TIMESTAMP

BATCH_SIZE=32
TRAIN_EPOCHS=300
TRAIN_LR=1e-4

python $PRITTI_DEVKIT_ROOT/pritti/script/run_autoencoder.py \
py_func=training \
seed=$SEED \
+autoencoder=training_lvae_model \
autoencoder_checkpoint=$AUTOENCODER_CHECKPOINT \
job_name=$JOB_NAME \
data_augmentation=lvae_no_augmentation \
cache.autoencoder_cache_path=$AUTOENCODER_CACHE_PATH \
data_loader.params.batch_size=$BATCH_SIZE \
lightning.trainer.params.max_epochs=$TRAIN_EPOCHS \
optimizer.lr=$TRAIN_LR \
output_dir=$OUTPUT_DIR \
experiment_uid=$TIMESTAMP \
lr_scheduler=one_cycle_lr
