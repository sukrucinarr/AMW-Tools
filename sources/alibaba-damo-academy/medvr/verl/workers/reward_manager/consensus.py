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

from collections import defaultdict

import torch

from verl import DataProto
from verl.utils.reward_score import default_compute_score
from verl.workers.reward_manager import register

import numpy as np
# from scipy.spatial.distance import jensenshannon


@register("consensus")
class ConsensusRewardManager:
    """The reward manager."""

    def __init__(self, tokenizer, num_examine, compute_score=None, reward_fn_key="data_source", reward_type="seq_level", distance_type=None, grid_size=(112,112)) -> None:
        """
        Initialize the ConsensusRewardManager instance.

        Args:
            tokenizer: The tokenizer used to decode token IDs into text.
            num_examine: The number of batches of decoded responses to print to the console for debugging purpose.
            compute_score: A function to compute the reward score. If None, `default_compute_score` will be used.
            reward_fn_key: The key used to access the data source in the non-tensor batch data. Defaults to "data_source".
            reward_type: The type of reward computation. Choices are:
                - "seq_level": Compute reward at the sequence level (one reward per sequence).
                - "step_level": Compute reward at each tool call (per-step rewards).
                - "default": Use the default tool reward.
            distance_type: The type of distance metric used for reward computation. Choices are:
                - "l1": L1 distance. (other euclidean distance for future work)
                - "cos": Cosine distance.
                - "js": Jensen-Shannon divergence.
                - "pairwise_iou": Pairwise intersection over union.
                - "soft_iou": Soft intersection over union.
        """
        self.tokenizer = tokenizer  # Store the tokenizer for decoding token IDs
        self.num_examine = num_examine  # the number of batches of decoded responses to print to the console
        self.compute_score = compute_score or default_compute_score
        self.reward_fn_key = reward_fn_key  # Store the key for accessing the data source
        
        # assert reward_type in ["seq_level", "step_level", "default"], (f"Invalid reward_type: {reward_type}. Must be one of ['seq_level', 'step_level', 'default']")
        assert reward_type in ["seq_level", "default"], (f"Invalid reward_type: {reward_type}. Must be one of ['seq_level', 'default']")
        
        assert distance_type in ["soft_iou_all", "soft_iou_success", "soft_iou_failure"], (f"Invalid distance_type: {distance_type}.")
        self.reward_type = reward_type
        self.distance_type = distance_type
        self.grid_size = grid_size
        self.reward_lambda = 1.0

    def _bboxes_to_mask(self, bboxes, image_size):
        """
        Convert list of bboxes to 0-1 masks from image size to grid size.
        Args:
            bboxes: List of (x1, y1, x2, y2)
            image_size: (width, height)
        Returns:
            mask: (gy, gx) 
        """
        if self.grid_size is None:
            w, h = image_size
            mask = np.zeros((h, w), dtype=np.uint8)
            for (x1, y1, x2, y2) in bboxes:
                mask[y1:y2, x1:x2] = 1
            return mask

        gx, gy = self.grid_size
        w, h = image_size
        mask = np.zeros((gy, gx), dtype=np.uint8)
        for (x1, y1, x2, y2) in bboxes:
            # Normalize to [0, 1]
            fx1 = x1 / w; fx2 = x2 / w
            fy1 = y1 / h; fy2 = y2 / h
            # Map to grid indices
            gx1 = int(np.floor(fx1 * gx)); gx2 = int(np.ceil(fx2 * gx))
            gy1 = int(np.floor(fy1 * gy)); gy2 = int(np.ceil(fy2 * gy))

            mask[gy1:gy2, gx1:gx2] = 1
        return mask

    def _compute_sequence_level_consensus_reward(self, bbox_history_list, base_scores, image_size):
        """
            Compute the sequence-level consensus reward for a given set of bounding box histories.
            Returns: [rollout_nums,]
        """
        tool_rewards = [0.0] * len(base_scores)
        success_indices = [i for i, s in enumerate(base_scores) if s > 0.5 and len(bbox_history_list[i]) > 0]
        if not success_indices:
            return tool_rewards

        all_masks = []
        for bboxes in bbox_history_list:
            mask = self._bboxes_to_mask(bboxes, image_size)
            all_masks.append(mask)
        
        # Compute consensus mask from successful rollouts
        success_masks = [all_masks[i] for i in success_indices]
        M_success = np.stack([m.astype(np.float32) for m in success_masks], axis=0)  # [K, H, W]
        consensus_mask = M_success.mean(axis=0)  # [H, W], values in [0, 1]
        consensus_mask = (consensus_mask > 0.5).astype(np.float32)
        # Flatten consensus for efficient computation
        C_flat = consensus_mask.reshape(-1)  # [H*W]
        # Assign rewards
        if self.distance_type == "soft_iou_failure":
            # success rollouts: 1.0
            # failure rollouts: {0,0.5}
            for i in success_indices:
                tool_rewards[i] = 1.0
            failure_indices = [i for i in range(len(base_scores)) if i not in success_indices]
            if failure_indices:
                failure_masks_flat = np.stack([all_masks[i].astype(np.float32).reshape(-1) for i in failure_indices])  # [F, HW]  
                inter = np.minimum(failure_masks_flat, C_flat).sum(axis=1)
                union = np.maximum(failure_masks_flat, C_flat).sum(axis=1)
                soft_ious = np.where(union > 0, inter / union, 0.0)    
                soft_ious =[0.0 if score < 0.5 else 0.5 for score in soft_ious]
                for idx, i in enumerate(failure_indices):
                    tool_rewards[i] = soft_ious[idx]

        elif self.distance_type == "soft_iou_success":
            # success rollouts: {0.5,1.0}
            # failure rollouts: 0.0
            success_masks_flat = np.stack([all_masks[i].astype(np.float32).reshape(-1) for i in success_indices])
            inter = np.minimum(success_masks_flat, C_flat).sum(axis=1)
            union = np.maximum(success_masks_flat, C_flat).sum(axis=1)
            soft_ious = np.where(union > 0, inter / union, 0.0)
            soft_ious = [0.0 if score < 0.5 else 1.0 for score in soft_ious]
            for idx, i in enumerate(success_indices):
                tool_rewards[i] = soft_ious[idx]
        
        elif self.distance_type == "soft_iou_all":
            # success rollouts: {0.5,1.0}
            # failure rollouts: {0,0.5}
            all_masks_flat = np.stack([all_masks[i].astype(np.float32).reshape(-1) for i in range(len(base_scores))])
            inter = np.minimum(all_masks_flat, C_flat).sum(axis=1)
            union = np.maximum(all_masks_flat, C_flat).sum(axis=1)
            soft_ious = np.where(union > 0, inter / union, 0.0)
            for idx, i in enumerate(range(len(base_scores))):
                if i in success_indices:
                    tool_rewards[i] = 0.5 if soft_ious[idx] < 0.5 else 1.0
                else:
                    tool_rewards[i] = 0.0 if soft_ious[idx] < 0.5 else 0.5
        # Apply reward scaling
        # tool_rewards = [r * self.reward_lambda for r in tool_rewards]
        return tool_rewards

    def _compute_default_reward(self, bbox_history_list, base_scores):
        tool_rewards = [0.0 for _ in range(len(base_scores))]
        for i, (bbox_history, base_score) in enumerate(zip(bbox_history_list, base_scores)):
            if base_score > 0.5 and len(bbox_history) > 0:
                tool_rewards[i] = 1.0
                # tool_rewards[i] = 1.0 * self.reward_lambda
        return tool_rewards

    def __call__(self, data: DataProto, return_dict=False):
        """We will expand this function gradually based on the available datasets"""
        if "uid" not in data.non_tensor_batch: # for validation
            return self._naive_call(data=data, return_dict=return_dict)

        # for training
        # If there is rm score, we directly return rm score. Otherwise, we compute via rm_score_fn
        if "rm_scores" in data.batch.keys():
            if return_dict:
                return {"reward_tensor": data.batch["rm_scores"]}
            else:
                return data.batch["rm_scores"]
            
        device = data.batch["responses"].device
        reward_tensor = torch.zeros_like(data.batch["responses"], dtype=torch.float32)
        reward_extra_info = defaultdict(list)

        # action_or_attn_mask = data.batch['action_mask'] if 'action_mask' in data.batch.keys() else data.batch['attention_mask']
        if 'env_reward' in data.batch.keys():
            reward_tensor += data.batch['env_reward']
            # print(f'[DEBUG reward] mean={reward_tensor.mean().item()}, min={reward_tensor.min().item()}, max={reward_tensor.max().item()}')

        # Pop non-tensor data
        bbox_history_list = data.non_tensor_batch.pop("bbox_history")
        image_size_list = data.non_tensor_batch.pop("image_size")
        # bbox_positions_list = data.non_tensor_batch.pop("bbox_positions")
        uid_list = data.non_tensor_batch["uid"]

        # === GROUP BY UID ===
        grouped_indices = defaultdict(list)
        for idx, uid in enumerate(uid_list):
            grouped_indices[uid].append(idx)
        
        # Iterate over each group (each original sample)
        for uid, indices in grouped_indices.items():
            base_scores = []
            col_indices = []
            for i in indices:
                data_item = data[i]  # DataProtoItem

                prompt_ids = data_item.batch["prompts"]
                prompt_length = prompt_ids.shape[-1]

                # valid_prompt_length = data_item.batch["attention_mask"][:prompt_length].sum()
                # valid_prompt_ids = prompt_ids[-valid_prompt_length:]

                response_ids = data_item.batch["responses"]
                valid_response_length = data_item.batch["attention_mask"][prompt_length:].sum()
                valid_response_ids = response_ids[:valid_response_length]

                # decode
                # prompt_str = self.tokenizer.decode(valid_prompt_ids)
                response_str = self.tokenizer.decode(valid_response_ids)

                ground_truth = data_item.non_tensor_batch["reward_model"]["ground_truth"]
                data_source = data_item.non_tensor_batch[self.reward_fn_key]
                extra_info = data_item.non_tensor_batch.get("extra_info", None)

                score = self.compute_score(
                    data_source=data_source,
                    solution_str=response_str,
                    ground_truth=ground_truth,
                    extra_info=extra_info,
                )
                base_scores.append(score['score']) # 0.2 * fmt_score + 0.8 * acc_score, base_score > 0.5 <==> acc_score == 1.0
                col_indices.append(valid_response_length - 1)
            base_scores_tensor = torch.tensor(base_scores, dtype=torch.float32, device=device)
            reward_tensor[indices, col_indices] += base_scores_tensor
            
            # === CHECK IMAGE SIZE CONSISTENCY WITHIN GROUP ===
            group_image_sizes = [image_size_list[i] for i in indices if image_size_list[i] is not None]
            if len(group_image_sizes) == 0:
                continue  # no valid image size
            if not all(sz == group_image_sizes[0] for sz in group_image_sizes):
                raise ValueError(f"Inconsistent image sizes in one rollout group {uid}: {group_image_sizes}")
            
            
            image_size = group_image_sizes[0]   # (width, height)
            tool_reward_tensor = torch.zeros(len(indices), reward_tensor.shape[1], dtype=torch.float32, device=device)
            row_indices = [i for i in range(len(indices))]
            if self.reward_type == 'seq_level':
                seq_rewards = self._compute_sequence_level_consensus_reward(bbox_history_list=[bbox_history_list[i] for i in indices],
                                                                            base_scores=base_scores,
                                                                            image_size=image_size) # [rollout_nums, ]
                tool_reward_tensor[row_indices, col_indices] = torch.tensor(seq_rewards, dtype=torch.float32, device=device)
            else: 
                default_rewards = self._compute_default_reward(bbox_history_list=[bbox_history_list[i] for i in indices], base_scores=base_scores) # [rollout_nums, ]
                tool_reward_tensor[row_indices, col_indices] = torch.tensor(default_rewards, dtype=torch.float32, device=device)

            reward_tensor[indices] += tool_reward_tensor

        if return_dict:
            return {
                "reward_tensor": reward_tensor,
                "reward_extra_info": reward_extra_info,
            }
        else:
            return reward_tensor
        
    def _naive_call(self, data: DataProto, return_dict=False):
        """We will expand this function gradually based on the available datasets"""

        # If there is rm score, we directly return rm score. Otherwise, we compute via rm_score_fn
        if "rm_scores" in data.batch.keys():
            if return_dict:
                return {"reward_tensor": data.batch["rm_scores"]}
            else:
                return data.batch["rm_scores"]

        reward_tensor = torch.zeros_like(data.batch["responses"], dtype=torch.float32)
        reward_extra_info = defaultdict(list)

        if 'env_reward' in data.batch.keys():
            reward_tensor += data.batch['env_reward']
            # print(f' [DEBUG reward] mean={reward_tensor.mean().item()}, min={reward_tensor.min().item()}, max={reward_tensor.max().item()}')

        already_print_data_sources = {}

        for i in range(len(data)):
            data_item = data[i]  # DataProtoItem

            prompt_ids = data_item.batch["prompts"]

            prompt_length = prompt_ids.shape[-1]

            valid_prompt_length = data_item.batch["attention_mask"][:prompt_length].sum()
            valid_prompt_ids = prompt_ids[-valid_prompt_length:]

            response_ids = data_item.batch["responses"]
            valid_response_length = data_item.batch["attention_mask"][prompt_length:].sum()
            valid_response_ids = response_ids[:valid_response_length]

            # decode
            prompt_str = self.tokenizer.decode(valid_prompt_ids)
            response_str = self.tokenizer.decode(valid_response_ids)

            ground_truth = data_item.non_tensor_batch["reward_model"]["ground_truth"]
            data_source = data_item.non_tensor_batch[self.reward_fn_key]
            extra_info = data_item.non_tensor_batch.get("extra_info", None)

            score = self.compute_score(
                data_source=data_source,
                solution_str=response_str,
                ground_truth=ground_truth,
                extra_info=extra_info,
            )

            if isinstance(score, dict):
                reward = score["score"]
                # Store the information including original reward
                for key, value in score.items():
                    reward_extra_info[key].append(value)
            else:
                reward = score

            reward_tensor[i, valid_response_length - 1] += reward

            # eos_idx = torch.nonzero(action_or_attn_mask[i, prompt_length: prompt_length + valid_response_length])[-1]
            # reward_tensor[i, eos_idx] = score

            if data_source not in already_print_data_sources:
                already_print_data_sources[data_source] = 0

            if already_print_data_sources[data_source] < self.num_examine:
                already_print_data_sources[data_source] += 1
                print("[prompt]", prompt_str)
                print("[response]", response_str)
                print("[ground_truth]", ground_truth)
                if isinstance(score, dict):
                    for key, value in score.items():
                        print(f"[{key}]", value)
                else:
                    print("[score]", score)

            self.step_cnt += 1

        if return_dict:
            return {
                "reward_tensor": reward_tensor,
                "reward_extra_info": reward_extra_info,
            }
        else:
            return reward_tensor

