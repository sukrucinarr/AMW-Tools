JOB_NAME=outpainting
LATENT_CACHE_PATH=$PRITTI_EXP_ROOT/exp/training_lvae_model/latent_caching/$LVAE_TIMESTAMP/latent_cache
DIFFUSION_CHECKPOINT="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/training_dit_b_model/$LVAE_TIMESTAMP/checkpoint"
AUTOENCODER_CHECKPOINT="$PRITTI_EXP_ROOT/exp/training_lvae_model/training_lvae_model/$LVAE_TIMESTAMP/checkpoints/epoch\=$LVAE_EPOCH-step\=$LVAE_STEP.ckpt"
OUTPUT_DIR="$PRITTI_EXP_ROOT/exp/training_dit_model/training_dit_b_model/$JOB_NAME/iterative_outpainting/$LVAE_TIMESTAMP"
DIFFUSION_MODEL=dit_b_model # [dit_s_model, dit_b_model, dit_l_model, dit_xl_model]
NUM_INFERENCE_TIMESTEPS=250
GUIDANCE_SCALE=4.0
TARGET_BLOCKS=5
DIRECTION="up"
LABEL=1
OUTPAINTING_EXAMPLES=50
SAVE_LAYOUT=False
SEED=0

python $PRITTI_DEVKIT_ROOT/pritti/script/run_diffusion.py \
py_func=iterative_outpainting \
seed=$SEED \
job_name=$JOB_NAME \
+diffusion=training_dit_model \
diffusion_model=$DIFFUSION_MODEL \
cache.latent_cache_path=$LATENT_CACHE_PATH \
diffusion_checkpoint=$DIFFUSION_CHECKPOINT \
autoencoder_checkpoint=$AUTOENCODER_CHECKPOINT \
num_inference_timesteps=$NUM_INFERENCE_TIMESTEPS \
guidance_scale=$GUIDANCE_SCALE \
outpainting.progressive.target_blocks=$TARGET_BLOCKS \
outpainting.progressive.direction=$DIRECTION \
outpainting.label=$LABEL \
outpainting.outpainting_examples=$OUTPAINTING_EXAMPLES \
outpainting.progressive.save_layout=$SAVE_LAYOUT \
output_dir=$OUTPUT_DIR \
experiment_uid=$LVAE_TIMESTAMP
