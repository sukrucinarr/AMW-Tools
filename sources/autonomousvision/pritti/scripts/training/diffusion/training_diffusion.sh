JOB_NAME=training_dit_b_model
LATENT_CACHE_PATH=$PRITTI_EXP_ROOT/exp/training_lvae_model/latent_caching/$LVAE_TIMESTAMP/latent_cache
DIFFUSION_CACHE_PATH=$PRITTI_EXP_ROOT/exp/training_dit_model/$JOB_NAME/$JOB_NAME/$LVAE_TIMESTAMP/diffusion_cache
AUTOENCODER_CHECKPOINT="$PRITTI_EXP_ROOT/exp/training_lvae_model/training_lvae_model/$LVAE_TIMESTAMP/checkpoints/epoch\=$LVAE_EPOCH-step\=$LVAE_STEP.ckpt"
OUTPUT_DIR=$PRITTI_EXP_ROOT/exp/training_dit_model/$JOB_NAME/$JOB_NAME/$LVAE_TIMESTAMP

DIFFUSION_CHECKPOINT=null # set for weight initialization / continue training
DIFFUSION_MODEL=dit_b_model # [dit_s_model, dit_b_model, dit_l_model, dit_xl_model]
GUIDANCE_SCALE=4.0
CLEANUP_DIFFUSION_CACHE=False
SEED=0

BATCH_SIZE=64
NUM_EPOCHS=1000

accelerate launch $PRITTI_DEVKIT_ROOT/pritti/script/run_diffusion.py \
py_func=training \
seed=$SEED \
job_name=$JOB_NAME \
+diffusion=training_dit_model \
diffusion_model=$DIFFUSION_MODEL \
cache.latent_cache_path=$LATENT_CACHE_PATH \
cache.diffusion_cache_path=$DIFFUSION_CACHE_PATH \
guidance_scale=$GUIDANCE_SCALE \
cache.cleanup_diffusion_cache=$CLEANUP_DIFFUSION_CACHE \
autoencoder_checkpoint=$AUTOENCODER_CHECKPOINT \
diffusion_checkpoint=$DIFFUSION_CHECKPOINT \
num_epochs=$NUM_EPOCHS \
data_loader.params.batch_size=$BATCH_SIZE \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP
