#!/bin/bash
set -x

# ============================ 环境设置 ============================
# 环境变量
# export VERL_LOGGING_LEVEL=DEBUG
# export VLLM_USE_V1=1
# export HYDRA_FULL_ERROR=1
# export VLLM_ATTENTION_BACKEND=XFORMERS # vllm + qwen2-7b with flash_attn has some issues

export PYTHONUNBUFFERED=1
export TORCH_CUDA_ARCH_LIST="9.0"

# ============================ 基础配置 ============================
# 项目名称
PROJECT_NAME="MedVR_7B"
EXPERIMENT_NAME="MedVR_7B_OmniMedVQA"

# 文件路径
BASEDIR=./Experiments/MedVR_ALL

# ============================ 数据配置 ============================
# 数据参数
TRAIN_BATCH_SIZE=512         # 训练批次大小
PPO_MINI_BATCH_SIZE=256           # PPO小批次大小
MAX_PROMPT_LENGTH=8196           # 最大提示长度
MAX_RESPONSE_LENGTH=20480  # 最大响应长度(4*4096)

# 数据文件路径
OMNIMED_DATASET_TRAIN="Datasets/omnimed.parquet"


# ============================ 模型配置 ============================
ACTOR_MODEL_PATH=Models/Qwen2.5-VL-7B-Instruct

# ============================ Reward 配置 ==========================
REWARD_TYPE="seq_level"             
DISTANCE_TYPE="soft_iou_success"

# ============================ Rollout配置 ==========================
ENABLE_VISUAL_REGRPUNDING=True
ROLLOUT_ENGINE="vllm"                # 使用vllm引擎
TEMPERATURE=1.0
ROLLOUT_N=16                        # 每个样本生成的响应数量
INITIAL_ROLLOUTS=8                 # 初始rollout数量
BEAM_SIZE=2                        # beam size
BRANCH_PROBABILITY=0.5             # branch probability
Entropy_weight=0.2

CUSTOM_STOP='["</tool_call>"]'


python3 -m verl.trainer.main_ppo \
    +debug=False \
    +vs_debug=False \
    data.train_files=[${OMNIMED_DATASET_TRAIN}] \
    data.val_files=[${OMNIMED_DATASET_TRAIN}] \
    data.train_batch_size=${TRAIN_BATCH_SIZE} \
    data.max_prompt_length=${MAX_PROMPT_LENGTH} \
    data.max_response_length=${MAX_RESPONSE_LENGTH} \
    data.return_raw_chat=True \
    data.filter_overlong_prompts=False \
    data.filter_overlong_prompts_workers=16 \
    algorithm.adv_estimator=grpo \
    algorithm.norm_adv_by_std_in_grpo=False \
    actor_rollout_ref.actor.loss_agg_mode="seq-mean-token-sum-norm" \
    algorithm.kl_ctrl.kl_coef=0.0 \
    actor_rollout_ref.model.path=${ACTOR_MODEL_PATH} \
    actor_rollout_ref.model.use_remove_padding=True \
    actor_rollout_ref.actor.optim.lr=1e-6 \
    actor_rollout_ref.actor.ppo_mini_batch_size=${PPO_MINI_BATCH_SIZE} \
    actor_rollout_ref.actor.ppo_micro_batch_size_per_gpu=8 \
    actor_rollout_ref.actor.fsdp_config.param_offload=False \
    actor_rollout_ref.actor.fsdp_config.optimizer_offload=False \
    actor_rollout_ref.actor.use_kl_loss=False \
    actor_rollout_ref.actor.kl_loss_coef=0.0 \
    actor_rollout_ref.actor.kl_loss_type=low_var_kl \
    actor_rollout_ref.actor.entropy_coeff=0.0 \
    actor_rollout_ref.actor.clip_ratio_low=0.2 \
    actor_rollout_ref.actor.clip_ratio_high=0.28 \
    actor_rollout_ref.actor.checkpoint.save_contents=['model','hf_model','optimizer','extra'] \
    actor_rollout_ref.actor.ulysses_sequence_parallel_size=1 \
    actor_rollout_ref.ref.log_prob_micro_batch_size_per_gpu=16 \
    actor_rollout_ref.ref.fsdp_config.param_offload=False \
    actor_rollout_ref.rollout.log_prob_micro_batch_size_per_gpu=16 \
    actor_rollout_ref.rollout.tensor_model_parallel_size=1 \
    actor_rollout_ref.rollout.name=${ROLLOUT_ENGINE} \
    actor_rollout_ref.rollout.temperature=${TEMPERATURE} \
    actor_rollout_ref.rollout.n=${ROLLOUT_N} \
    actor_rollout_ref.rollout.max_num_batched_tokens=32768 \
    actor_rollout_ref.rollout.gpu_memory_utilization=0.95 \
    actor_rollout_ref.rollout.enforce_eager=False \
    actor_rollout_ref.rollout.free_cache_engine=False \
    actor_rollout_ref.rollout.enable_chunked_prefill=False \
    actor_rollout_ref.rollout.agent.activate_agent=True \
    actor_rollout_ref.rollout.agent.tool_name_key=env_name \
    actor_rollout_ref.rollout.agent.single_response_max_tokens=4096 \
    actor_rollout_ref.rollout.agent.max_turns=6 \
    actor_rollout_ref.rollout.agent.concurrent_workers=32 \
    actor_rollout_ref.rollout.agent.show_tqdm=True \
    actor_rollout_ref.rollout.agent.custom_stop=${CUSTOM_STOP} \
    actor_rollout_ref.rollout.agent.enable_visual_regrounding=${ENABLE_VISUAL_REGRPUNDING} \
    actor_rollout_ref.rollout.agent.initial_rollouts=${INITIAL_ROLLOUTS} \
    actor_rollout_ref.rollout.agent.beam_size=${BEAM_SIZE} \
    actor_rollout_ref.rollout.agent.entropy_weight=${Entropy_weight} \
    actor_rollout_ref.rollout.agent.branch_probability=${BRANCH_PROBABILITY} \
    reward_model.reward_manager=consensus \
    +reward_model.reward_kwargs.reward_type=${REWARD_TYPE} \
    +reward_model.reward_kwargs.distance_type=${DISTANCE_TYPE} \
    trainer.critic_warmup=0 \
    trainer.logger=['console','wandb','rl_logging_board'] \
    trainer.val_before_train=False \
    trainer.n_gpus_per_node=${NPROC_PER_NODE} \
    trainer.nnodes=${WORLD_SIZE} \
    trainer.save_freq=8 \
    trainer.test_freq=10000 \
    trainer.project_name=${PROJECT_NAME} \
    trainer.experiment_name=${EXPERIMENT_NAME} \
    trainer.default_local_dir=${BASEDIR}/${PROJECT_NAME}/${EXPERIMENT_NAME} \
    +trainer.rl_logging_board_dir=${BASEDIR}/logs/rl_logging_board \
    trainer.total_epochs=32 2>&1 | tee ${BASEDIR}/logs/${EXPERIMENT_NAME}.log