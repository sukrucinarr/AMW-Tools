import re
import numpy as np
import torch
from collections import defaultdict

# from your eval codebase
# ensure this class is imported/in-scope
from utils import EulerDepthInstance3DBoxes

ANSWER_RE = re.compile(r"<\s*answer\s*>(.*?)<\s*/\s*answer\s*>", re.DOTALL | re.IGNORECASE)

def _extract_answer_text(full_text: str) -> str:
    m = ANSWER_RE.search(full_text or "")
    return (m.group(1) if m else (full_text or "")).strip()

def parse_preds_like_eval(completion_text: str):
    """
    Mirror threedod_process_results():
      lines = results[0].strip('\n').strip("```").strip("json").strip("\n").split("\n")
      for line: if "bbox_3d" not in line and "label" not in line: continue
               pred_box = eval(line)
    BUT we need to handle fenced JSON with indentation too.
    """
    ans = _extract_answer_text(completion_text)

    # mimic their stripping behavior (works for ```json ... ```)
    s = ans.strip("\n")
    s = s.strip("```").strip("json").strip("\n")  # same as eval (a bit hacky but matches)

    lines = s.split("\n")

    pred = []
    for line in lines:
        line = line.strip().strip(",")
        if ("bbox_3d" not in line) and ("label" not in line):
            continue
        try:
            obj = eval(line, {"__builtins__": {}})  # safer-ish
            if isinstance(obj, dict):
                pred.append(obj)
        except Exception:
            # fallback: if the whole answer is one dict spanning multiple lines, try eval once
            pass

    if len(pred) == 0:
        # fallback: try eval on the whole stripped string (common for single-dict json)
        try:
            obj = eval(s, {"__builtins__": {}})
            if isinstance(obj, dict):
                pred = [obj]
            elif isinstance(obj, list):
                pred = [x for x in obj if isinstance(x, dict)]
        except Exception:
            pred = []

    # normalize -> label-> list[np.array(9)]
    pred_bbox_dict = defaultdict(list)
    for b in pred:
        try:
            lab = b["label"]
            bb = np.array(b["bbox_3d"], dtype=float)
            pred_bbox_dict[lab].append(bb)
        except Exception:
            continue

    return pred_bbox_dict


@torch.no_grad()
def _iou3d(pred_bbox9: np.ndarray, gt_bbox9: np.ndarray) -> float:
    iou = EulerDepthInstance3DBoxes.overlaps(
        EulerDepthInstance3DBoxes(torch.tensor([pred_bbox9], dtype=torch.float32)),
        EulerDepthInstance3DBoxes(torch.tensor([gt_bbox9], dtype=torch.float32)),
    )
    return float(iou.item())

def compute_tp_fp_fn_like_eval(gt_bbox_dict, pred_bbox_dict, iou_threshold=0.25):
    """
    Mirrors compute_ap() but also returns per-pred max_iou list for shaping rewards.
    """
    used_gt = defaultdict(set)
    all_tp = defaultdict(int)
    all_fp = defaultdict(int)
    all_fn = defaultdict(int)

    per_pred_max_ious = []      # dense: record max_iou per pred (even if below thr)
    per_pred_tp_ious = []       # only IoUs of true positives

    for category in pred_bbox_dict:
        for pred_bbox in pred_bbox_dict[category]:
            gt_box_match = -1
            max_iou = 0.0

            # IMPORTANT: eval assumes gt_bbox_dict[category] exists; if missing, it's empty list
            gt_list = gt_bbox_dict.get(category, [])

            for i, gt_box in enumerate(gt_list):
                if i in used_gt[category]:
                    continue
                try:
                    iou = _iou3d(pred_bbox, np.array(gt_box, dtype=float))
                except Exception:
                    iou = 0.0
                if iou > max_iou:
                    max_iou = iou
                    gt_box_match = i

            per_pred_max_ious.append(max_iou)

            # IMPORTANT: strict ">" like eval
            if max_iou > iou_threshold:
                used_gt[category].add(gt_box_match)
                all_tp[category] += 1
                per_pred_tp_ious.append(max_iou)
            else:
                all_fp[category] += 1

    for category in gt_bbox_dict:
        for i, _gt_box in enumerate(gt_bbox_dict[category]):
            if i not in used_gt[category]:
                all_fn[category] += 1

    TP = sum(all_tp.values())
    FP = sum(all_fp.values())
    FN = sum(all_fn.values())

    return TP, FP, FN, per_pred_max_ious, per_pred_tp_ious

def threedod_f1_reward_only(completions, solution, **kwargs):
    """
    Needs GT: kwargs["gt_boxes"] should be batch list where each item is doc["boxes"] list.
    Each doc["boxes"] item is {"label": str, "bbox_3d": [...]}
    """
    tau = float(kwargs.get("iou_threshold", 0.25))
    gt_boxes_batch = kwargs.get("boxes", None)

    rewards = []
    for i in range(len(completions)):
        text = completions[i][0].get("content", "") if completions[i] and completions[i][0] else ""
        pred_bbox_dict = parse_preds_like_eval(text)

        # ---- build GT dict exactly like threedod_process_results ----
        gt_bbox_dict = defaultdict(list)
        if gt_boxes_batch is None:
            # If you do not pass gt_boxes, this will be empty => reward ~ 0.
            # Better to raise to catch pipeline bugs:
            rewards.append(0.0)
            continue

        for b in gt_boxes_batch[i]:
            gt_bbox_dict[b["label"]].append(b["bbox_3d"])

        TP, FP, FN, _, _ = compute_tp_fp_fn_like_eval(gt_bbox_dict, pred_bbox_dict, iou_threshold=tau)

        denom = 2 * TP + FP + FN
        f1 = (2 * TP / denom) if denom > 0 else 0.0
        rewards.append(float(f1))

    return rewards


def threedod_iou_reward_only(completions, solution, **kwargs):
    """
    iou_mode:
      - "mean_max": mean of per-pred max_iou (dense)
      - "mean_tp": mean IoU over TPs only (quality of matches)
    """
    tau = float(kwargs.get("iou_threshold", 0.25))
    iou_mode = kwargs.get("iou_mode", "mean_max")
    gt_boxes_batch = kwargs.get("boxes", None)
    # print(f"keys of kwargs: {list(kwargs.keys())}")
    # print(f"gt_boxes_batch: {gt_boxes_batch}")

    rewards = []
    for i in range(len(completions)):
        text = completions[i][0].get("content", "") if completions[i] and completions[i][0] else ""
        pred_bbox_dict = parse_preds_like_eval(text)

        gt_bbox_dict = defaultdict(list)
        if gt_boxes_batch is None:
            rewards.append(0.0)
            continue

        for b in gt_boxes_batch[i]:
            gt_bbox_dict[b["label"]].append(b["bbox_3d"])

        TP, FP, FN, per_pred_max_ious, per_pred_tp_ious = compute_tp_fp_fn_like_eval(
            gt_bbox_dict, pred_bbox_dict, iou_threshold=tau
        )

        if iou_mode == "mean_tp":
            rewards.append(float(np.mean(per_pred_tp_ious)) if len(per_pred_tp_ious) else 0.0)
        else:
            rewards.append(float(np.mean(per_pred_max_ious)) if len(per_pred_max_ious) else 0.0)

    return rewards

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

def threedod_format_reward(completions, **kwargs):
    rewards = []
    for c in completions:
        text = c[0].get("content", "") if c and c[0] else ""
        ans = _extract_answer_text(text)
        ok = ("label" in ans) and ("bbox_3d" in ans)
        rewards.append(1.0 if ok else 0.0)
    return rewards

def build_reward_registry_threedod(script_args):
    tau = float(getattr(script_args, "iou_threshold", 0.25))
    iou_mode = getattr(script_args, "threedod_iou_mode", "mean_max")

    f1_fn = bind_with_name(threedod_f1_reward_only, name="threedod_f1", iou_threshold=tau)
    iou_fn = bind_with_name(threedod_iou_reward_only, name="threedod_iou", iou_threshold=tau, iou_mode=iou_mode)
    fmt_fn = bind_with_name(threedod_format_reward, name="threedod_format")

    return {"threedod_f1": f1_fn, "threedod_iou": iou_fn, "threedod_format": fmt_fn}
