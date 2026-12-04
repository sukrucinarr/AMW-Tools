# Copyright 2025 The HuggingFace Team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
import textwrap
from collections import defaultdict
from typing import Any, Callable, Optional, Union
import random

import torch
import torch.utils.data
import transformers
from datasets import Dataset, IterableDataset
from einops import rearrange
from packaging import version
from transformers import (
    AriaForConditionalGeneration,
    AriaProcessor,
    AutoModelForCausalLM,
    AutoModelForSequenceClassification,
    AutoProcessor,
    AutoTokenizer,
    AutoConfig,
    GenerationConfig,
    PreTrainedModel,
    PreTrainedTokenizerBase,
    Qwen2VLForConditionalGeneration,
    Qwen2_5_VLForConditionalGeneration,
    Trainer,
    TrainerCallback,
    is_wandb_available,
)
from transformers.integrations.deepspeed import is_deepspeed_zero3_enabled
from transformers.utils import is_peft_available, is_apex_available

from trl.data_utils import apply_chat_template, is_conversational, maybe_apply_chat_template
from trl.models import create_reference_model, prepare_deepspeed, unwrap_model_for_generation
from trl.trainer.grpo_config import GRPOConfig
from trl.trainer.utils import generate_model_card, get_comet_experiment_url

from qwen_vl_utils import process_vision_info
from model.modeling_qwen2_5_vl_vgllm import Qwen2_5_VLForConditionalGenerationWithVGGT
from model.vggt.models.vggt import VGGT
from .utils import process_image_unified_vggt, resolve_data_path

import copy

local_rank = int(os.environ.get("LOCAL_RANK", 0))
torch.cuda.set_device(local_rank)

if is_peft_available():
    from peft import PeftConfig, get_peft_model

if is_wandb_available():
    import wandb

if is_apex_available():
    from apex import amp

from torch import nn
from transformers.trainer_utils import has_length
from transformers.utils import is_sagemaker_mp_enabled, is_torch_xpu_available, is_torch_mlu_available, is_torch_musa_available, is_torch_npu_available, is_torch_mps_available
from transformers.training_args import OptimizerNames
from accelerate.state import DistributedType
from typing import Dict, Any, Union
from transformers.utils import is_sagemaker_mp_enabled
# Top of file (near other imports)
try:
    from transformers.utils import is_sagemaker_mp_enabled
except Exception:
    # Very old/new Transformers—just return False
    def is_sagemaker_mp_enabled() -> bool:
        return False

# Optional: try to import smp_forward_backward if it exists in this version
try:
    from transformers.trainer_pt_utils import smp_forward_backward  # old Transformers only
    _HAS_SMP_FWD_BWD = True
except Exception:
    _HAS_SMP_FWD_BWD = False

def _slice_like_batch(x, s, e, B):
    # Slice only tensors that have first dim == B; pass others through unchanged.
    if torch.is_tensor(x) and x.dim() > 0 and x.size(0) == B:
        return x[s:e]
    return x

def _slice_kwargs(kwargs: Dict[str, Any], s: int, e: int, B: int) -> Dict[str, Any]:
    return {k: _slice_like_batch(v, s, e, B) for k, v in kwargs.items()}

def _slice_batch_list(batch_list, s, e):
    return batch_list[s:e]

def _slice_batch_dict(batch_dict, s, e):
    out = {}
    for k, v in batch_dict.items():
        if torch.is_tensor(v) and v.dim() > 0 and v.size(0) >= e:
            out[k] = v[s:e]
        elif isinstance(v, list) and len(v) >= e:
            out[k] = v[s:e]
        else:
            out[k] = v  # non-batched scalar/const
    return out

def _repeat_for_generations(x, repeat_n):
    if torch.is_tensor(x) and x.dim() > 0:
        # common shapes:
        #   pixel_values: (B, C, H, W) or (B, F, C, H, W)
        #   image_grid_thw: (B, 3)
        return x.repeat_interleave(repeat_n, dim=0)
    return x

from contextlib import contextmanager
from .utils import GPUMonitor

@contextmanager
def phase(mon, name):      
    # GPU monitoring
    mon.set_phase(name)
    try:
        yield
    finally:
        mon.set_phase("idle")

# What we call a reward function is a callable that takes a list of prompts and completions and returns a list of
# rewards. When it's a string, it's a model ID, so it's loaded as a pretrained model.
RewardFunc = Union[str, PreTrainedModel, Callable[[list, list], list[float]]]

import os, torch

try:
    from peft import LoraConfig, get_peft_model, set_peft_model_state_dict
    _HAS_PEFT = True
except Exception:
    _HAS_PEFT = False

def _split_by_keywords(sd, keywords=("lora", "vggt")):
    buckets = {k: {} for k in keywords}
    other = {}
    for name, param in sd.items():
        lname = name.lower()
        hit = False
        for k in keywords:
            if k in lname:
                buckets[k][name] = param
                hit = True
                break
        if not hit:
            other[name] = param
    return buckets, other

def _safe_load(module, state_dict, name="", strict=False):
    if not state_dict:
        return
    missing, unexpected = module.load_state_dict(state_dict, strict=strict)
    print(f"[{name}] loaded. missing={len(missing)} unexpected={len(unexpected)}")
    if missing[:5]:    print("  missing[:5]:", missing[:5])
    if unexpected[:5]: print("  unexpected[:5]:", unexpected[:5])

def _pad_to_length(t: torch.Tensor, tgt_len: int, pad_id: int) -> torch.Tensor:
    # Right-pad to tgt_len
    if t.size(1) == tgt_len:
        return t
    assert t.size(1) < tgt_len
    pad = t.new_full((t.size(0), tgt_len - t.size(1)), pad_id)
    return torch.cat([t, pad], dim=1)

class Qwen2VLGRPOTrainerOptimizeVGLLM(Trainer):
    """
    Trainer for the Group Relative Policy Optimization (GRPO) method. This algorithm was initially proposed in the
    paper [DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models](https://huggingface.co/papers/2402.03300).

    Example:

    ```python
    from datasets import load_dataset
    from trl import GRPOTrainer

    dataset = load_dataset("trl-lib/tldr", split="train")

    trainer = GRPOTrainer(
        model="Qwen/Qwen2-0.5B-Instruct",
        reward_funcs="weqweasdas/RM-Gemma-2B",
        train_dataset=dataset,
    )

    trainer.train()
    ```

    Args:
        model (`Union[str, PreTrainedModel]`):
            Model to be trained. Can be either:

            - A string, being the *model id* of a pretrained model hosted inside a model repo on huggingface.co, or
              a path to a *directory* containing model weights saved using
              [`~transformers.PreTrainedModel.save_pretrained`], e.g., `'./my_model_directory/'`. The model is
              loaded using [`~transformers.AutoModelForCausalLM.from_pretrained`] with the keywork arguments
              in `args.model_init_kwargs`.
            - A [`~transformers.PreTrainedModel`] object. Only causal language models are supported.
        reward_funcs (`Union[RewardFunc, list[RewardFunc]]`):
            Reward functions to be used for computing the rewards. To compute the rewards, we call all the reward
            functions with the prompts and completions and sum the rewards. Can be either:

            - A single reward function, such as:
                - A string: The *model ID* of a pretrained model hosted inside a model repo on huggingface.co, or a
                path to a *directory* containing model weights saved using
                [`~transformers.PreTrainedModel.save_pretrained`], e.g., `'./my_model_directory/'`. The model is loaded
                using [`~transformers.AutoModelForSequenceClassification.from_pretrained`] with `num_labels=1` and the
                keyword arguments in `args.model_init_kwargs`.
                - A [`~transformers.PreTrainedModel`] object: Only sequence classification models are supported.
                - A custom reward function: The function is provided with the prompts and the generated completions,
                  plus any additional columns in the dataset. It should return a list of rewards. For more details, see
                  [Using a custom reward function](#using-a-custom-reward-function).
            - A list of reward functions, where each item can independently be any of the above types. Mixing different
            types within the list (e.g., a string model ID and a custom reward function) is allowed.
        args ([`GRPOConfig`], *optional*, defaults to `None`):
            Configuration for this trainer. If `None`, a default configuration is used.
        train_dataset ([`~datasets.Dataset`] or [`~datasets.IterableDataset`]):
            Dataset to use for training. It must include a column `"prompt"`. Any additional columns in the dataset is
            ignored. The format of the samples can be either:

            - [Standard](dataset_formats#standard): Each sample contains plain text.
            - [Conversational](dataset_formats#conversational): Each sample contains structured messages (e.g., role
              and content).
        eval_dataset ([`~datasets.Dataset`], [`~datasets.IterableDataset`] or `dict[str, Union[Dataset, IterableDataset]]`):
            Dataset to use for evaluation. It must meet the same requirements as `train_dataset`.
        processing_class ([`~transformers.PreTrainedTokenizerBase`], *optional*, defaults to `None`):
            Processing class used to process the data. The padding side must be set to "left". If `None`, the
            processing class is loaded from the model's name with [`~transformers.AutoTokenizer.from_pretrained`].
        reward_processing_classes (`Union[PreTrainedTokenizerBase, list[PreTrainedTokenizerBase]]`, *optional*, defaults to `None`):
            Processing classes corresponding to the reward functions specified in `reward_funcs`. Can be either:

            - A single processing class: Used when `reward_funcs` contains only one reward function.
            - A list of processing classes: Must match the order and length of the reward functions in `reward_funcs`.
            If set to `None`, or if an element of the list corresponding to a [`~transformers.PreTrainedModel`] is
            `None`, the tokenizer for the model is automatically loaded using [`~transformers.AutoTokenizer.from_pretrained`].
            For elements in `reward_funcs` that are custom reward functions (not [`~transformers.PreTrainedModel`]),
            the corresponding entries in `reward_processing_classes` are ignored.
        callbacks (list of [`~transformers.TrainerCallback`], *optional*, defaults to `None`):
            List of callbacks to customize the training loop. Will add those to the list of default callbacks
            detailed in [here](https://huggingface.co/docs/transformers/main_classes/callback).

            If you want to remove one of the default callbacks used, use the [`~transformers.Trainer.remove_callback`]
            method.
        optimizers (`tuple[torch.optim.Optimizer, torch.optim.lr_scheduler.LambdaLR]`, *optional*, defaults to `(None, None)`):
            A tuple containing the optimizer and the scheduler to use. Will default to an instance of [`AdamW`] on your
            model and a scheduler given by [`get_linear_schedule_with_warmup`] controlled by `args`.
        peft_config ([`~peft.PeftConfig`], *optional*, defaults to `None`):
            PEFT configuration used to wrap the model. If `None`, the model is not wrapped.
    """

    def __init__(
        self,
        model: Union[str, PreTrainedModel],
        reward_funcs: Union[RewardFunc, list[RewardFunc]],
        args: GRPOConfig = None,
        script_args = None,
        train_dataset: Optional[Union[Dataset, IterableDataset]] = None,
        eval_dataset: Optional[Union[Dataset, IterableDataset, dict[str, Union[Dataset, IterableDataset]]]] = None,
        processing_class: Optional[PreTrainedTokenizerBase] = None,
        reward_processing_classes: Optional[Union[PreTrainedTokenizerBase, list[PreTrainedTokenizerBase]]] = None,
        callbacks: Optional[list[TrainerCallback]] = None,
        optimizers: tuple[Optional[torch.optim.Optimizer], Optional[torch.optim.lr_scheduler.LambdaLR]] = (None, None),
        peft_config: Optional["PeftConfig"] = None,
        max_pixels: Optional[int] = 12845056,
        min_pixels: Optional[int] = 3136,
        attn_implementation: str = "flash_attention_2",
        extra_args = None,
        model_args = None,
    ):
        # Args
        if args is None:
            model_name = model if isinstance(model, str) else model.config._name_or_path
            model_name = model_name.split("/")[-1]
            args = GRPOConfig(f"{model_name}-GRPO")
            
        # debug
        print(f"**********")
        print(f"name of the model: {model}")
        # Models
        # Trained model
        model_init_kwargs = args.model_init_kwargs or {}
        model_init_kwargs["attn_implementation"] = attn_implementation
        self.use_vggt = True if extra_args.vggt_path else False
        if isinstance(model, str):
            model_id = model
            torch_dtype = model_init_kwargs.get("torch_dtype")
            if isinstance(torch_dtype, torch.dtype) or torch_dtype == "auto" or torch_dtype is None:
                pass  # torch_dtype is already a torch.dtype or "auto" or None
            elif isinstance(torch_dtype, str):  # it's a str, but not "auto"
                torch_dtype = getattr(torch, torch_dtype)
                model_init_kwargs["torch_dtype"] = torch_dtype
            else:
                raise ValueError(
                    "Invalid `torch_dtype` passed to `GRPOConfig`. Expected either 'auto' or a string representing "
                    f"a `torch.dtype` (e.g., 'float32'), but got {torch_dtype}."
                )
            # Disable caching if gradient checkpointing is enabled (not supported)
            model_init_kwargs["use_cache"] = (
                False if args.gradient_checkpointing else model_init_kwargs.get("use_cache")
            )
            if extra_args.vggt_path and os.path.exists(extra_args.vggt_path):

                config = AutoConfig.from_pretrained(model_args.model_name_or_path)
                # if hasattr(config, "use_vggt_feature") and config.use_vggt_feature != model_args.use_vggt_feature:
                #     raise ValueError(
                #         "The use_vggt_feature in config and model_args are not consistent. "
                #         "Please check the model config."
                #     )
                setattr(config, "use_vggt_feature", self.use_vggt)
                setattr(config, "use_dense_supervision", extra_args.use_dense_supervision)
                setattr(config, "reference_frame", extra_args.reference_frame)
                if 'vggt' in model_args.model_name_or_path.lower():
                    model = Qwen2_5_VLForConditionalGenerationWithVGGT.from_pretrained(
                        pretrained_model_name_or_path=model_args.model_name_or_path,
                        config=config,
                        # cache_dir=model_args.cache_dir,
                        attn_implementation=attn_implementation,
                        torch_dtype=(torch.bfloat16 if args.bf16 else None),
                    )
                else:
                    model = Qwen2_5_VLForConditionalGenerationWithVGGT.from_pretrained(
                        pretrained_model_name_or_path=model_args.model_name_or_path,
                        config=config,
                        # cache_dir=model_args.cache_dir,
                        attn_implementation=attn_implementation,
                        torch_dtype=(torch.bfloat16 if args.bf16 else None),
                        vggt_model_path=extra_args.vggt_path,
                    )
            elif "Qwen2-VL" in model_id:
                model = Qwen2VLForConditionalGeneration.from_pretrained(model, **model_init_kwargs)
            elif "Qwen2.5-VL" in model_id:
                model = Qwen2_5_VLForConditionalGeneration.from_pretrained(model, **model_init_kwargs)
            elif "Aria" in model_id:
                model_init_kwargs.pop("use_cache")
                model = AriaForConditionalGeneration.from_pretrained(model, **model_init_kwargs)
            else:
                model = Qwen2_5_VLForConditionalGeneration.from_pretrained(model, **model_init_kwargs)
                # model = Qwen2VLForConditionalGeneration.from_pretrained(model, **model_init_kwargs)
        else:
            model_id = model.config._name_or_path
            if args.model_init_kwargs is not None:
                raise ValueError(
                    "You passed `model_init_kwargs` to the `GRPOConfig`, but your model is already instantiated. "
                    "This argument can only be used when the `model` argument is a string."
                )

        if peft_config is not None:
            model = get_peft_model(model, peft_config)

        #self.ref_model = None
        # Reference model
        if is_deepspeed_zero3_enabled():
            if extra_args.vggt_path and os.path.exists(extra_args.vggt_path):
                config = AutoConfig.from_pretrained(model_args.model_name_or_path)
                # if hasattr(config, "use_vggt_feature") and config.use_vggt_feature != model_args.use_vggt_feature:
                #     raise ValueError(
                #         "The use_vggt_feature in config and model_args are not consistent. "
                #         "Please check the model config."
                #     )
                setattr(config, "use_vggt_feature", self.use_vggt)
                setattr(config, "use_dense_supervision", extra_args.use_dense_supervision)
                setattr(config, "reference_frame", extra_args.reference_frame)
                if 'vggt' in model_args.model_name_or_path.lower():
                    self.ref_model = Qwen2_5_VLForConditionalGenerationWithVGGT.from_pretrained(
                        pretrained_model_name_or_path=model_args.model_name_or_path,
                        config=config,
                        # cache_dir=model_args.cache_dir,
                        attn_implementation=attn_implementation,
                        torch_dtype=(torch.bfloat16 if args.bf16 else None),
                    )
                else:
                    self.ref_model = Qwen2_5_VLForConditionalGenerationWithVGGT.from_pretrained(
                        pretrained_model_name_or_path=model_args.model_name_or_path,
                        config=config,
                        # cache_dir=model_args.cache_dir,
                        attn_implementation=attn_implementation,
                        torch_dtype=(torch.bfloat16 if args.bf16 else None),
                        vggt_model_path=extra_args.vggt_path,
                    )
            elif "Qwen2-VL" in model_id:
                self.ref_model = Qwen2VLForConditionalGeneration.from_pretrained(model_id, **model_init_kwargs)
            elif "Qwen2.5-VL" in model_id:
                self.ref_model = Qwen2_5_VLForConditionalGeneration.from_pretrained(model_id, **model_init_kwargs)
            elif "Aria" in model_id:
                self.ref_model = AriaForConditionalGeneration.from_pretrained(model_id, **model_init_kwargs)
            else:
                self.ref_model = Qwen2_5_VLForConditionalGeneration.from_pretrained(model_id, **model_init_kwargs)
                # self.ref_model = Qwen2VLForConditionalGeneration.from_pretrained(model_id, **model_init_kwargs)
        elif peft_config is None:
            # If PEFT configuration is not provided, create a reference model based on the initial model.
            self.ref_model = create_reference_model(model)
        else:
            self.ref_model = None

        # Processing class
        if processing_class is None:
            if "Qwen2-VL" in model_id or "Qwen2.5-VL" in model_id or "Aria" in model_id or True:
                processing_class = AutoProcessor.from_pretrained(model_id)
                pad_token_id = processing_class.tokenizer.pad_token_id
                processing_class.pad_token_id = pad_token_id
                processing_class.eos_token_id = processing_class.tokenizer.eos_token_id
                if "Qwen" in model_id or "Qwen2.5-VL" in model_id or "vgllm" in model_id:  # NOTE: FIX this to include more models
                    processing_class.image_processor.max_pixels = max_pixels
                    processing_class.image_processor.min_pixels = min_pixels
            else:
                processing_class = AutoTokenizer.from_pretrained(model.config._name_or_path, padding_side="left")
                pad_token_id = processing_class.pad_token_id

        # Reward functions
        if not isinstance(reward_funcs, list):
            reward_funcs = [reward_funcs]
        for i, reward_func in enumerate(reward_funcs):
            if isinstance(reward_func, str):
                reward_funcs[i] = AutoModelForSequenceClassification.from_pretrained(
                    reward_func, num_labels=1, **model_init_kwargs
                )
        self.reward_funcs = reward_funcs

        # Reward processing class
        if reward_processing_classes is None:
            reward_processing_classes = [None] * len(reward_funcs)
        elif not isinstance(reward_processing_classes, list):
            reward_processing_classes = [reward_processing_classes]
        else:
            if len(reward_processing_classes) != len(reward_funcs):
                raise ValueError("The number of reward processing classes must match the number of reward functions.")

        for i, (reward_processing_class, reward_func) in enumerate(zip(reward_processing_classes, reward_funcs)):
            if isinstance(reward_func, PreTrainedModel):
                if reward_processing_class is None:
                    reward_processing_class = AutoTokenizer.from_pretrained(reward_func.config._name_or_path)
                if reward_processing_class.pad_token_id is None:
                    reward_processing_class.pad_token = reward_processing_class.eos_token
                # The reward model computes the reward for the latest non-padded token in the input sequence.
                # So it's important to set the pad token ID to the padding token ID of the processing class.
                reward_func.config.pad_token_id = reward_processing_class.pad_token_id
                reward_processing_classes[i] = reward_processing_class
        self.reward_processing_classes = reward_processing_classes

        # Data collator
        def data_collator(features):  # No data collation is needed in GRPO
            return features

        # Training arguments
        self.max_prompt_length = args.max_prompt_length
        self.max_completion_length = args.max_completion_length  # = |o_i| in the GRPO paper
        self.num_generations = args.num_generations  # = G in the GRPO paper
        self.temporal = script_args.temporal
        self.generation_config = GenerationConfig(
            max_new_tokens=self.max_completion_length,
            do_sample=True,
            top_p=0.95,  
            temperature=1, # HACK
            num_return_sequences=self.num_generations,
            pad_token_id=pad_token_id,
        )
        self.shuffled_num_generations = self.num_generations // 2
        self.shuffled_generation_config = GenerationConfig(
            max_new_tokens=self.max_completion_length,
            do_sample=True,
            top_p=0.95,  
            temperature=1, # HACK
            num_return_sequences=self.shuffled_num_generations,
            pad_token_id=pad_token_id,
        )
        
        self.dummy_generation_config = GenerationConfig(
            max_new_tokens=1,
            do_sample=True,
            top_p=0.95,  
            temperature=1, # HACK
            num_return_sequences=1,
            pad_token_id=pad_token_id,
        )
        self.len_control = script_args.len_control
        self.beta = args.beta
        if hasattr(extra_args, "group_chunk"):
            self.group_chunk = extra_args.group_chunk
            self.group_chunk_size = extra_args.group_chunk_size
            self.group_chunk_gen_seed = extra_args.group_chunk_gen_seed
            print("Using group chunking with group_chunk_size =", self.group_chunk_size)

        if hasattr(extra_args, "micro_chunk_size"):
            self.micro_chunk_size = extra_args.micro_chunk_size
            print("Using micro chunk size =", self.micro_chunk_size)

        if hasattr(extra_args, "save_at_start"):
            self.save_at_start = extra_args.save_at_start

        # The trainer estimates the number of FLOPs (floating-point operations) using the number of elements in the
        # input tensor associated with the key "input_ids". However, in GRPO, the sampled data does not include the
        # "input_ids" key. Instead, the available keys is "prompt". As a result, the trainer issues the warning:
        # "Could not estimate the number of tokens of the input, floating-point operations will not be computed." To
        # suppress this warning, we set the "estimate_tokens" key in the model's "warnings_issued" dictionary to True.
        # This acts as a flag to indicate that the warning has already been issued.
        model.warnings_issued["estimate_tokens"] = True

        # Initialize the metrics
        self._metrics = defaultdict(list)

        super().__init__(
            model=model,
            args=args,
            data_collator=data_collator,
            train_dataset=train_dataset,
            eval_dataset=eval_dataset,
            processing_class=processing_class,
            callbacks=callbacks,
            optimizers=optimizers,
        )

        # Gradient accumulation requires scaled loss. Normally, loss scaling in the parent class depends on whether the
        # model accepts loss-related kwargs. Since we compute our own loss, this check is irrelevant. We set
        # self.model_accepts_loss_kwargs to False to enable scaling.
        self.model_accepts_loss_kwargs = False

        if self.ref_model is not None:
            if self.is_deepspeed_enabled:
                self.ref_model = prepare_deepspeed(self.ref_model, self.accelerator)
            else:
                self.ref_model = self.accelerator.prepare_model(self.ref_model, evaluation_mode=True)

            if self.ref_model is not None:
                for p in self.ref_model.parameters():
                    p.requires_grad_(False)

        for i, reward_func in enumerate(self.reward_funcs):
            if isinstance(reward_func, PreTrainedModel):
                self.reward_funcs[i] = self.accelerator.prepare_model(reward_func, evaluation_mode=True)

        self.print_trainable_parameters()

    def print_trainable_parameters(self):
        """
        Print all trainable parameters (requires_grad=True), plus a summary.
        Call this after the model is fully constructed, PEFT applied, and
        any freezing (e.g. vggt) has been done.
        """
        if hasattr(self, "is_world_process_zero") and not self.is_world_process_zero():
            # Only print on rank 0 in distributed
            return

        total_params = 0
        trainable_params = 0

        print("\n========== Trainable / Frozen Parameters ==========")
        for name, param in self.model.named_parameters():
            numel = param.numel()
            total_params += numel
            if param.requires_grad:
                trainable_params += numel
                status = "TRAINABLE"
            else:
                status = "FROZEN"

            # You can comment out this line if it’s too verbose:
            print(f"[{status:9}] {name:80} shape={tuple(param.shape)}, numel={numel}")

        # pct = 100.0 * trainable_params / max(1, total_params)
        # print("---------------------------------------------------")
        # print(f"Total params:     {total_params:,}")
        # print(f"Trainable params: {trainable_params:,} ({pct:.2f}%)")
        # print("===================================================\n")

    def _maybe_save_step0_checkpoint(self):
        # Only if requested (opt-in) and only once
        if not getattr(self, "save_at_start", False):
            return
        if getattr(self, "_did_save_step0", False):
            return

        # Make sure optimizer/scheduler exist so scheduler.pt & rng states are saved
        if self.optimizer is None or self.lr_scheduler is None:
            try:
                self.create_optimizer_and_scheduler(num_training_steps=1)
            except TypeError:
                # older TF versions use positional arg
                self.create_optimizer_and_scheduler(1)

        # Temporarily force global_step=0 so filenames/metadata are consistent
        prev_step = self.state.global_step
        self.state.global_step = 0

        # Use Trainer's native checkpoint writer (identical format as later checkpoints)
        # trial=None and metrics={} are fine here
        self._save_checkpoint(model=self.model, trial=None)

        # Restore state & mark as done
        self.state.global_step = prev_step
        self._did_save_step0 = True

    def training_step(self,
                      model: nn.Module,
                    inputs: Dict[str, Union[torch.Tensor, Any]],
                    num_items_in_batch=None,
                      )-> torch.Tensor:
        
        # self._maybe_save_step0_checkpoint()
        
        model.train()
        if hasattr(self.optimizer, "train") and callable(self.optimizer.train):
            self.optimizer.train()

        from transformers.utils import is_sagemaker_mp_enabled
        if is_sagemaker_mp_enabled():
            loss_mb = smp_forward_backward(model, inputs, self.args.gradient_accumulation_steps)
            return loss_mb.reduce_mean().detach().to(self.args.device)

        # Phase A (no-grad): precompute completions, masks, rewards, advantages for the whole batch
        with torch.no_grad():
            phaseA = self._phaseA_precompute(model, inputs)

         # Unpack Phase A artifacts (keep original variable names)
        prompt_completion_ids = phaseA["prompt_completion_ids"]
        prompt_length         = phaseA["prompt_length"]
        completion_mask       = phaseA["completion_mask"]
        rewards_per_func      = phaseA["rewards_per_func"]
        rewards               = phaseA["rewards"]
        std_grouped_rewards   = phaseA["std_grouped_rewards"]
        advantages            = phaseA["advantages"]
        temporal_rewards      = phaseA.get("temporal_rewards", None)
        prompt_inputs_for_scoring = phaseA["prompt_inputs_for_scoring"]
        # Optional (add these in _phaseA_precompute if you have videos too)
        images_per_row        = phaseA.get("images_per_row", None)  # list[int], len == rows
        videos_per_row        = phaseA.get("videos_per_row", None)  # list[int], len == rows

        total_rows = prompt_completion_ids.size(0)
        micro_chunk_size = getattr(
            self, "micro_chunk_size",
            max(1, min(total_rows, self.args.per_device_train_batch_size * self.num_generations)),
        )

        # ---------------- Build per-row token prefix maps for packed images/videos ----------------
        # Images are often packed across the batch as (N_image_tokens_total, D) with a separate (N_images_total, 3) THW grid.
        # We turn that into per-row token spans using images_per_row + image_grid_thw.
        image_grid_thw = prompt_inputs_for_scoring.get("image_grid_thw", None)           # (N_images_total, 3)
        pixel_values   = prompt_inputs_for_scoring.get("pixel_values", None)             # (N_image_tokens_total, D)

        image_prefix_tokens = None
        image_prefix_images = None  # per-row cumulative count of images → to slice image_grid_thw
        if (image_grid_thw is not None) and (pixel_values is not None) and (images_per_row is not None):
            assert image_grid_thw.dim() == 2 and image_grid_thw.size(-1) == 3, \
                f"Expected image_grid_thw of shape (N_images_total, 3), got {tuple(image_grid_thw.shape)}"
            assert len(images_per_row) == total_rows, \
                f"images_per_row length {len(images_per_row)} != total_rows {total_rows}"

            # tokens per image = T * H * W  (T may be 1 for images)
            image_tokens_per_image = (
                image_grid_thw[:, 0] * image_grid_thw[:, 1] * image_grid_thw[:, 2]
            ).to(torch.long)  # (N_images_total,)


        # Videos (optional): do the same if you have global packing for clips/frames
        video_grid_thw      = prompt_inputs_for_scoring.get("video_grid_thw", None)         # (N_clips_total, 3) or alike
        pixel_values_videos = prompt_inputs_for_scoring.get("pixel_values_videos", None)    # (N_video_tokens_total, D)

        video_prefix_tokens = None
        video_prefix_clips  = None
        if (video_grid_thw is not None) and (pixel_values_videos is not None) and (videos_per_row is not None):
            assert video_grid_thw.dim() == 2 and video_grid_thw.size(-1) == 3, \
                f"Expected video_grid_thw of shape (N_clips_total, 3), got {tuple(video_grid_thw.shape)}"
            assert len(videos_per_row) == total_rows, \
                f"videos_per_row length {len(videos_per_row)} != total_rows {total_rows}"

            video_tokens_per_clip = (
                video_grid_thw[:, 0] * video_grid_thw[:, 1] * video_grid_thw[:, 2]
            ).to(torch.long)

            per_row_video_token_sums = []
            clip_cursor = 0
            for cnt in videos_per_row:
                if cnt == 0:
                    per_row_video_token_sums.append(torch.tensor(0, device=video_tokens_per_clip.device, dtype=torch.long))
                else:
                    per_row_video_token_sums.append(video_tokens_per_clip[clip_cursor:clip_cursor+cnt].sum())
                clip_cursor += cnt
            assert clip_cursor == video_tokens_per_clip.numel(), \
                f"Consumed {clip_cursor} clips but grid has {video_tokens_per_clip.numel()}"

            per_row_video_token_sums = torch.stack(per_row_video_token_sums)  # (rows,)
            video_prefix_tokens = torch.nn.functional.pad(per_row_video_token_sums.cumsum(0), (1, 0), value=0)  # (rows+1,)

            per_row_clip_sums = torch.tensor(videos_per_row, device=video_tokens_per_clip.device, dtype=torch.long)
            video_prefix_clips = torch.nn.functional.pad(per_row_clip_sums.cumsum(0), (1, 0), value=0)  # (rows+1,)


        # ---------- Phase B (with grad): micro-chunk scoring/backward ----------
        backward_kwargs = {}
        if self.accelerator.distributed_type == DistributedType.DEEPSPEED:
            backward_kwargs["scale_wrt_gas"] = False

        use_apex = getattr(self, "use_apex", False)
        if use_apex:
            from apex import amp  # noqa: F401

        total_loss = 0.0
        chunks = 0    

        # For KL metric aggregation across chunks
        kl_token_sum = torch.tensor(0.0, device=self.accelerator.device)
        kl_count_sum = torch.tensor(0.0, device=self.accelerator.device)

        for row_start in range(0, total_rows, micro_chunk_size):
            row_end = min(total_rows, row_start + micro_chunk_size)

            # Slice variables with original names
            prompt_completion_ids_chunk = prompt_completion_ids[row_start:row_end]
            completion_mask_chunk       = completion_mask[row_start:row_end]
            advantages_chunk            = advantages[row_start:row_end]

            # -------------------- PATCH: Build vision kwargs with correct slicing --------------------
            # Start with pass-through of static kwargs; we will overwrite vision keys explicitly.
            # ---- Slice multimodal kwargs for this micro-chunk using spans ----
            vision_kwargs = {}
            # pass through non-tensor/static fields
            for k, v in prompt_inputs_for_scoring.items():
                if k in ("row_to_img_span", "row_to_vid_span", "img_to_grid_span", "vid_to_grid_span",
                        "images_per_row", "videos_per_row"):
                    continue
                if not isinstance(v, torch.Tensor):
                    vision_kwargs[k] = v

            row_to_img_span = prompt_inputs_for_scoring.get("row_to_img_span", None)
            row_to_vid_span = prompt_inputs_for_scoring.get("row_to_vid_span", None)
            img_to_grid_span = prompt_inputs_for_scoring.get("img_to_grid_span", None)
            vid_to_grid_span = prompt_inputs_for_scoring.get("vid_to_grid_span", None)
            images_per_row_all = prompt_inputs_for_scoring.get("images_per_row", None)
            videos_per_row_all = prompt_inputs_for_scoring.get("videos_per_row", None)

            def _gather_by_index_spans(flat_bank, spans):
                """Concatenate slices from a flat bank given a list of (start,end) spans in *the same* flat index space."""
                if flat_bank is None or spans is None:
                    return None
                pieces = []
                for s, e in spans:
                    if e > s:
                        pieces.append(flat_bank[s:e])
                if len(pieces) == 0:
                    return None
                return torch.cat(pieces, dim=0)

            def _expand_rows_to_image_indices(row_spans, rs, re):
                """Return a list of (img_start,img_end) spans for rows [rs,re), preserving order."""
                if row_spans is None:
                    return None
                return [row_spans[r] for r in range(rs, re)]

            def _flatten_image_index_spans_to_grid_spans(index_spans, index2grid_spans):
                """Map image/video index spans to grid spans in the flattened bank."""
                if index_spans is None or index2grid_spans is None:
                    return None
                grid_spans = []
                for (i_s, i_e) in index_spans:
                    # for every image index in [i_s, i_e), append its grid span
                    for img_idx in range(i_s, i_e):
                        grid_spans.append(index2grid_spans[img_idx])
                return grid_spans

            # Expected counts for sanity (optional)
            exp_imgs_chunk = sum(images_per_row_all[row_start:row_end]) if images_per_row_all is not None else None
            exp_vids_chunk = sum(videos_per_row_all[row_start:row_end]) if videos_per_row_all is not None else None

            # ----- IMAGES -----
            if ("pixel_values" in prompt_inputs_for_scoring) and ("image_grid_thw" in prompt_inputs_for_scoring):
                # 1) Gather the image rows for this chunk
                img_index_spans = _expand_rows_to_image_indices(row_to_img_span, row_start, row_end)
                # 2) Gather the corresponding image_grid_thw rows (image-level)
                if img_index_spans is not None:
                    img_rows_slices = []
                    for (i_s, i_e) in img_index_spans:
                        if i_e > i_s:
                            img_rows_slices.append(prompt_inputs_for_scoring["image_grid_thw"][i_s:i_e])
                    image_grid_thw_chunk = torch.cat(img_rows_slices, dim=0) if len(img_rows_slices) > 0 else None
                else:
                    image_grid_thw_chunk = None
                # 3) Map image indices -> grid spans and slice pixel_values by grid
                grid_spans = _flatten_image_index_spans_to_grid_spans(img_index_spans, img_to_grid_span)
                pixel_values_chunk = _gather_by_index_spans(prompt_inputs_for_scoring["pixel_values"], grid_spans)

                # Conditionally attach only if present (avoid empty tensors)
                if image_grid_thw_chunk is not None:
                    if exp_imgs_chunk is not None:
                        assert image_grid_thw_chunk.size(0) == exp_imgs_chunk, \
                            f"Expected {exp_imgs_chunk} images, got {image_grid_thw_chunk.size(0)} in rows [{row_start},{row_end})"
                    vision_kwargs["image_grid_thw"] = image_grid_thw_chunk
                    assert pixel_values_chunk is not None, "pixel_values_chunk is None while image_grid_thw_chunk exists."
                    vision_kwargs["pixel_values"] = pixel_values_chunk
                # else: omit image keys for zero-image chunks
            
            if "images_vggt_BG" in prompt_inputs_for_scoring:
                images_vggt_BG = prompt_inputs_for_scoring["images_vggt_BG"]  # (B, G, N_img, …)

                rows = torch.arange(row_start, row_end, device=images_vggt_BG.device)
                B, G, *_ = images_vggt_BG.shape

                # map each row index in [0, B*G) to (batch_idx, gen_idx)
                b_idx = rows // G
                g_idx = rows %  G

                # (rows_chunk, N_img, …)
                images_vggt_chunk = images_vggt_BG[b_idx, g_idx]
                vision_kwargs["images_vggt"] = images_vggt_chunk

            # ----- VIDEOS -----
            if ("pixel_values_videos" in prompt_inputs_for_scoring) and ("video_grid_thw" in prompt_inputs_for_scoring):
                vid_index_spans = _expand_rows_to_image_indices(row_to_vid_span, row_start, row_end)
                if vid_index_spans is not None:
                    vid_rows_slices = []
                    for (i_s, i_e) in vid_index_spans:
                        if i_e > i_s:
                            vid_rows_slices.append(prompt_inputs_for_scoring["video_grid_thw"][i_s:i_e])
                    video_grid_thw_chunk = torch.cat(vid_rows_slices, dim=0) if len(vid_rows_slices) > 0 else None
                else:
                    video_grid_thw_chunk = None
                grid_spans_v = _flatten_image_index_spans_to_grid_spans(vid_index_spans, vid_to_grid_span)
                pixel_values_videos_chunk = _gather_by_index_spans(prompt_inputs_for_scoring["pixel_values_videos"], grid_spans_v)

                if video_grid_thw_chunk is not None:
                    if exp_vids_chunk is not None:
                        assert video_grid_thw_chunk.size(0) == exp_vids_chunk, \
                            f"Expected {exp_vids_chunk} videos, got {video_grid_thw_chunk.size(0)} in rows [{row_start},{row_end})"
                    vision_kwargs["video_grid_thw"] = video_grid_thw_chunk
                    assert pixel_values_videos_chunk is not None, "pixel_values_videos_chunk is None while video_grid_thw_chunk exists."
                    vision_kwargs["pixel_values_videos"] = pixel_values_videos_chunk
                # else: omit video keys for zero-video chunks

            # ----------------------------------------------------------------------------------------

            with self.compute_loss_context_manager():
                # Return (loss, kl_sum_chunk, kl_cnt_chunk) to log KL correctly
                loss, kl_sum_chunk, kl_cnt_chunk = self._phaseB_score_chunk(
                    model=model,
                    prompt_completion_ids=prompt_completion_ids_chunk,
                    prompt_length=prompt_length,
                    completion_mask=completion_mask_chunk,
                    advantages=advantages_chunk,
                    vision_kwargs=vision_kwargs,
                    kl_beta=self.beta,
                )

            if use_apex:
                with amp.scale_loss(loss, self.optimizer) as scaled_loss:
                    scaled_loss.backward()
            else:
                self.accelerator.backward(loss, **backward_kwargs)

            total_loss += loss.detach().float()
            chunks += 1

            if kl_sum_chunk is not None:
                kl_token_sum = kl_token_sum + kl_sum_chunk
                kl_count_sum = kl_count_sum + kl_cnt_chunk

        # ---------- Update _metrics (single place; names unchanged) ----------
        # completion_length
        completion_length = self.accelerator.gather_for_metrics(completion_mask.sum(1)).float().mean().item()
        self._metrics["completion_length"].append(completion_length)

        # per-RM means
        reward_per_func_mean = self.accelerator.gather_for_metrics(rewards_per_func).mean(0)
        for i, reward_func in enumerate(self.reward_funcs):
            if isinstance(reward_func, PreTrainedModel):
                reward_func_name = reward_func.config._name_or_path.split("/")[-1]
            else:
                reward_func_name = reward_func.__name__
            self._metrics[f"rewards/{reward_func_name}"].append(reward_per_func_mean[i].item())

        # reward, reward_std
        self._metrics["reward"].append(self.accelerator.gather_for_metrics(rewards).mean().item())
        self._metrics["reward_std"].append(self.accelerator.gather_for_metrics(std_grouped_rewards).mean().item())

        # all_wrong / all_correct
        gathered_rewards = self.accelerator.gather_for_metrics(rewards)
        num_devices = gathered_rewards.size(0) // self.num_generations
        rewards_per_device = gathered_rewards.view(num_devices, self.num_generations)
        wrong_devices = (rewards_per_device <= 1).all(dim=1)
        correct_devices = (rewards_per_device >= 2).all(dim=1)
        self._metrics["all_wrong"].append(wrong_devices.sum().item() / max(1, num_devices))
        self._metrics["all_correct"].append(correct_devices.sum().item() / max(1, num_devices))

        # temporal_rewards
        if temporal_rewards is not None:
            temporal_rewards_list = self.accelerator.gather_for_metrics(temporal_rewards)
            self._metrics["temporal_rewards"].append(
                self.accelerator.gather_for_metrics(temporal_rewards_list).mean().item()
            )

        # KL (averaged across tokens over all rows/chunks), only if beta != 0
        if self.beta != 0.0 and kl_count_sum.item() > 0:
            mean_kl = (kl_token_sum / kl_count_sum).detach()
            self._metrics["kl"].append(self.accelerator.gather_for_metrics(mean_kl).mean().item())

        # ---------- Empty cache parity ----------
        if (
            self.args.torch_empty_cache_steps is not None
            and self.state.global_step % self.args.torch_empty_cache_steps == 0
        ):
            from transformers.utils.import_utils import (
                is_torch_xpu_available, is_torch_mlu_available, is_torch_musa_available,
                is_torch_npu_available, is_torch_mps_available
            )
            if is_torch_xpu_available():
                torch.xpu.empty_cache()
            elif is_torch_mlu_available():
                torch.mlu.empty_cache()
            elif is_torch_musa_available():
                torch.musa.empty_cache()
            elif is_torch_npu_available():
                torch.npu.empty_cache()
            elif is_torch_mps_available(min_version="2.0"):
                torch.mps.empty_cache()
            else:
                torch.cuda.empty_cache()

        mean_loss = total_loss / max(1, chunks)
        if self.args.n_gpu > 1:
            mean_loss = mean_loss.mean()

        return mean_loss.detach()

    def _count_media_occurrences(self, msg, media_kind: str) -> int:
        """
        Count media items of a given kind ("image" or "video") inside a single prompt message.
        Works with structures like:
        [{"role": "...", "content": [ {"type": "video", "video": ...}, {"type": "text", ...}, ... ]}]
        and also legacy items that have a "video" key but no explicit "type".
        """
        count = 0

        def walk(node):
            nonlocal count
            if isinstance(node, list):
                for x in node:
                    walk(x)
            elif isinstance(node, dict):
                # explicit type
                if node.get("type") == media_kind:
                    count += 1
                # legacy: dict contains a media key but no explicit type
                elif media_kind in node and node.get("type") is None:
                    count += 1
                # dive into nested content if present
                if "content" in node:
                    walk(node["content"])

        # Qwen-style prompts are lists of messages; we usually look at the first user message
        root = msg[0] if (isinstance(msg, list) and len(msg) > 0 and isinstance(msg[0], dict)) else msg
        walk(root)
        return count

    @torch.no_grad()
    def _phaseA_precompute(self, model, inputs):

        prompts = [x["prompt"] for x in inputs]
        prompts = [self.sanitize_multimodal_messages(p) for p in prompts]
        videos_per_row = [self._count_media_occurrences(msg, "video") for msg in prompts]
        images_per_row = [self._count_media_occurrences(msg, "image") for msg in prompts]

        prompts_text = [maybe_apply_chat_template(example, self.processing_class)["prompt"] for example in inputs]

        input_copy = copy.deepcopy(inputs[0]['prompt'])
        input_copy = self.remove_none_from_data(input_copy)
        if inputs[0]['data_type'] == 'image':
            input_copy[0]['content'][0]['image'] = resolve_data_path(inputs[0]['path'])
        elif inputs[0]['data_type'] == 'video':
            input_copy[0]['content'][0]['video'] = resolve_data_path(inputs[0]['path'])
        # Multiple-image paths are resolved while constructing the prompt.

        try:
            image_inputs, video_inputs, video_kwargs = process_vision_info(input_copy, return_video_kwargs=True)
        except Exception as exc:
            raise RuntimeError(f"Failed to load media from DATA_ROOT: {exc}") from exc

        prompt_inputs = self.processing_class(
            text=copy.deepcopy(prompts_text),
            images=image_inputs,
            videos=video_inputs,
            return_tensors="pt",
            padding=True,
            padding_side="left",
            add_special_tokens=False,
        )

        if self.use_vggt:
            # HACK: do not resize for VGGT
            if inputs[0]['data_type'] == 'multiple_images':
                image_file = []
                for content in input_copy[0]['content']:
                    if content['type'] == 'image':
                        image_file.append(content['image'])

                image, grid_thw, images_vggt_list = [], [], []
                for file in image_file:
                    ret = process_image_unified_vggt(self.processing_class.image_processor, file)
                    # ret["images_vggt"] is per-image features (no image-dim yet)
                    images_vggt_list.append(ret["images_vggt"])
                    image.append(ret["pixel_values"])
                    grid_thw.append(ret["image_grid_thw"])

                # (N_img, *feat_shape)
                prompt_inputs['images_vggt'] = torch.stack(images_vggt_list, dim=0)  # only images_vggt requires stacking, others are concatenation, as they are flattened in qwen_2_5_v_modeling
                prompt_inputs['pixel_values'] = torch.cat(image, dim=0)
                prompt_inputs['image_grid_thw'] = torch.stack(grid_thw, dim=0)

            B = prompt_inputs["input_ids"].size(0)      # batch size
            feats = prompt_inputs["images_vggt"]        # (N_img, *feat_shape)

            # Make batch dimension: (B, N_img, *feat_shape)
            # use expand (no copy) if you won’t modify per-batch features; otherwise use repeat
            prompt_inputs["images_vggt"] = feats.unsqueeze(0).expand(B, *feats.shape)   # HACK: only works for batch size = 1
            # If you need a materialized tensor per batch, do:
            # prompt_inputs["images_vggt"] = feats.unsqueeze(0).repeat(B, *([1] * feats.dim()))

            assert prompt_inputs["images_vggt"].size(0) == B, \
                f"images_vggt batch size {prompt_inputs['images_vggt'].size(0)} != input_ids batch size {B}"


        prompt_inputs = super()._prepare_inputs(prompt_inputs)

        if self.max_prompt_length is not None:
            prompt_inputs["input_ids"] = prompt_inputs["input_ids"][:, -self.max_prompt_length :]
            prompt_inputs["attention_mask"] = prompt_inputs["attention_mask"][:, -self.max_prompt_length :]

        prompt_ids, prompt_mask = prompt_inputs["input_ids"], prompt_inputs["attention_mask"]
        if self.max_prompt_length is not None:
            prompt_ids = prompt_ids[:, -self.max_prompt_length :]
            prompt_mask = prompt_mask[:, -self.max_prompt_length :]

        if self.temporal and video_inputs:
            indices = torch.randperm(video_inputs[0].size(0))
            shuffled_video_inputs = [video_inputs[0][indices]]
            shuffled_prompt_inputs = self.processing_class(
                text=copy.deepcopy(prompts_text),
                images=image_inputs,
                videos=shuffled_video_inputs,
                return_tensors="pt",
                padding=True,
                padding_side="left",
                add_special_tokens=False,
            )
            shuffled_prompt_inputs = super()._prepare_inputs(shuffled_prompt_inputs)
            shuffled_prompt_ids, shuffled_prompt_mask = shuffled_prompt_inputs["input_ids"], shuffled_prompt_inputs["attention_mask"]
            if self.max_prompt_length is not None:
                shuffled_prompt_ids = shuffled_prompt_ids[:, -self.max_prompt_length :]
                shuffled_prompt_mask = shuffled_prompt_mask[:, -self.max_prompt_length :]
            
        with unwrap_model_for_generation(model, self.accelerator) as unwrapped_model:
            prompt_completion_ids = unwrapped_model.generate(**prompt_inputs, generation_config=self.generation_config)

            prompt_length = prompt_ids.size(1)
            prompt_ids = prompt_completion_ids[:, :prompt_length]
            completion_ids = prompt_completion_ids[:, prompt_length:]
            prompt_mask = prompt_mask.repeat_interleave(self.num_generations, dim=0)

            if self.temporal:
                if video_inputs:
                    shuffled_prompt_completion_ids = unwrapped_model.generate(**shuffled_prompt_inputs, generation_config=self.shuffled_generation_config)
                    shuffled_prompt_length = shuffled_prompt_ids.size(1)
                    shuffled_prompt_ids = shuffled_prompt_completion_ids[:, :shuffled_prompt_length]
                    shuffled_completion_ids = shuffled_prompt_completion_ids[:, shuffled_prompt_length:]
                    shuffled_prompt_mask = prompt_mask.repeat_interleave(self.shuffled_num_generations, dim=0)
                else:
                    shuffled_prompt_completion_ids = unwrapped_model.generate(**prompt_inputs, generation_config=self.dummy_generation_config)

        # if inputs[0]['data_type'] in ['image', 'video']:
        #     print('path:', input_copy[0]['content'][0][inputs[0]['data_type']])
        #     print('problem_id:', inputs[0]['problem_id'])
        #     print('prompt_length:', prompt_length)
        # else:
        #     print('path:', inputs[0]['path'])
        #     print('problem_id:', inputs[0]['problem_id'])
        #     print('prompt_length:', prompt_length)

        # ===== completion mask (first EOS) =====
        is_eos = completion_ids == self.processing_class.eos_token_id
        device = self.accelerator.device
        eos_idx = torch.full((is_eos.size(0),), is_eos.size(1), dtype=torch.long, device=device)
        eos_idx[is_eos.any(dim=1)] = is_eos.int().argmax(dim=1)[is_eos.any(dim=1)]
        sequence_indices = torch.arange(is_eos.size(1), device=device).expand(is_eos.size(0), -1)
        completion_mask = (sequence_indices <= eos_idx.unsqueeze(1)).int()

        # ===== vision kwargs repeated to (B*G, ...) for Phase B =====
        prompt_inputs_for_scoring = dict(prompt_inputs)  # shallow copy
        prompt_inputs_for_scoring.pop("input_ids", None)
        prompt_inputs_for_scoring.pop("attention_mask", None)

        if inputs[0]['data_type'] == 'image':
            prompt_inputs_for_scoring["pixel_values"] = prompt_inputs_for_scoring["pixel_values"].repeat(len(prompt_completion_ids), 1)
            prompt_inputs_for_scoring["image_grid_thw"] = prompt_inputs_for_scoring["image_grid_thw"].repeat(len(prompt_completion_ids), 1)

        if "images_vggt" in prompt_inputs_for_scoring:
            rows_total = prompt_completion_ids.size(0)  # B*G
            B = prompt_ids.size(0)
            G = rows_total // B

            feats = prompt_inputs_for_scoring["images_vggt"]  # shape (B, N_img, …)
            # Make a (B, G, N_img, …) view; prefer expand (view, no copy) over repeat when possible.
            images_vggt_BG = feats.unsqueeze(1).expand(B, G, *feats.shape[1:])
            # If your downstream ops need a materialized tensor instead of a view, use repeat:
            # images_vggt_BG = feats.unsqueeze(1).repeat(1, G, *([1] * (feats.dim() - 1)))

            prompt_inputs_for_scoring["images_vggt_BG"] = images_vggt_BG
            # (optional) keep the flat (B*G, …) version if other code still expects rows:
            prompt_inputs_for_scoring["images_vggt"] = feats.repeat_interleave(G, dim=0)  # (B*G, N_img, …)

        if inputs[0]['data_type'] == 'video':
            prompt_inputs_for_scoring["pixel_values_videos"] = prompt_inputs_for_scoring["pixel_values_videos"].repeat(len(prompt_completion_ids), 1)
            prompt_inputs_for_scoring["video_grid_thw"] = prompt_inputs_for_scoring["video_grid_thw"].repeat(len(prompt_completion_ids), 1)
            if 'second_per_grid_ts' in prompt_inputs_for_scoring:
                del prompt_inputs_for_scoring["second_per_grid_ts"]

        # ===== Build spans for images/videos at both levels =====
        B = prompt_mask.size(0) // self.num_generations
        G = self.num_generations

        # --- IMAGES ---
        base_images_per_row = images_per_row           # length B (before expansion)
        base_videos_per_row = videos_per_row

        row_to_img_span = []
        images_per_row = []   # will become length B*G

        if "image_grid_thw" in prompt_inputs_for_scoring:
            # image_grid_thw_all has one entry per *image*, not per generation
            image_grid_thw_all = prompt_inputs_for_scoring["image_grid_thw"]  # [N_img_total, 3]
            assert len(base_images_per_row) == B

            c = 0  # cursor in image index space [0, N_img_total)
            for b, cnt in enumerate(base_images_per_row):
                span = (c, c + cnt)          # this prompt's images
                for _ in range(G):
                    images_per_row.append(cnt)      # per-row count (B*G entries)
                    row_to_img_span.append(span)    # share the same span for all generations
                c += cnt

            # Image-index -> grid-index spans (one per actual image)
            per_img_grids = (
                image_grid_thw_all[:, 0]
                * image_grid_thw_all[:, 1]
                * image_grid_thw_all[:, 2]
            ).tolist()
            img_to_grid_span = []
            g = 0
            for n in per_img_grids:
                img_to_grid_span.append((g, g + int(n)))
                g += int(n)
        else:
            row_to_img_span = None
            img_to_grid_span = None

        # --- VIDEOS ---
        row_to_vid_span = []
        videos_per_row = []

        if "video_grid_thw" in prompt_inputs_for_scoring:
            video_grid_thw_all = prompt_inputs_for_scoring["video_grid_thw"]  # [N_vid_total, 3]
            assert len(base_videos_per_row) == B

            c = 0  # cursor in video index space
            for b, cnt in enumerate(base_videos_per_row):
                span = (c, c + cnt)
                for _ in range(G):
                    videos_per_row.append(cnt)
                    row_to_vid_span.append(span)
                c += cnt

            per_vid_grids = (
                video_grid_thw_all[:, 0]
                * video_grid_thw_all[:, 1]
                * video_grid_thw_all[:, 2]
            ).tolist()
            vid_to_grid_span = []
            g = 0
            for n in per_vid_grids:
                vid_to_grid_span.append((g, g + int(n)))
                g += int(n)
        else:
            row_to_vid_span = None
            vid_to_grid_span = None

        # Stash metadata for Phase B
        prompt_inputs_for_scoring["row_to_img_span"] = row_to_img_span
        prompt_inputs_for_scoring["row_to_vid_span"] = row_to_vid_span
        prompt_inputs_for_scoring["img_to_grid_span"] = img_to_grid_span
        prompt_inputs_for_scoring["vid_to_grid_span"] = vid_to_grid_span
        prompt_inputs_for_scoring["images_per_row"]   = images_per_row  # now length B*G
        prompt_inputs_for_scoring["videos_per_row"]   = videos_per_row


        # ===== rewards and advantages =====
        completions = self.processing_class.batch_decode(completion_ids, skip_special_tokens=True)
        if is_conversational(inputs[0]):
            completions = [[{"role": "assistant", "content": completion}] for completion in completions]

        prompts = [p for p in prompts for _ in range(self.num_generations)]
        rewards_per_func = torch.zeros(len(prompts), len(self.reward_funcs), device=device)
        for i, (reward_func, reward_processing_class) in enumerate(zip(self.reward_funcs, self.reward_processing_classes)):
            reward_kwargs = {key: [] for key in inputs[0].keys() if key not in ["prompt", "completion"]}
            for key in reward_kwargs:
                for example in inputs:
                    reward_kwargs[key].extend([example[key]] * self.num_generations)
            output_reward_func = reward_func(prompts=prompts, completions=completions, **reward_kwargs)
            rewards_per_func[:, i] = torch.tensor(output_reward_func, dtype=torch.float32, device=device)

        if self.temporal and video_inputs:
            temporal_rewards_per_func = rewards_per_func.clone()
            acc_mean = temporal_rewards_per_func[:, 0].mean()
            shuffled_completions = self.processing_class.batch_decode(shuffled_completion_ids, skip_special_tokens=True)
            if is_conversational(inputs[0]):
                shuffled_completions = [[{"role": "assistant", "content": s}] for s in shuffled_completions]

            shuffled_prompts = [p for p in prompts for _ in range(self.shuffled_num_generations)]
            shuffled_rewards_per_func = torch.zeros(len(shuffled_prompts), len(self.reward_funcs), device=device)
            for i, (reward_func, reward_processing_class) in enumerate(zip(self.reward_funcs, self.reward_processing_classes)):
                shuffled_reward_kwargs = {key: [] for key in inputs[0].keys() if key not in ["prompt", "completion"]}
                for key in shuffled_reward_kwargs:
                    for example in inputs:
                        shuffled_reward_kwargs[key].extend([example[key]] * self.shuffled_num_generations)
                shuffled_output_reward_func = reward_func(prompts=shuffled_prompts, completions=shuffled_completions, **shuffled_reward_kwargs)
                shuffled_rewards_per_func[:, i] = torch.tensor(shuffled_output_reward_func, dtype=torch.float32, device=device)

            shuffled_acc_mean = shuffled_rewards_per_func[:, 0].mean()
            if acc_mean >= 0.8 * shuffled_acc_mean:
                mask = temporal_rewards_per_func[:, 0] > 0.1
                temporal_rewards_per_func[mask, 0] = temporal_rewards_per_func[mask, 0] + 0.3
                temporal_rewards = torch.tensor([1.0], device=device)
            else:
                temporal_rewards = torch.tensor([0.0], device=device)
        else:
            temporal_rewards = None

        rewards = (temporal_rewards_per_func if (self.temporal and video_inputs) else rewards_per_func).sum(dim=1)

        if self.len_control:
            mem_rewards = [0] * self.num_generations
            mask = rewards_per_func[:, 0] > 0.1
            length_list = completion_mask.sum(1)
            selected_indices = torch.nonzero(mask, as_tuple=True)[0].tolist()
            if len(selected_indices) > 1:
                for idx in selected_indices:
                    if 320 <= length_list[idx] <= 512:
                        rewards[idx] += 0.2

        mean_grouped_rewards = rewards.view(-1, self.num_generations).mean(dim=1)
        std_grouped_rewards  = rewards.view(-1, self.num_generations).std(dim=1)
        mean_grouped_rewards = mean_grouped_rewards.repeat_interleave(self.num_generations, dim=0)
        std_grouped_rewards = std_grouped_rewards.repeat_interleave(self.num_generations, dim=0)
        advantages = (rewards - mean_grouped_rewards) / (std_grouped_rewards + 1e-4)

    # For compute_loss return value parity (Trainer logs this), we attach a small scalar
        loss_stub_for_reporting = (rewards.mean() * 0.0).detach()  # zero but on-device scalar

        return {
            "prompt_completion_ids": prompt_completion_ids,
            "prompt_length": prompt_length,
            "completion_mask": completion_mask,
            "prompt_inputs_for_scoring": prompt_inputs_for_scoring,
            "rewards_per_func": rewards_per_func,
            "rewards": rewards,
            "std_grouped_rewards": std_grouped_rewards,
            "advantages": advantages,
            "temporal_rewards": temporal_rewards,
            "loss_stub_for_reporting": loss_stub_for_reporting,
            "images_per_row": images_per_row,
            "videos_per_row": videos_per_row,
        }

    def _phaseB_score_chunk(
        self,
        model: nn.Module,
        prompt_completion_ids: torch.Tensor,   # (rows, prompt_length + max_completion_length)
        prompt_length: int,
        completion_mask: torch.Tensor,         # (rows, max_completion_length)
        advantages: torch.Tensor,              # (rows,)
        vision_kwargs: Dict[str, Any],
        kl_beta: float,
    ) -> torch.Tensor:
        # Forward with grad — model
        logits = model(input_ids=prompt_completion_ids, **vision_kwargs).logits
        logits = logits[:, :-1, :]  # (rows, total_len-1, vocab)
        completion_token_count = completion_mask.size(1)
        logits = logits[:, -completion_token_count:, :]  # keep completion region

        target_ids = prompt_completion_ids[:, 1:]
        target_ids = target_ids[:, -completion_token_count:]

        log_probs = logits.log_softmax(dim=-1)
        per_token_logps = log_probs.gather(dim=-1, index=target_ids.unsqueeze(-1)).squeeze(-1)  # (rows, completion_len)

        # Optional KL term (no grad)
        if kl_beta != 0.0:
            with torch.inference_mode():
                if self.ref_model is not None:
                    ref_logits = self.ref_model(input_ids=prompt_completion_ids, **vision_kwargs).logits
                else:
                    with self.accelerator.unwrap_model(model).disable_adapter():
                        ref_logits = model(input_ids=prompt_completion_ids, **vision_kwargs).logits
            ref_logits = ref_logits[:, :-1, :]
            ref_logits = ref_logits[:, -completion_token_count:, :]
            ref_log_probs = ref_logits.log_softmax(dim=-1)
            ref_per_token_logps = ref_log_probs.gather(dim=-1, index=target_ids.unsqueeze(-1)).squeeze(-1)

            x_clamped = torch.clamp(ref_per_token_logps - per_token_logps, min=-10.0, max=10.0)
            per_token_kl = torch.exp(x_clamped) - x_clamped - 1.0
        else:
            per_token_kl = 0.0

        # GRPO objective with (x - x.detach()) structure
        per_row_advantages = advantages.unsqueeze(1)  # (rows,1)
        objective = torch.exp(per_token_logps - per_token_logps.detach()) * per_row_advantages
        objective = -(objective - kl_beta * per_token_kl)

        masked_sum = (objective * completion_mask).sum(dim=1)
        masked_cnt = completion_mask.sum(dim=1).clamp_min(1)
        loss = (masked_sum / masked_cnt).mean()

        # GAS scaling to match HF Trainer’s expected scaling before backward
        if not self.model_accepts_loss_kwargs and self.compute_loss_func is None:
            loss = loss / self.args.gradient_accumulation_steps

        if per_token_kl is None:
            return loss, None, None
        else:
            kl_sum_chunk = (per_token_kl * completion_mask).sum().detach()
            kl_cnt_chunk = completion_mask.sum().detach().float()
            return loss, kl_sum_chunk, kl_cnt_chunk


    def create_optimizer(self):
        """
        Setup the optimizer.

        We provide a reasonable default that works well. If you want to use something else, you can pass a tuple in the
        Trainer's init through `optimizers`, or subclass and override this method in a subclass.
        """
        from transformers.utils import is_sagemaker_mp_enabled
        opt_model = self.model_wrapped if is_sagemaker_mp_enabled() else self.model

        if self.optimizer is None:
            decay_parameters = self.get_decay_parameter_names(opt_model)
            optimizer_grouped_parameters = [
                {
                    "params": [
                        p for n, p in opt_model.named_parameters() if (n in decay_parameters and 'vggt.' not in n and p.requires_grad)
                    ],
                    "weight_decay": self.args.weight_decay,
                },
                {
                    "params": [
                        p for n, p in opt_model.named_parameters() if (n not in decay_parameters and 'vggt.' not in n and p.requires_grad)
                    ],
                    "weight_decay": 0.0,
                },
            ]

            if self.optimizer_cls_and_kwargs is not None:
                optimizer_cls, optimizer_kwargs = self.optimizer_cls_and_kwargs
            else:
                optimizer_cls, optimizer_kwargs = self.get_optimizer_cls_and_kwargs(self.args, opt_model)

            # Overwrite `params` in case it's created by `get_optimizer_cls_and_kwargs`
            # e.g. for GaLore optimizer.
            if "params" in optimizer_kwargs:
                optimizer_grouped_parameters = optimizer_kwargs.pop("params")

            # Overwrite `model` in case it's created by `get_optimizer_cls_and_kwargs`
            # e.g. for LOMO optimizer.
            if "model" in optimizer_kwargs:
                optimizer_grouped_parameters = optimizer_kwargs.pop("model")

            # For layer-wise dummy optimizers we overwrite optimizer_grouped_parameters with `optimizer_dict`
            # to avoid arguments conflicts.
            if "optimizer_dict" in optimizer_kwargs:
                optimizer_grouped_parameters = optimizer_kwargs.pop("optimizer_dict")

            self.optimizer = optimizer_cls(optimizer_grouped_parameters, **optimizer_kwargs)

            # if optimizer_cls.__name__ == "Adam8bit":
            #     import bitsandbytes
            #     import torch.nn as nn

            #     manager = bitsandbytes.optim.GlobalOptimManager.get_instance()

            #     skipped = 0
            #     for module in opt_model.modules():
            #         if isinstance(module, nn.Embedding):
            #             skipped += sum({p.data_ptr(): p.numel() for p in module.parameters()}.values())
            #             logger.info(f"skipped {module}: {skipped / 2**20}M params")
            #             manager.register_module_override(module, "weight", {"optim_bits": 32})
            #             logger.debug(f"bitsandbytes: will optimize {module} in fp32")
            #     logger.info(f"skipped: {skipped / 2**20}M params")

        if is_sagemaker_mp_enabled():
            import smdistributed.modelparallel.torch as smp
            self.optimizer = smp.DistributedOptimizer(self.optimizer)

        return self.optimizer

    def _set_signature_columns_if_needed(self):
        # If `self.args.remove_unused_columns` is True, non-signature columns are removed.
        # By default, this method sets `self._signature_columns` to the model's expected inputs.
        # In GRPOTrainer, we preprocess data, so using the model's signature columns doesn't work.
        # Instead, we set them to the columns expected by the `training_step` method, hence the override.
        if self._signature_columns is None:
            self._signature_columns = ["prompt"]


    # Get the per-token log probabilities for the completions for the model and the reference model
    def _get_per_token_logps(self, model, input_ids, **kwargs):
        # logits = model(input_ids, attention_mask=attention_mask, pixel_values=pixel_values, image_grid_thw=image_grid_thw).logits  # (B, L, V)
        # import pdb
        # pdb.set_trace()
        logits = model(input_ids, **kwargs).logits
        logits = logits[:, :-1, :]  # (B, L-1, V), exclude the last logit: it corresponds to the next token pred
        input_ids = input_ids[:, 1:]  # (B, L-1), exclude the first input ID since we don't have logits for it
        # Compute the log probabilities for the input tokens. Use a loop to reduce memory peak.
        per_token_logps = []
        for logits_row, input_ids_row in zip(logits, input_ids):
            log_probs = logits_row.log_softmax(dim=-1)
            token_log_prob = torch.gather(log_probs, dim=1, index=input_ids_row.unsqueeze(1)).squeeze(1)
            per_token_logps.append(token_log_prob)
        return torch.stack(per_token_logps)
    
    def remove_none_from_data(self, data):
        for entry in data:
            if "content" in entry and isinstance(entry["content"], list):
                for sub_entry in entry["content"]:
                    if isinstance(sub_entry, dict):
                        keys_to_remove = [k for k, v in sub_entry.items() if v is None]
                        for k in keys_to_remove:
                            del sub_entry[k]
        return data


    # Trainer "prepares" the inputs before calling `compute_loss`. It converts to tensor and move to device.
    # Since we preprocess the data in `compute_loss`, we need to override this method to skip this step.
    def _prepare_inputs(self, inputs: dict[str, Union[torch.Tensor, Any]]) -> dict[str, Union[torch.Tensor, Any]]:
        return inputs

    def sanitize_multimodal_messages(self, msgs):
        def clean_item(it):
            # If it's text, drop any accidental vision keys
            if it.get("type") == "text":
                return {"type": "text", "text": it.get("text", "")}
            # If it's image, keep only image fields expected by your processor/template
            if it.get("type") == "image":
                out = {"type": "image"}
                # keep exactly what your processor expects; usually "image" (path/bytes/url) and maybe "max_pixels"
                if "image" in it: out["image"] = it["image"]
                if "max_pixels" in it: out["max_pixels"] = it["max_pixels"]
                if "min_pixels" in it: out["min_pixels"] = it["min_pixels"]
                if "resized_height" in it: out["resized_height"] = it["resized_height"]
                if "resized_width" in it: out["resized_width"] = it["resized_width"]
                return out
            return it

        for msg in msgs:
            if isinstance(msg.get("content"), list):
                msg["content"] = [clean_item(x) for x in msg["content"]]
        return msgs


    def log(self, logs: dict[str, float], start_time: Optional[float] = None) -> None:
        metrics = {key: sum(val) / len(val) for key, val in self._metrics.items()}  # average the metrics
        logs = {**logs, **metrics}
        if version.parse(transformers.__version__) >= version.parse("4.47.0.dev0"):
            super().log(logs, start_time)
        else:  # transformers<=4.46
            super().log(logs)
        self._metrics.clear()

    def create_model_card(
        self,
        model_name: Optional[str] = None,
        dataset_name: Optional[str] = None,
        tags: Union[str, list[str], None] = None,
    ):
        """
        Creates a draft of a model card using the information available to the `Trainer`.

        Args:
            model_name (`str` or `None`, *optional*, defaults to `None`):
                Name of the model.
            dataset_name (`str` or `None`, *optional*, defaults to `None`):
                Name of the dataset used for training.
            tags (`str`, `list[str]` or `None`, *optional*, defaults to `None`):
                Tags to be associated with the model card.
        """
        if not self.is_world_process_zero():
            return

        if hasattr(self.model.config, "_name_or_path") and not os.path.isdir(self.model.config._name_or_path):
            base_model = self.model.config._name_or_path
        else:
            base_model = None

        tags = tags or []
        if isinstance(tags, str):
            tags = [tags]

        if hasattr(self.model.config, "unsloth_version"):
            tags.append("unsloth")

        citation = textwrap.dedent(
            """\
            @article{zhihong2024deepseekmath,
                title        = {{DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models}},
                author       = {Zhihong Shao and Peiyi Wang and Qihao Zhu and Runxin Xu and Junxiao Song and Mingchuan Zhang and Y. K. Li and Y. Wu and Daya Guo},
                year         = 2024,
                eprint       = {arXiv:2402.03300},
            """
        )

        model_card = generate_model_card(
            base_model=base_model,
            model_name=model_name,
            hub_model_id=self.hub_model_id,
            dataset_name=dataset_name,
            tags=tags,
            wandb_url=wandb.run.get_url() if is_wandb_available() and wandb.run is not None else None,
            comet_url=get_comet_experiment_url(),
            trainer_name="GRPO",
            trainer_citation=citation,
            paper_title="DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models",
            paper_id="2402.03300",
        )

        model_card.save(os.path.join(self.args.output_dir, "README.md"))
