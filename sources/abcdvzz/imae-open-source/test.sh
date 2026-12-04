export CUDA_VISIBLE_DEVICES=1


accelerate launch --main_process_port=29519 test_stage_i2v_audio_cvvae.py  --config configs/train/stage_i2v_audio_test_cvvae.yaml

