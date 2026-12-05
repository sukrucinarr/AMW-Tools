# Copyright 2024 Bytedance Ltd. and/or its affiliates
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
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Union

import numpy as np
import torch
import torch.distributed
from tensordict import TensorDict
from transformers import PreTrainedTokenizer
from vllm import LLM, RequestOutput, SamplingParams
import random
from ...protocol import DataProto
from ...utils import torch_functional as VF
from ...utils.tokenizer import get_processor
from ...utils.torch_dtypes import PrecisionType
from ...utils.vocab_constraint import get_allowed_tokens, ensure_special_tokens, ensure_format_tokens, UsageTracker, VocabDropout
from ...utils.diversity_controller import DiversityController, ControllerConfig
from .base import BaseRollout
from .config import RolloutConfig

import traceback
def _repeat_interleave(value: Union[torch.Tensor, np.ndarray], repeats: int) -> Union[torch.Tensor, List[Any]]:
    if isinstance(value, torch.Tensor):
        return value.repeat_interleave(repeats, dim=0)
    else:
        return np.repeat(value, repeats, axis=0)


def _get_logit_bias(model_path: str, trust_remote_code: bool) -> Optional[Dict[int, float]]:
    processor = get_processor(model_path, trust_remote_code=trust_remote_code)
    if processor is not None and hasattr(processor, "image_token"):
        image_token_id = processor.tokenizer.convert_tokens_to_ids(processor.image_token)
        return {image_token_id: -100}
    else:
        return None


class vLLMRollout(BaseRollout):
    def __init__(self, model_path: str, config: RolloutConfig, tokenizer: PreTrainedTokenizer):
        """A vLLM rollout. It requires the module is supported by the vllm.

        Args:
            module: module here follows huggingface APIs
            config: DictConfig
            tokenizer: the task/model tokenizer
        """
        super().__init__()
        self.rank = int(os.getenv("RANK", "0"))
        self.config = config
        self.tokenizer = tokenizer  # Store for diversity controller
        self.pad_token_id = tokenizer.pad_token_id
        if config.tensor_parallel_size > torch.distributed.get_world_size():
            raise ValueError("Tensor parallelism size should be less than world size.")

        if config.max_num_batched_tokens < config.prompt_length + config.response_length:
            raise ValueError("max_num_batched_tokens should be greater than prompt_length + response_length.")

        engine_kwargs = {}
        if config.limit_images:
            engine_kwargs["limit_mm_per_prompt"] = {"image": config.limit_images}

        self.inference_engine = LLM(
            model=model_path,
            skip_tokenizer_init=False,
            trust_remote_code=config.trust_remote_code,
            load_format="dummy",
            dtype=PrecisionType.to_str(PrecisionType.to_dtype(config.dtype)),
            seed=config.seed,
            max_model_len=config.max_model_len or config.prompt_length + config.response_length,
            distributed_executor_backend="external_launcher",
            tensor_parallel_size=config.tensor_parallel_size,
            gpu_memory_utilization=config.gpu_memory_utilization,
            max_num_batched_tokens=config.max_num_batched_tokens,
            disable_log_stats=config.disable_log_stats,
            enforce_eager=config.enforce_eager,
            disable_custom_all_reduce=True,
            # disable_mm_preprocessor_cache=True,
            enable_chunked_prefill=config.enable_chunked_prefill,
            enable_sleep_mode=True,
            **engine_kwargs,
        )

        # Offload vllm model to reduce peak memory usage
        self.inference_engine.sleep(level=1)

        sampling_kwargs = {
            "max_tokens": config.response_length,
            "detokenize": False,
            "logit_bias": _get_logit_bias(model_path, trust_remote_code=config.trust_remote_code),
        }
        default_sampling_params = SamplingParams()
        for key in config.to_dict().keys():
            if key == 'seed':
                continue
            if hasattr(default_sampling_params, key):
                sampling_kwargs[key] = getattr(config, key)
        
        # Apply vocabulary constraints for diversity control
        # "vocab_dropout" and "rotating" are dynamic (per-batch), so no static constraint.
        # All other methods set a fixed constraint.
        dynamic_methods = {"vocab_dropout", "rotating"}
        if config.vocab_constraint_method != "none" and config.vocab_constraint_method not in dynamic_methods:
            allowed_tokens = get_allowed_tokens(
                tokenizer=tokenizer,
                method=config.vocab_constraint_method,
                ratio=config.vocab_constraint_ratio,
                iteration=config.vocab_constraint_iteration,
                total_iterations=config.vocab_constraint_total_iterations,
                seed=config.vocab_constraint_seed
            )
            if allowed_tokens is not None:
                allowed_tokens = ensure_special_tokens(allowed_tokens, tokenizer)
                allowed_tokens = ensure_format_tokens(allowed_tokens, tokenizer)
                sampling_kwargs["allowed_token_ids"] = allowed_tokens
                print(f"Vocab constraint: method={config.vocab_constraint_method}, "
                      f"allowed {len(allowed_tokens)} tokens out of {tokenizer.vocab_size}")
        
        print(f"Sampling params: {sampling_kwargs}.")
        self.sampling_params = SamplingParams(**sampling_kwargs)
        
        # Initialize diversity controller if enabled (overrides static constraints)
        # Handle both bool and string "true"/"false" from shell config
        self.diversity_controller = None
        use_controller = config.use_diversity_controller
        if isinstance(use_controller, str):
            use_controller = use_controller.lower() == "true"
        if use_controller:
            controller_config = ControllerConfig(
                buffer_size=config.diversity_controller_buffer_size,
                k_p=config.diversity_controller_kp,
                min_ratio=config.diversity_controller_min_ratio,
                max_ratio=config.diversity_controller_max_ratio,
            )
            self.diversity_controller = DiversityController(tokenizer, controller_config)
            print(f"[Rollout] Diversity controller enabled: {self.diversity_controller}")

        # Initialize usage-adaptive tracker if method is "usage_adaptive"
        self.usage_tracker = None
        if config.vocab_constraint_method == "usage_adaptive":
            decay = getattr(config, 'vocab_constraint_decay', 0.9)
            self.usage_tracker = UsageTracker(
                tokenizer=tokenizer,
                ratio=config.vocab_constraint_ratio,
                decay=decay,
            )
            print(f"[Rollout] Usage-adaptive tracker enabled: "
                  f"ratio={config.vocab_constraint_ratio}, decay={decay}")

        # Initialize vocab dropout if method is "vocab_dropout" or "rotating"
        self.vocab_dropout = None
        if config.vocab_constraint_method in dynamic_methods:
            alpha_end = getattr(config, 'vocab_constraint_alpha_end', -1.0)
            self.vocab_dropout = VocabDropout(
                tokenizer=tokenizer,
                alpha=config.vocab_constraint_ratio,
                seed=config.vocab_constraint_seed,
                alpha_end=alpha_end if alpha_end >= 0 else None,
                current_iteration=config.vocab_constraint_iteration,
                total_iterations=config.vocab_constraint_total_iterations,
            )
            state = self.vocab_dropout.get_state()
            anneal_info = (f", annealing to alpha={alpha_end} over {config.vocab_constraint_total_iterations} iters"
                           if alpha_end >= 0 else "")
            print(f"[Rollout] Vocab dropout enabled: "
                  f"alpha={state['alpha']:.4f} (iter {config.vocab_constraint_iteration}){anneal_info}, "
                  f"expected ~{state['expected_tokens']} tokens/batch")

    @contextmanager
    def update_sampling_params(self, **kwargs):
        # update sampling params
        old_sampling_params_args = {}
        if kwargs:
            for key, value in kwargs.items():
                if hasattr(self.sampling_params, key):
                    old_value = getattr(self.sampling_params, key)
                    old_sampling_params_args[key] = old_value
                    setattr(self.sampling_params, key, value)

        yield
        # roll back to previous sampling params
        for key, value in old_sampling_params_args.items():
            setattr(self.sampling_params, key, value)

    @torch.no_grad()
    def generate_sequences(self, prompts: DataProto) -> DataProto:
        if self.rank == 0:
            print("[Rollout] Start generating sequences.")
            # traceback.print_stack()
            # exit()
        # left-padded attention_mask
        input_ids: torch.Tensor = prompts.batch["input_ids"]  # (bs, prompt_length)
        attention_mask: torch.Tensor = prompts.batch["attention_mask"]
        position_ids: torch.Tensor = prompts.batch["position_ids"]
        eos_token_id: int = prompts.meta_info["eos_token_id"]
        batch_size = input_ids.size(0)

        non_tensor_batch = prompts.non_tensor_batch
        if batch_size != len(non_tensor_batch["raw_prompt_ids"]):
            raise RuntimeError("vllm sharding manager is not work properly.")

        if "multi_modal_data" in non_tensor_batch:
            vllm_inputs = []
            for raw_prompt_ids, multi_modal_data in zip(
                non_tensor_batch.pop("raw_prompt_ids"), non_tensor_batch.pop("multi_modal_data")
            ):
                vllm_inputs.append({"prompt_token_ids": list(raw_prompt_ids), "multi_modal_data": multi_modal_data})
        else:
            vllm_inputs = [
                {"prompt_token_ids": list(raw_prompt_ids)} for raw_prompt_ids in non_tensor_batch.pop("raw_prompt_ids")
            ]

        # Apply diversity controller constraints if enabled
        controller_kwargs = {}
        if self.diversity_controller is not None:
            allowed_tokens = self.diversity_controller.get_allowed_tokens()
            if allowed_tokens is not None:
                controller_kwargs["allowed_token_ids"] = allowed_tokens
                if self.rank == 0:
                    state = self.diversity_controller.get_state()
                    print(f"[Rollout] Diversity: compression={state['compression_ratio']:.3f}, "
                          f"vocab_ratio={state['vocab_ratio']:.2f}, "
                          f"allowed={len(allowed_tokens)} tokens")

        # Apply usage-adaptive constraints if enabled
        if self.usage_tracker is not None:
            allowed_tokens = self.usage_tracker.get_allowed_tokens()
            if allowed_tokens is not None:
                allowed_tokens = ensure_special_tokens(allowed_tokens, self.tokenizer)
                allowed_tokens = ensure_format_tokens(allowed_tokens, self.tokenizer)
                controller_kwargs["allowed_token_ids"] = allowed_tokens
                if self.rank == 0:
                    state = self.usage_tracker.get_state()
                    print(f"[Rollout] Usage-adaptive: tracked={state['tracked_tokens']} tokens, "
                          f"allowed={len(allowed_tokens)}, batch={state['batch_count']}")

        # Apply vocab dropout if enabled (per-batch Bernoulli mask)
        if self.vocab_dropout is not None:
            allowed_tokens = self.vocab_dropout.get_allowed_tokens()
            allowed_tokens = ensure_special_tokens(allowed_tokens, self.tokenizer)
            allowed_tokens = ensure_format_tokens(allowed_tokens, self.tokenizer)
            controller_kwargs["allowed_token_ids"] = allowed_tokens
            if self.rank == 0:
                state = self.vocab_dropout.get_state()
                print(f"[Rollout] Vocab dropout: batch={state['batch_count']}, "
                      f"allowed={len(allowed_tokens)} tokens (alpha={state['alpha']})")

        # users can customize different sampling_params at different run
        # Merge controller kwargs with meta_info (controller takes precedence)
        merged_kwargs = {**prompts.meta_info, **controller_kwargs}
        with self.update_sampling_params(**merged_kwargs):
            completions: List[RequestOutput] = self.inference_engine.generate(
                prompts=vllm_inputs, sampling_params=self.sampling_params, use_tqdm=False
            )
            response_ids = [output.token_ids for completion in completions for output in completion.outputs]
            
            # Feed generated responses to diversity controller
            if self.diversity_controller is not None:
                generated_texts = [
                    self.tokenizer.decode(ids, skip_special_tokens=True)
                    for ids in response_ids
                ]
                self.diversity_controller.observe(generated_texts)
                self.diversity_controller.step()
                if self.rank == 0:
                    state = self.diversity_controller.get_state()
                    print(f"[Rollout] After step: compression={state['compression_ratio']:.3f}, "
                          f"target={state['target_compression'] or 'warmup'}, "
                          f"vocab_ratio={state['vocab_ratio']:.2f}")

            # Feed generated token IDs to usage tracker
            if self.usage_tracker is not None:
                self.usage_tracker.observe([list(ids) for ids in response_ids])
                self.usage_tracker.step()
                if self.rank == 0:
                    state = self.usage_tracker.get_state()
                    print(f"[Rollout] Usage tracker updated: "
                          f"tracked={state['tracked_tokens']}, "
                          f"total_usage={state['total_usage']}")
            
            response_ids = VF.pad_2d_list_to_length(
                response_ids, self.pad_token_id, max_length=self.config.response_length
            ).to(input_ids.device)

            if self.sampling_params.n > 1:
                batch_size = batch_size * self.sampling_params.n
                input_ids = _repeat_interleave(input_ids, self.sampling_params.n)
                attention_mask = _repeat_interleave(attention_mask, self.sampling_params.n)
                position_ids = _repeat_interleave(position_ids, self.sampling_params.n)

        sequence_ids = torch.cat([input_ids, response_ids], dim=-1)
        response_length = response_ids.size(1)
        delta_position_id = torch.arange(1, response_length + 1, device=position_ids.device)
        delta_position_id = delta_position_id.view(1, -1).expand(batch_size, -1)
        if position_ids.dim() == 3:  # qwen2vl mrope
            delta_position_id = delta_position_id.view(batch_size, 1, -1).expand(batch_size, 3, -1)

        # prompt: left pad + response: right pad
        # attention_mask: [0,0,0,0,1,1,1,1 | 1,1,1,0,0,0,0,0]
        # position_ids:   [0,0,0,0,0,1,2,3 | 4,5,6,7,8,9,10,11]
        response_position_ids = position_ids[..., -1:] + delta_position_id
        position_ids = torch.cat([position_ids, response_position_ids], dim=-1)
        response_mask = VF.get_response_mask(
            response_ids=response_ids, eos_token_id=eos_token_id, dtype=attention_mask.dtype
        )
        attention_mask = torch.cat((attention_mask, response_mask), dim=-1)
        # all the tp ranks should contain the same data here. data in all ranks are valid
        batch = TensorDict(
            {
                "prompts": input_ids,
                "responses": response_ids,
                "input_ids": sequence_ids,  # here input_ids become the whole sentences
                "attention_mask": attention_mask,
                "response_mask": response_mask,
                "position_ids": position_ids,
            },
            batch_size=batch_size,
        )
        if self.rank == 0:
            print("[Rollout] Finish generating sequences.")
        return DataProto(
            batch=batch,
            non_tensor_batch=non_tensor_batch,
            meta_info=prompts.meta_info.copy(),
        )
