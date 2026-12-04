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
import re
from datetime import datetime
from dataclasses import dataclass, field
from typing import Optional

from datasets import load_dataset, load_from_disk
from transformers import Qwen2VLForConditionalGeneration

from trainer import Qwen2VLGRPOTrainer, Qwen2VLGRPOTrainerOptimizeVGLLM, Qwen2VLGRPOVLLMTrainerModified
from trainer.utils import resolve_data_path
from trl import GRPOConfig, GRPOTrainer, ModelConfig, ScriptArguments, TrlParser, get_peft_config

from datasets import Dataset, DatasetDict

from nltk.translate.bleu_score import sentence_bleu, SmoothingFunction
from rouge_score import rouge_scorer

import json
from scipy.spatial.transform import Rotation as R
import numpy as np

from string import Template

from reward_utils import *


@dataclass
class GRPOScriptArguments(ScriptArguments):
    """
    Script arguments for the GRPO training script.

    Args:
        reward_funcs (`list[str]`):
            List of reward functions. Possible values: 'accuracy', 'format'.
    """

    reward_funcs: list[str] = field(
        default_factory=lambda: ["frame", "bbox3d", "format", "qa_format", "accuracy"],
        metadata={"help": "List of reward functions. Possible values: 'accuracy', 'format'"},
    )
    max_pixels: Optional[int] = field(
        default=12845056,
        metadata={"help": "Maximum number of pixels for the image"},
    )
    min_pixels: Optional[int] = field(
        default=3136,
        metadata={"help": "Minimum number of pixels for the image"},
    )
    resized_height: Optional[int] = field(
        default=336,
        metadata={"help": "Resized image height"},
    )
    resized_width: Optional[int] = field(
        default=252,
        metadata={"help": "Resized image width"},
    )
    temporal: Optional[bool] = field(
        default=True,
        metadata={"help": "whether using temporal GRPO"},
    )
    len_control: Optional[bool] = field(
        default=True,
        metadata={"help": "whether using length reward"},
    )
    debug_flag: Optional[bool] = field(
        default=False,
        metadata={"help": "whether using debug mode"},
    )
    frame_weight: float = field(
        default=0.5,
        metadata={"help": "Weight for the frame reward when combining."},
    )
    bbox3d_weight: float = field(
        default=0.5,
        metadata={"help": "Weight for the bbox3d reward when combining."},
    )
    frame_tolerance: int = field(
        default=1,
        metadata={"help": "Tolerance (in frames) for frame reward shaping."},
    )
    format_strict: bool = field(
        default=True,
        metadata={"help": "Whether to use strict format checking."},
    )

    def __post_init__(self):
        tot = float(self.frame_weight + self.bbox3d_weight)
        if tot > 0:
            self.frame_weight /= tot
            self.bbox3d_weight /= tot

def make_weighted_grounding_reward(frame_fn, bbox_fn, w_frame: float, w_bbox: float, tol: int):
    """
    Returns a reward function that linearly combines frame and bbox3d rewards:
    R = w_frame * R_frame + w_bbox * R_bbox3d
    """
    def _weighted_reward(completions, solution, **kwargs):
        # Ensure the inner frame function uses the CLI tolerance
        r_frame = frame_fn(completions, solution, tolerance=tol, **kwargs)
        r_bbox  = bbox_fn(completions, solution, **kwargs)
        return [w_frame*rf + w_bbox*rb for rf, rb in zip(r_frame, r_bbox)]
    return _weighted_reward

# --- keep near your rewards file top-level ---
import functools

def bind_with_name(fn, *, name: str, **bound_kwargs):
    """
    Return a callable that forwards to `fn` with `bound_kwargs` and carries a stable __name__
    (so the trainer can log it). Caller kwargs override the bound defaults if provided.
    """
    @functools.wraps(fn)
    def _bound(*args, **kwargs):
        call_kwargs = {**bound_kwargs, **kwargs}
        return fn(*args, **call_kwargs)
    _bound.__name__ = name
    return _bound
# --------------------------------------------


def build_reward_registry(script_args):
    """
    Construct the reward registry using CLI/script args.
    Assumes (if present on script_args):
      - frame_tolerance: int            (default 5)
      - frame_weight: float             (default 0.5)
      - bbox3d_weight: float            (default 0.5)

    Required dataset columns for scanrefer IoU reward:
      - axis_align_matrix: list[4x4] per sample
      - cam2global: list[list[4x4]] per sample (one 4x4 per frame)

    The new entries exposed:
      - "bbox3d_global"
      - "weighted_bbox3d_global_frame"
    """
    # tolerate missing fields on script_args
    frame_tol   = getattr(script_args, "frame_tolerance", 5)
    w_frame     = float(getattr(script_args, "frame_weight", 0.5))
    w_bbox      = float(getattr(script_args, "bbox3d_weight", 0.5))
    w_sum       = (w_frame + w_bbox) if (w_frame + w_bbox) != 0 else 1.0
    w_frame    /= w_sum
    w_bbox     /= w_sum
    format_strict = getattr(script_args, "format_strict", True)

    # Base rewards with stable names (no functools.partial to keep __name__)
    fmt_reward      = bind_with_name(format_reward,      name="format",    format_strict=format_strict)
    frame_reward    = bind_with_name(frame_reward_only,  name="frame",     tolerance=frame_tol)
    bbox3d_approx   = bind_with_name(bbox3d_reward_only, name="bbox3d")
    qa_fmt_reward   = bind_with_name(qa_format_reward,   name="qa_format")
    acc_reward      = bind_with_name(accuracy_reward,    name="accuracy")

    # Evaluator-accurate IoU: GT derived from `solution`, both boxes transformed with A @ cam2global[frame]
    bbox3d_scanref  = bind_with_name(
        bbox3d_global_reward,
        name="bbox3d_global"
    )

    # Weighted combo: frame + evaluator-accurate IoU
    def _weighted_grounding(completions, solution, **kwargs):
        # allow runtime override via kwargs if you ever pass them
        wf = float(kwargs.get("frame_weight", w_frame))
        wb = float(kwargs.get("bbox3d_weight", w_bbox))
        s  = wf + wb
        if s != 0:
            wf, wb = wf / s, wb / s
        tol = int(kwargs.get("tolerance", frame_tol))

        rf = frame_reward_only(completions, solution, tolerance=tol, **kwargs)
        rb = bbox3d_global_reward(completions, solution, **kwargs)
        return [wf * a + wb * b for a, b in zip(rf, rb)]
    _weighted_grounding.__name__ = "weighted_bbox3d_global_frame"

    return {
        # old entries
        "format":                     fmt_reward,
        "frame":                      frame_reward,
        "bbox3d":                     bbox3d_approx,

        # new evaluator-accurate IoU
        "bbox3d_global":              bbox3d_scanref,

        # new weighted combo
        "weighted_bbox3d_global_frame": _weighted_grounding,

        # missing ones (now fixed)
        "qa_format":                  qa_fmt_reward,
        "accuracy":                   acc_reward,
    }

def weighted_bbox3d_global_frame(completions, solution, **kwargs):
    tol = kwargs.get("tolerance", 5)
    w_frame = kwargs.get("frame_weight", 0.5)
    w_bbox  = kwargs.get("bbox3d_weight", 0.5)
    s = w_frame + w_bbox
    if s > 0:
        w_frame, w_bbox = w_frame / s, w_bbox / s

    rf = frame_reward_only(completions, solution, tolerance=tol, **kwargs)
    rb = bbox3d_global_reward(completions, solution, **kwargs)
    return [w_frame*a + w_bbox*b for a, b in zip(rf, rb)]

def replace_image_tokens_with_content(
    text_prompt: str,
    image_path_list: list,
    max_pixels: Optional[int] = 252 * 336,   # Linghu: set for multiple images
    min_pixels: Optional[int] = 56 * 56,
    resized_height: Optional[int] = 336,
    resized_width: Optional[int] = 252,
) -> list[dict]:
    """
    Replace <image> placeholders in the text with actual image content blocks.

    Args:
        text_prompt (str): The text containing <image> placeholders.
        image_path_list (list): List of image paths.
        max_pixels (int, optional): Maximum number of pixels to allow for each image.
        min_pixels (int, optional): Minimum number of pixels to allow for each image.
        resized_height (int, optional): Height to resize images to.
        resized_width (int, optional): Width to resize images to.

    Returns:
        list[dict]: Interleaved content blocks for Qwen-style chat templates.
    """
    parts = text_prompt.split("<image>")
    content_blocks = []

    for i, part in enumerate(parts):
        if part:
            content_blocks.append({"type": "text", "text": part})
        if i < len(image_path_list):  # Insert image after this part
            content_blocks.append({
                "type": "image",
                "image": resolve_data_path(image_path_list[i]),
                "max_pixels": max_pixels,   
                "min_pixels": min_pixels,
                "resized_height": resized_height,
                "resized_width": resized_width,
            })

    return content_blocks


def grounding_3d_reward(completions, solution, **kwargs):
    """
    Reward function for spatio-temporal 3D grounding with 9-DoF oriented boxes.
    Each solution: {"frame": int, "bbox_3d": [x,y,z,w,h,d,rx,ry,rz]}
    """

    def frame_score(pred_frame, gt_frame, tolerance=5):
        """Smooth reward for temporal accuracy."""
        if pred_frame is None or gt_frame is None:
            return 0.0
        dist = abs(pred_frame - gt_frame)
        if dist == 0:
            return 1.0
        elif dist > tolerance:
            return 0.0
        else:
            return 1.0 - dist / tolerance

    def iou_3d_9dof(box1, box2, eps=1e-9):
        """
        Compute IoU for two 9-DoF oriented 3D boxes.
        box = [x,y,z,w,h,d,rx,ry,rz] (center, size, rotation in radians).
        """
        if box1 is None or box2 is None:
            return 0.0

        # unpack
        cx1, cy1, cz1, w1, h1, d1, rx1, ry1, rz1 = box1
        cx2, cy2, cz2, w2, h2, d2, rx2, ry2, rz2 = box2

        # rotation matrices
        R1 = R.from_euler("xyz", [rx1, ry1, rz1]).as_matrix()
        R2 = R.from_euler("xyz", [rx2, ry2, rz2]).as_matrix()

        # box corners in local coords
        def get_corners(w,h,d):
            return np.array([
                [x,y,z]
                for x in [-w/2, w/2]
                for y in [-h/2, h/2]
                for z in [-d/2, d/2]
            ])

        corners1 = (R1 @ get_corners(w1,h1,d1).T).T + np.array([cx1,cy1,cz1])
        corners2 = (R2 @ get_corners(w2,h2,d2).T).T + np.array([cx2,cy2,cz2])

        # convex hull intersection is complex; here we approximate using axis-aligned overlap of transformed boxes
        min1, max1 = corners1.min(axis=0), corners1.max(axis=0)
        min2, max2 = corners2.min(axis=0), corners2.max(axis=0)

        inter_min = np.maximum(min1, min2)
        inter_max = np.minimum(max1, max2)
        inter_dims = np.maximum(0.0, inter_max - inter_min)
        inter_vol = np.prod(inter_dims)

        vol1 = np.prod(max1 - min1)
        vol2 = np.prod(max2 - min2)

        union_vol = vol1 + vol2 - inter_vol + eps
        return inter_vol / union_vol

    contents = [completion[0]["content"] for completion in completions]
    rewards = []
    current_time = datetime.now().strftime("%d-%H-%M-%S-%f")

    for content, gt in zip(contents, solution):
        try:
            pred, valid_json = parse_json(content)

            print(f"gt: {gt}")
            print(f"pred: {pred}, valid_json: {valid_json}")

            if not valid_json:
                reward = 0.0   # enforce zero reward if JSON invalid
            else:
                pred_frame = pred.get("frame", None)
                pred_box = pred.get("bbox_3d", None)
                gt_frame = gt.get("frame", None)
                gt_box = gt.get("bbox_3d", None)

                # component rewards
                frame_reward = frame_score(pred_frame, gt_frame)
                iou_reward = iou_3d_9dof(pred_box, gt_box)

                # weighted final reward
                reward = 0.5 * frame_reward + 0.5 * iou_reward

        except Exception as e:
            print(f"Error in grounding reward: {e}")
            reward = 0.0

        rewards.append(reward)

        if os.getenv("DEBUG_MODE") == "true":
            log_path = os.getenv("LOG_PATH")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"---- {current_time} Grounding reward: {reward:.4f} ----\n")
                f.write(f"GT: {gt}\nPred: {pred}\n")
                f.write(f"Frame: {frame_reward:.3f}, IoU: {iou_reward:.3f}\n")
                f.write(f"Final reward: {reward:.4f}\n\n")

    return rewards

import json, re

ANSWER_RE = re.compile(r"<\s*answer\s*>(.*?)<\s*/\s*answer\s*>", re.DOTALL | re.IGNORECASE)
FENCE_RE  = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

def parse_json(text: str):
    """
    Extract the first JSON object from the <answer>...</answer> region.
    Preference: fenced ```json blocks. Fallback: first {...} span.
    Returns: (parsed, True) on success; ({}, False) otherwise.
    """
    try:
        # Focus on the answer region if present
        m = ANSWER_RE.search(text)
        region = m.group(1) if m else text

        # Prefer fenced code
        f = FENCE_RE.search(region)
        candidate = (f.group(1) if f else region).strip()

        # Find a plausible JSON object: from first '{' to last '}' in the candidate
        start = candidate.find('{')
        end   = candidate.rfind('}')
        if start == -1 or end == -1 or end <= start:
            return {}, False

        obj = candidate[start:end+1]

        # Minimal cleanup: remove trailing commas before } or ]
        obj = re.sub(r",(\s*[}\]])", r"\1", obj).strip('`').strip()

        parsed = json.loads(obj)
        return (parsed, True)
    except Exception:
        return {}, False


def _iou_3d_9dof_oriented_as_aabb(box1, box2, eps=1e-9):
    # box = [x,y,z,w,h,d,rx,ry,rz]
    if box1 is None or box2 is None:
        return 0.0
    if not (isinstance(box1, (list, tuple)) and isinstance(box2, (list, tuple))):
        return 0.0
    if len(box1) != 9 or len(box2) != 9:
        return 0.0
    try:
        cx1, cy1, cz1, w1, h1, d1, rx1, ry1, rz1 = map(float, box1)
        cx2, cy2, cz2, w2, h2, d2, rx2, ry2, rz2 = map(float, box2)
    except Exception:
        return 0.0

    R1 = R.from_euler("xyz", [rx1, ry1, rz1]).as_matrix()
    R2 = R.from_euler("xyz", [rx2, ry2, rz2]).as_matrix()

    def get_corners(w,h,d):
        return np.array([[x,y,z]
                         for x in [-w/2, w/2]
                         for y in [-h/2, h/2]
                         for z in [-d/2, d/2]])

    c1 = (R1 @ get_corners(w1,h1,d1).T).T + np.array([cx1,cy1,cz1])
    c2 = (R2 @ get_corners(w2,h2,d2).T).T + np.array([cx2,cy2,cz2])

    min1, max1 = c1.min(axis=0), c1.max(axis=0)
    min2, max2 = c2.min(axis=0), c2.max(axis=0)

    inter_min = np.maximum(min1, min2)
    inter_max = np.minimum(max1, max2)
    inter_dims = np.maximum(0.0, inter_max - inter_min)
    inter_vol = float(np.prod(inter_dims))

    vol1 = float(np.prod(max1 - min1))
    vol2 = float(np.prod(max2 - min2))

    union_vol = vol1 + vol2 - inter_vol + eps
    return inter_vol / union_vol

def bbox3d_reward_only(completions, solution, **kwargs):
    """
    Reward only the 3D box prediction via IoU in [0,1].
    """
    rewards = []
    debug = os.getenv("DEBUG_MODE") == "true"
    log_path = os.getenv("LOG_PATH")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    contents = [c[0]["content"] for c in completions]
    for content, gt in zip(contents, solution):
        pred, ok = parse_json(content)
        pbox = pred.get("bbox_3d") if ok and isinstance(pred, dict) else None
        gt, ok = parse_json(gt)
        gbox = gt.get("bbox_3d") if ok and isinstance(gt, dict) else None
        iou = _iou_3d_9dof_oriented_as_aabb(pbox, gbox)
        rewards.append(float(np.clip(iou, 0.0, 1.0)))
        if debug and log_path:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{now}] bbox3d_reward_only: pred_len={len(pbox) if isinstance(pbox,(list,tuple)) else None} "
                        f"iou={iou:.4f}\n")
    return rewards


def frame_reward_only(completions, solution, tolerance=1, **kwargs):
    """
    Reward just the frame prediction accuracy.
    Returns a list[float] (0..1).
    """
    def frame_score(pred_frame, gt_frame, tol):
        if pred_frame is None or gt_frame is None:
            return 0.0
        try:
            int(pred_frame)
            int(gt_frame)
        except Exception:
            return 0.0
        dist = abs(int(pred_frame) - int(gt_frame))
        if dist == 0:
            return 1.0
        if dist > tol:
            return 0.0
        return 1.0 - dist / tol

    rewards = []
    debug = os.getenv("DEBUG_MODE") == "true"
    log_path = os.getenv("LOG_PATH")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    contents = [c[0]["content"] for c in completions]
    for content, gt in zip(contents, solution):
        pred, ok = parse_json(content)
        pf = pred.get("frame") if ok and isinstance(pred, dict) else None
        gt, ok = parse_json(gt)
        gf = gt.get("frame") if ok and isinstance(gt, dict) else None
        r = frame_score(pf, gf, tolerance)
        rewards.append(r)
        if debug and log_path:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{now}] frame_reward_only: pred={pf} gt={gf} r={r:.3f}\n")
    return rewards

import json as _json
import numpy as _np
import torch as _torch

# lazy imports so the file loads fast if reward isn't used
from utils import EulerDepthInstance3DBoxes

def transform_scanrefer_bbox(bbox, extrinsic=None):
    center = bbox[0:3]
    sizes = bbox[3:6]
    rot = R.from_euler("zxy", np.array(bbox[6:9]))
    if extrinsic is not None:
        center = (
            (extrinsic @ np.array([*center, 1]).reshape(4, 1)).reshape(4)[:3].tolist()
        )
        mat = extrinsic[:3, :3] @ rot.as_matrix()
        rot = R.from_matrix(mat)
    zxy = list(rot.as_euler("zxy"))

    return center + sizes + zxy

_ANSWER_RE = re.compile(r"<\s*answer\s*>(.*?)<\s*/\s*answer\s*>", re.DOTALL | re.IGNORECASE)
_FENCE_RE  = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)

def _extract_json_like(txt: str) -> str | None:
    """Return the first plausible JSON object from txt (answer region preferred)."""
    m = _ANSWER_RE.search(txt)
    region = m.group(1) if m else txt
    f = _FENCE_RE.search(region)
    cand = (f.group(1) if f else region).strip()
    s = cand.find("{"); e = cand.rfind("}")
    return cand[s:e+1] if (s != -1 and e != -1 and e > s) else None

def _safe_load_json(obj_str: str) -> dict | None:
    try:
        cleaned = re.sub(r",\s*([}\]])", r"\1", obj_str)
        return _json.loads(cleaned)
    except Exception:
        try:
            return eval(obj_str, {"__builtins__": {}})  # last resort, still sandboxed
        except Exception:
            return None

def compute_gt_box_from_solution(sol_text: str,
                                 cam2global_list,
                                 axis_align_matrix):
    """
    Mirror your script logic:
    extrinsic = axis_align_matrix @ cam2global[frame_idx]
    gt_aligned = transform_scanrefer_bbox(gt_bbox_9dof, extrinsic)
    Returns (gt_aligned_9dof:list[9], frame_idx:int) or (None, None) on failure.
    """
    js = _extract_json_like(sol_text)
    if not js:
        return None, None
    obj = _safe_load_json(js)
    if not isinstance(obj, dict):
        return None, None

    # accept either 'frame' or 'frame_idx'
    frame_key = "frame_idx" if "frame_idx" in obj else ("frame" if "frame" in obj else None)
    if frame_key is None:
        return None, None

    try:
        frame_idx = int(obj[frame_key])
    except Exception:
        return None, None

    bbox = obj.get("bbox_3d")
    if not (isinstance(bbox, (list, tuple)) and len(bbox) >= 9):
        # also support nested dict style: {"bbox_3d": {"bbox_3d": [...]}}
        if isinstance(bbox, dict) and "bbox_3d" in bbox and isinstance(bbox["bbox_3d"], (list, tuple)) and len(bbox["bbox_3d"]) >= 9:
            bbox = bbox["bbox_3d"]
        else:
            return None, None

    try:
        A  = _np.array(axis_align_matrix, dtype=_np.float32)              # (4,4)
        C  = _np.array(cam2global_list[frame_idx], dtype=_np.float32)     # (4,4)
        Ex = A @ C
        bbox9 = [float(v) for v in bbox[:9]]
        gt_aligned = transform_scanrefer_bbox(bbox9, extrinsic=Ex)        # list[9] in aligned coords
        return gt_aligned, frame_idx
    except Exception:
        return None, None

def bbox3d_global_reward(
    completions,                 # list[str] or conversational; we only need the assistant text
    solution,                    # list[str] GT answers containing frame/bbox JSON
    # *,
    # parsed_frames=None,          # optional fast-path from trainer
    # parsed_bboxes=None,          # optional fast-path from trainer
    # cam2global=None,             # list[list[4x4]] per sample
    # axis_align_matrix=None,      # list[4x4] per sample
    **kwargs,
):
    """
    IoU in [0,1] computed exactly like your evaluator, but the GT bbox is derived
    from the provided `solution` string via compute_gt_box_from_solution(...).
    For the prediction, we also transform with axis_align_matrix @ cam2global[pred_frame].
    """
    # if cam2global is None or axis_align_matrix is None:
    #     # If geometry is missing, fall back to your previous AABB-approx reward
    #     return bbox3d_reward_only(completions, solution, parsed_bboxes=parsed_bboxes, **kwargs)

    cam2global = kwargs.get("cam2global", None)
    axis_align_matrix = kwargs.get("axis_align_matrix", None)

    rewards = []

    # helper: robustly get pred (frame, box) from completion string or pre-parsed cache
    def _get_pred(i):
        pred, ok = parse_json(completions[i][0]['content'])
        print(f"Pred: {pred}, OK: {ok}")
        if not ok or not isinstance(pred, dict):
            return None, None
        pf = pred.get("frame")
        pb = pred.get("bbox_3d")
        if pb is None or pf is None:
            return None, None
        try:
            pf = int(pf)
        except Exception:
            return None, None
        if not (isinstance(pb, (list, tuple)) and len(pb) >= 9):
            return None, None
        return pf, [float(v) for v in pb[:9]]

    for i in range(len(completions)):
        try:
            # 1) GT aligned box from solution
            gt_aligned, gt_frame = compute_gt_box_from_solution(
                sol_text=solution[i],
                cam2global_list=cam2global[i],
                axis_align_matrix=axis_align_matrix[i],
            )
            if gt_aligned is None:
                rewards.append(0.0); continue

            # 2) Pred aligned box from completion (using its own frame)
            pf, pbox9 = _get_pred(i)
            if pf is None:
                rewards.append(0.0); continue

            A = _np.array(axis_align_matrix[i], dtype=_np.float32)
            C_list = cam2global[i]
            if not (0 <= pf < len(C_list)):
                rewards.append(0.0); continue
            Ex_pred = A @ _np.array(C_list[pf], dtype=_np.float32)

            pred_aligned = transform_scanrefer_bbox(pbox9, extrinsic=Ex_pred)

            # 3) IoU via EulerDepthInstance3DBoxes
            iou = EulerDepthInstance3DBoxes.overlaps(
                EulerDepthInstance3DBoxes(_torch.tensor([pred_aligned], dtype=_torch.float32)),
                EulerDepthInstance3DBoxes(_torch.tensor([gt_aligned], dtype=_torch.float32)),
            ).item()

            rewards.append(float(max(0.0, min(1.0, iou))))
        except Exception:
            rewards.append(0.0)

    return rewards

def accuracy_reward(completions, solution, **kwargs):
    
    def extract_answer(text):
        pattern = r'<answer>\s*(.*?)\s*</answer>'
        match = re.search(pattern, text, re.DOTALL)
        if match:
            return match.group(1).strip()
        return ""

    def normalize_number(num_str):
        try:
            num_str = num_str.replace(',', '')
            return float(num_str)
        except Exception as e:
            print(f"Error converting '{num_str}' to float: {e}")
            return None

    def wer(reference, hypothesis):
        ref_words = reference.split()
        hyp_words = hypothesis.split()
        m = len(ref_words)
        n = len(hyp_words)
        d = [[0]*(n+1) for _ in range(m+1)]
        for i in range(m+1):
            d[i][0] = i
        for j in range(n+1):
            d[0][j] = j
        for i in range(1, m+1):
            for j in range(1, n+1):
                if ref_words[i-1] == hyp_words[j-1]:
                    d[i][j] = d[i-1][j-1]
                else:
                    d[i][j] = 1 + min(d[i-1][j], d[i][j-1], d[i-1][j-1])
        return d[m][n] / max(1, m)


    def compute_rouge_score(reference, hypothesis, use_stemmer=True):
        scorer = rouge_scorer.RougeScorer(['rouge1', 'rouge2', 'rougeL'], use_stemmer=use_stemmer)
        scores = scorer.score(reference, hypothesis)
        average_fmeasure = (scores['rouge1'].fmeasure + scores['rouge2'].fmeasure + scores['rougeL'].fmeasure) / 3
        return average_fmeasure
    

    question_type = kwargs['problem_type'][0]
    
    contents = [completion[0]["content"] for completion in completions]
    current_time = datetime.now().strftime("%d-%H-%M-%S-%f")
    rewards = []

    for content, sol in zip(contents, solution):
    
        try:
            output_ans = extract_answer(content)
            gt_ans = extract_answer(sol)
            print(f"Output Answer: {output_ans}, Ground Truth Answer: {gt_ans}")
            if question_type == "multiple choice":
                reward = 1.0 if output_ans.strip() == gt_ans.strip() else 0.0
            elif question_type == "numerical":
                gt_has_decimal = ("." in gt_ans) or ("," in gt_ans)
                out_has_decimal = ("." in output_ans) or ("," in output_ans)
                if gt_has_decimal != out_has_decimal:
                    reward = 0.0
                else:
                    gt_number = normalize_number(gt_ans)
                    out_number = normalize_number(output_ans)
                    if gt_number is None or out_number is None:
                        reward = 0.0
                    else:
                        reward = 1.0 if round(gt_number, 2) == round(out_number, 2) else 0.0
            elif question_type == "OCR":
                error_rate = wer(gt_ans, output_ans)
                reward = 1 - error_rate
                reward = max(0.0, min(1.0, reward))
            elif question_type == "free-form":
                score = compute_rouge_score(gt_ans, output_ans)
                reward = max(0.0, min(1.0, score))
            elif question_type == "regression":
                gt_number = normalize_number(gt_ans)
                out_number = normalize_number(output_ans)
                if gt_number is None or out_number is None:
                    reward = 0.0
                else:
                    if out_number == gt_number:
                        reward = 1.0
                    else:
                        diff = abs(out_number - gt_number)          # no epsilon here
                        denom = abs(gt_number) + 1e-9                # epsilon only in denom
                        rel_diff = diff / denom
                        rel_diff = min(1.0, max(0.0, rel_diff))
                        reward = 1.0 - rel_diff
            else:
                reward = 0.0
        except Exception as e:
            print(f"Error in reward_fn for question_type '{question_type}': {e}")
            reward = 0.0
    
        rewards.append(reward)
        
        if os.getenv("DEBUG_MODE") == "true":
            log_path = os.getenv("LOG_PATH")
            # local_rank = int(os.getenv("LOCAL_RANK", 0))
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"------------- {current_time} Accuracy reward: {reward} -------------\n")
                f.write(f"Question Type: {question_type}\n")
                # f.write(f"Content: {content}\n")
                f.write(f"GT Solution: {sol}\n")
                f.write(f"Extracted Output Answer: {output_ans}\n")
                f.write(f"reward list: {rewards}\n")
            
    return rewards


def qa_format_reward(completions, **kwargs):
    """Reward function that checks if the completion has a specific format."""
    pattern = r"<think>.*?</think>\s*<answer>.*?</answer>"
    completion_contents = [completion[0]["content"] for completion in completions]
    matches = [re.fullmatch(pattern, content, re.DOTALL) for content in completion_contents]
    return [1.0 if match else 0.0 for match in matches]

def format_reward(completions, **kwargs):
    """
    Shaped format reward for spatio-temporal 3D grounding answers.

    Expected structure (inside <answer> … </answer>):
        ```json
        {"frame": <int>, "bbox_3d": [x, y, z, w, h, d, rx, ry, rz]}
        ```

    Two modes:
      - Normal (default): returns partial credit in [0,1] (backwards compatible).
      - Strict (format_strict=True via kwargs or env FORMAT_STRICT=true): returns 1.0 only
        if the fenced JSON is present and fully valid (frame int, bbox_3d numeric length 9,
        bbox sizes > 0, angles finite); otherwise 0.0.

    Use strict mode to heavily penalize malformed outputs that later break the evaluator.
    """
    import json, os, re
    from datetime import datetime
    import math

    # runtime-controlled strictness
    format_strict = kwargs.get("format_strict", None)
    if format_strict is None:
        format_strict = os.getenv("FORMAT_STRICT", "false").lower() == "true"

    # Weights (used only in non-strict mode)
    W = {
        "has_tags":        0.15,  # both <think>..</think> and <answer>..</answer>
        "has_fence":       0.15,  # fenced code block in <answer>
        "json_parsed":     0.25,  # JSON loads successfully
        "has_keys":        0.20,  # required keys present
        "frame_int":       0.10,  # frame is an integer
        "bbox_len":        0.10,  # bbox_3d length == 9 and numeric
        # clean_answer removed from high importance; strict mode enforces cleanliness
    }

    # Helper regexes
    THINK_RE  = re.compile(r"<think>(.*?)</think>", re.DOTALL)
    ANSWER_RE = re.compile(r"<answer>(.*?)</answer>", re.DOTALL)
    FENCE_RE  = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)  # capture content inside a fenced block

    def _log(msg):
        if os.getenv("DEBUG_MODE") == "true":
            path = os.getenv("LOG_PATH")
            if path:
                with open(path, "a", encoding="utf-8") as f:
                    f.write(msg + "\n")
            else:
                print(msg)

    def _is_valid_bbox_list(bbox):
        # numeric list of length 9, reasonable sizes
        if not isinstance(bbox, (list, tuple)):
            return False
        if len(bbox) < 9:
            return False
        try:
            bx = [float(v) for v in bbox[:9]]
        except Exception:
            return False
        # require positive sizes for w,h,d
        w, h, d = bx[3], bx[4], bx[5]
        if not (math.isfinite(w) and math.isfinite(h) and math.isfinite(d)):
            return False
        if w <= 0.0 or h <= 0.0 or d <= 0.0:
            return False
        # angles finite
        for a in bx[6:9]:
            if not math.isfinite(a):
                return False
        return True

    rewards = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for completion in completions:
        content = completion[0]["content"] if completion and completion[0].get("content") is not None else ""
        score_parts = {k: 0.0 for k in W}

        # 1) Tags
        think_m = THINK_RE.search(content)
        ans_m   = ANSWER_RE.search(content)
        if think_m and ans_m:
            score_parts["has_tags"] = W["has_tags"]

        # 2) Extract <answer> body
        answer_body = ans_m.group(1).strip() if ans_m else ""

        # 3) Fenced block
        fence_m = FENCE_RE.search(answer_body)
        json_text = None
        if fence_m:
            score_parts["has_fence"] = W["has_fence"]
            json_text = fence_m.group(1).strip()
        else:
            # fallback: try to find a bare JSON object in the answer (looser)
            bare_obj = re.search(r"\{.*\}", answer_body, re.DOTALL)
            if bare_obj:
                json_text = bare_obj.group(0).strip()

        parsed = None
        # 4) Parse JSON (try minor normalizations without hallucinating)
        if json_text:
            try:
                cleaned = re.sub(r",\s*([}\]])", r"\1", json_text)
                parsed = json.loads(cleaned)
                score_parts["json_parsed"] = W["json_parsed"]
            except Exception:
                parsed = None

        # 5) Validate keys & structure
        has_frame = False
        has_bbox = False
        if isinstance(parsed, dict):
            has_frame = "frame" in parsed
            has_bbox  = "bbox_3d" in parsed
            if has_frame and has_bbox:
                score_parts["has_keys"] = W["has_keys"]

            # frame must be an integer
            if has_frame:
                try:
                    if isinstance(parsed["frame"], int):
                        score_parts["frame_int"] = W["frame_int"]
                    else:
                        # allow numeric string only in non-strict mode
                        pf = parsed["frame"]
                        if isinstance(pf, str) and pf.isdigit():
                            score_parts["frame_int"] = W["frame_int"] * 0.5
                except Exception:
                    pass

            # bbox_3d must be numeric list of length 9
            if has_bbox and isinstance(parsed["bbox_3d"], (list, tuple)):
                if _is_valid_bbox_list(parsed["bbox_3d"]):
                    score_parts["bbox_len"] = W["bbox_len"]
                else:
                    # small partial credit if length==9 but sizes non-positive or some non-numeric
                    if len(parsed["bbox_3d"]) >= 9:
                        try:
                            [float(v) for v in parsed["bbox_3d"][:9]]
                            score_parts["bbox_len"] = W["bbox_len"] * 0.3
                        except Exception:
                            pass

        # Strict mode: require fenced JSON + parsed dict + keys + frame int + valid bbox -> 1.0, else 0.0
        if format_strict:
            ok = False
            if fence_m and isinstance(parsed, dict):
                # require exact keys and validity
                if ("frame" in parsed) and ("bbox_3d" in parsed) and isinstance(parsed["frame"], int) and _is_valid_bbox_list(parsed["bbox_3d"]):
                    ok = True
            score = 1.0 if ok else 0.0
            rewards.append(score)

            _log(
                f"[{now}] format_reward (strict) score={score:.3f} (fence={bool(fence_m)}, parsed={isinstance(parsed,dict)}, "
                f"frame_int={isinstance(parsed, dict) and isinstance(parsed.get('frame', None), int)}, bbox_valid={_is_valid_bbox_list(parsed.get('bbox_3d')) if isinstance(parsed, dict) else False})"
            )
            continue  # next completion

        # Non-strict: shaped score (normalized)
        score = sum(score_parts.values())
        # normalize to [0,1] (weights sum to 1.0 by design)
        score = max(0.0, min(1.0, score))
        rewards.append(score)

        # brief trace
        _log(
            f"[{now}] format_reward score={score:.3f} "
            f"(tags={score_parts['has_tags']>0}, fence={score_parts['has_fence']>0}, "
            f"json={score_parts['json_parsed']>0}, keys={score_parts['has_keys']>0}, "
            f"frame_int={score_parts['frame_int']>0}, bbox_len={score_parts['bbox_len']>0})"
        )

    return rewards


# reward_funcs_registry = {
#     # "accuracy": accuracy_reward,
#     "format": format_reward,
#     "grounding_3d": grounding_3d_reward,
# }


reward_funcs_registry = {
    "format":  format_reward,
    "qa_format": qa_format_reward,
    "frame":   frame_reward_only,
    "bbox3d":  bbox3d_reward_only,                    # (old approx, keep if useful)
    "bbox3d_global": bbox3d_global_reward,  # <-- new
    "accuracy": accuracy_reward,
}


SYSTEM_PROMPT = (
    "A conversation between User and Assistant. The user asks a question, and the Assistant solves it. The assistant "
    "first thinks about the reasoning process in the mind and then provides the user with the answer. The reasoning "
    "process and answer are enclosed within <think> </think> and <answer> </answer> tags, respectively, i.e., "
    "<think> reasoning process here </think><answer> answer here </answer>"
)


@dataclass
class ExtraConfig:
    pretrained_ckpt_path: Optional[str] = field(
        default=None,
        metadata={"help": "Qwen pretrained weights."},
    )
    vggt_path: Optional[str] = field(
        default=None,
        metadata={"help": "VGGT pretrained weights."},
    )
    embed_dim: int = field(
        default=1024,
        metadata={"help": "VGGT embedding dimension."},
    )
    merger_type: str = field(
        default='camera',
        metadata={"help": "Merger type: camera | patch."},
    )
    fusion_op: str = field(
        default='add',
        metadata={"help": "3D fusion operation: add | concat | ..."},
    )
    group_chunk_size: int = field(
        default=4,
        metadata={"help": "Group chunk size for GRPO."},
    )
    group_chunk: bool = field(
        default=False,
        metadata={"help": "Whether to use group chunking for GRPO."},
    )
    group_chunk_gen_seed: int = field(
        default=42,
        metadata={"help": "Random seed for group chunk generation."},
    )
    use_optimize_trainer: bool = field(
        default=False,  
        metadata={"help": "Whether to use OptimizeTrainer."},
    )
    micro_chunk_size: int = field(
        default=2,
        metadata={"help": "Micro chunk size for OptimizeTrainer."},
    )
    save_at_start: bool = field(
        default=False,
        metadata={"help": "Whether to save the pretrained model after training."},
    )
    use_dense_supervision: bool = field(
        default=False,
        metadata={"help": "Whether to use dense supervision."},
    )
    reference_frame: str = field(
        default='first',
        metadata={"help": "Reference frame for dense supervision: first | previous."},
    )


def main(script_args, training_args, model_args, extra_args):
    # Get reward functions
    registry = build_reward_registry(script_args)
    registry.update(build_reward_registry_threedod(script_args))
    reward_funcs = [registry[name] for name in script_args.reward_funcs]

    if script_args.dataset_name.endswith('.json') or script_args.dataset_name.endswith('.jsonl'):
        dataset =  DatasetDict({"train": Dataset.from_json(script_args.dataset_name)})
    else:
        # Load the dataset
        dataset = load_dataset(script_args.dataset_name, name=script_args.dataset_config)


    # Format into conversation
    def make_conversation(example):
        return {
            "prompt": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": example["problem"]},
            ],
        }

    
    QUESTION_BASE = (
    "{Question}\n"
    "Please think about this question as if you were a human pondering deeply. "
    "Engage in an internal dialogue using expressions such as 'let me think', 'wait', 'Hmm', 'oh, I see', 'let's break it down', etc, or other natural language thought expressions "
    "It's encouraged to include self-reflection or verification in the reasoning process. "
    "Provide your detailed reasoning between the <think> </think> tags, and then give your final answer between the <answer> </answer> tags. "
    )
    ANSWER_EXAMPLE = (
    "The output answer format should be as follows: <think> ... </think> "
    "<answer>```json\n\t{{\"frame\": 23, \"bbox_3d\": [x, y, z, w, h, d, psi, theta, phi]}}\n```</answer>"
    )
    # QUESTION_TEMPLATE = (
    #     "{Question}\n"
    #     "Please think about this question as if you were a human pondering deeply. "
    #     "Engage in an internal dialogue using expressions such as 'let me think', 'wait', 'Hmm', 'oh, I see', 'let's break it down', etc, or other natural language thought expressions "
    #     "It's encouraged to include self-reflection or verification in the reasoning process. "
    #     "Provide your detailed reasoning between the <think> </think> tags, and then give your final answer between the <answer> </answer> tags."
    # )

    # TYPE_TEMPLATE = {
    #     "multiple choice": " Please provide only the single option letter (e.g., A, B, C, D, etc.) within the <answer> </answer> tags.",
    #     "numerical": " Please provide the numerical value (e.g., 42 or 3.14) within the <answer> </answer> tags.",
    #     "OCR": " Please transcribe text from the image/video clearly and provide your text answer within the <answer> </answer> tags.",
    #     "free-form": " Please provide your text answer within the <answer> </answer> tags.",
    #     "regression": " Please provide the numerical value (e.g., 42 or 3.14) within the <answer> </answer> tags."
    # }

    def make_conversation_image(example):
        
        return {
            "prompt": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image"},
                        {"type": "text", "text": QUESTION_BASE.format(Question=example["problem"]) + ANSWER_EXAMPLE},
                    ],
                },
            ],
        }
    
        
    def make_conversation_video(example):
        return {
            "prompt": [
                {
                    "role": "user",
                    "content": [
                        {"type": "video"},
                        {"type": "text", "text": QUESTION_BASE.format(Question=example["problem"]) + ANSWER_EXAMPLE},
                    ],
                },
            ],
    }
        
    def make_conversation_image_and_video(example):
        if example["problem_type"] == 'multiple choice':
            question = example['problem'] + "Options:\n"
            for op in example["options"]:
                question += op + "\n"
        else:
            question = example['problem']

        if "multiple_images" in example["data_type"]:
            path_list = example["path"]
            # print(f"example: {example['problem']}")
            prompt_text = QUESTION_BASE.format(Question=question) + ANSWER_EXAMPLE
            user_content = replace_image_tokens_with_content(prompt_text, path_list, max_pixels=script_args.max_pixels, min_pixels=script_args.min_pixels, resized_height=script_args.resized_height, resized_width=script_args.resized_width)
            msg = {"prompt": [{"role": "user", "content": user_content}]}
        else:
            msg ={
                "prompt": 
                [{
                        "role": "user",
                        "content": [
                            {
                                "type": example['data_type'],
                            },
                            {
                                "type": "text",
                                "text": QUESTION_BASE.format(Question=question) + ANSWER_EXAMPLE,
                            }
                            ]
                    }]
                }
        
        return msg

    if script_args.debug_flag:
        from ipdb import set_trace
        import torch.distributed as dist
        if not dist.is_initialized() or dist.get_rank() == 0:
            set_trace()
    dataset = dataset.map(make_conversation_image_and_video)

    if hasattr(extra_args, "use_optimize_trainer") and extra_args.use_optimize_trainer:
        trainer_cls = Qwen2VLGRPOTrainerOptimizeVGLLM
    else:
        trainer_cls = Qwen2VLGRPOTrainer if not training_args.use_vllm else Qwen2VLGRPOVLLMTrainerModified
    print("using: ", trainer_cls)

    # Initialize the GRPO trainer
    trainer = trainer_cls(
        model=model_args.model_name_or_path,
        reward_funcs=reward_funcs,
        args=training_args,
        script_args=script_args,
        train_dataset=dataset[script_args.dataset_train_split],
        eval_dataset=dataset[script_args.dataset_test_split] if training_args.eval_strategy != "no" else None,
        peft_config=get_peft_config(model_args),
        attn_implementation=model_args.attn_implementation,
        max_pixels=script_args.max_pixels,
        min_pixels=script_args.min_pixels,
        extra_args=extra_args,
        model_args=model_args,
    )
    
    if training_args.resume_from_checkpoint is not None:
        checkpoint = training_args.resume_from_checkpoint
        trainer.train(resume_from_checkpoint=checkpoint)
    else:
        trainer.train()

    # Save and push to hub
    trainer.save_model(training_args.output_dir)
    if training_args.push_to_hub:
        trainer.push_to_hub(dataset_name=script_args.dataset_name)


if __name__ == "__main__":
    parser = TrlParser((GRPOScriptArguments, GRPOConfig, ModelConfig, ExtraConfig))
    script_args, training_args, model_args, extra_args = parser.parse_args_and_config()
    main(script_args, training_args, model_args, extra_args)
