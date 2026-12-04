set -x

PROJECT_NAME="MedVR_3B_DAPO_debug"
EXPERIMENT_NAME="MedVR_3B_DAPO_debug"

export SAVE_CHECKPOINT_DIR=/mnt/wlcb/jiangzheng/Experiments/MedVR/ckpts
# export VLLM_ATTENTION_BACKEND=XFORMERS # vllm + qwen2-7b with flash_attn has some issues

Anatomy_Identification_TRAIN='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Anatomy_Identification/train.parquet'
Anatomy_Identification_TEST='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Anatomy_Identification/test.parquet'

Disease_Diagnosis_TRAIN='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Disease_Diagnosis/train.parquet'
Disease_Diagnosis_TEST='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Disease_Diagnosis/test.parquet'

Lesion_Grading_TRAIN='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Lesion_Grading/train.parquet'
Lesion_Grading_TEST='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Lesion_Grading/test.parquet'

Modality_Recognition_TRAIN='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Modality_Recognition/train.parquet'
Modality_Recognition_TEST='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Modality_Recognition/test.parquet'

Other_Biological_Attributes_TRAIN='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Other_Biological_Attributes/train.parquet'
Other_Biological_Attributes_TEST='/mnt/wlcb/jiangzheng/Datasets/MedVR/question_type/Other_Biological_Attributes/test.parquet'

CUSTOM_STOP='["</tool_call>"]'
LOSS_AGG_MODE="token-mean"

# export WORKING_DIR=${WORKING_DIR:-"${PWD}"}
# export RUNTIME_ENV=${RUNTIME_ENV:-"${WORKING_DIR}/verl/trainer/runtime_env.yaml"}

REF_MODEL_PATH=/mnt/wlcb/jiangzheng/Models/Qwen2.5-VL-3B-Instruct
PYTHONUNBUFFERED=1 python3 -m recipe.deepeyes_v2.main_dapo \
    +debug=False \
    +vs_debug=False \
    data.train_files=[${Anatomy_Identification_TRAIN},${Disease_Diagnosis_TRAIN},${Lesion_Grading_TRAIN},${Modality_Recognition_TRAIN},${Other_Biological_Attributes_TRAIN}] \
    data.val_files=[${Anatomy_Identification_TEST},${Disease_Diagnosis_TEST},${Lesion_Grading_TEST},${Modality_Recognition_TEST},${Other_Biological_Attributes_TEST}] \
    data.train_batch_size=512 \
    data.gen_batch_size=256 \
    data.max_prompt_length=8192\
    data.max_response_length=16384 \
    data.return_raw_chat=True \
    data.filter_overlong_prompts=False \
    data.filter_overlong_prompts_workers=16 \
    algorithm.adv_estimator=grpo \
    algorithm.use_kl_in_reward=False \
    algorithm.kl_ctrl.kl_coef=0.0 \
    actor_rollout_ref.model.path=${REF_MODEL_PATH} \
    algorithm.filter_groups.enable=True \
    algorithm.filter_groups.max_num_gen_batches=64 \
    algorithm.filter_groups.metric=score \
    actor_rollout_ref.model.use_remove_padding=True \
    actor_rollout_ref.model.enable_gradient_checkpointing=True \
    actor_rollout_ref.actor.optim.lr=1e-6 \
    actor_rollout_ref.actor.clip_ratio_low=0.2 \
    actor_rollout_ref.actor.clip_ratio_high=0.28 \
    actor_rollout_ref.actor.clip_ratio_c=10.0 \
    actor_rollout_ref.actor.ppo_mini_batch_size=256 \
    actor_rollout_ref.actor.ppo_micro_batch_size_per_gpu=8 \
    actor_rollout_ref.actor.use_kl_loss=False \
    actor_rollout_ref.actor.kl_loss_coef=0.0 \
    actor_rollout_ref.actor.kl_loss_type=low_var_kl \
    actor_rollout_ref.actor.entropy_coeff=0.0 \
    actor_rollout_ref.actor.loss_agg_mode=${LOSS_AGG_MODE} \
    actor_rollout_ref.actor.checkpoint.save_contents=['model','hf_model','optimizer','extra'] \
    actor_rollout_ref.actor.ulysses_sequence_parallel_size=1 \
    actor_rollout_ref.rollout.log_prob_micro_batch_size_per_gpu=16 \
    actor_rollout_ref.rollout.tensor_model_parallel_size=1 \
    actor_rollout_ref.rollout.name=vllm \
    actor_rollout_ref.rollout.n=16 \
    actor_rollout_ref.rollout.temperature=1 \
    actor_rollout_ref.rollout.max_num_batched_tokens=32768 \
    actor_rollout_ref.rollout.gpu_memory_utilization=0.8 \
    actor_rollout_ref.rollout.enforce_eager=False \
    actor_rollout_ref.rollout.free_cache_engine=False \
    actor_rollout_ref.rollout.enable_chunked_prefill=False \
    actor_rollout_ref.actor.fsdp_config.param_offload=True \
    actor_rollout_ref.actor.fsdp_config.optimizer_offload=True \
    actor_rollout_ref.ref.log_prob_micro_batch_size_per_gpu=16 \
    actor_rollout_ref.ref.fsdp_config.param_offload=True \
    actor_rollout_ref.rollout.agent.activate_agent=True \
    actor_rollout_ref.rollout.agent.tool_name_key=env_name \
    actor_rollout_ref.rollout.agent.single_response_max_tokens=10240 \
    actor_rollout_ref.rollout.agent.max_turns=6 \
    actor_rollout_ref.rollout.agent.concurrent_workers=8 \
    actor_rollout_ref.rollout.agent.custom_stop=${CUSTOM_STOP} \
    actor_rollout_ref.rollout.agent.show_tqdm=True \
    reward_model.reward_manager=dapo \
    critic.cliprange_value=50 \
    critic.model.path=${REF_MODEL_PATH} \
    critic.model.fsdp_config.param_offload=True \
    critic.model.fsdp_config.optimizer_offload=True \
    critic.ppo_micro_batch_size_per_gpu=1 \
    trainer.critic_warmup=0 \
    trainer.logger=['console','wandb','rl_logging_board'] \
    trainer.val_before_train=True \
    trainer.n_gpus_per_node=${NPROC_PER_NODE} \
    trainer.nnodes=${WORLD_SIZE} \
    trainer.save_freq=4 \
    trainer.test_freq=4 \
    trainer.project_name=${PROJECT_NAME} \
    trainer.experiment_name=${EXPERIMENT_NAME} \
    trainer.default_local_dir=${SAVE_CHECKPOINT_DIR}/${PROJECT_NAME}/${EXPERIMENT_NAME} \
    +trainer.tensorboard_dir=${SAVE_CHECKPOINT_DIR}/logs/tensorboard \
    +trainer.rl_logging_board_dir=${SAVE_CHECKPOINT_DIR}/logs/rl_logging_board \
    trainer.total_epochs=32 2>&1 | tee ${SAVE_CHECKPOINT_DIR}/logs/${EXPERIMENT_NAME}.log
