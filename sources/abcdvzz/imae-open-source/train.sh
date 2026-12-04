export CUDA_VISIBLE_DEVICES=1,2,3;

accelerate launch --main_process_port=29507 train_stage_i2v_audio_cvvae.py --config configs/train/stage_i2v_audio_cvvae.yaml