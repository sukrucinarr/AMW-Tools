"""Single-image, multi-scale PGM inference."""

import math
from dataclasses import dataclass

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torch import nn
from torchvision import transforms
from torchvision.ops import masks_to_boxes, nms

from config import PROJECTION_DIM
from models.vit import DinoCluster, vit_base
from utils import data_process
from utils.crf import dense_crf


@dataclass(frozen=True)
class InferenceConfig:
    image_size: int = 512
    mask_size: int = 256
    tile_scales: tuple = (0.5, 0.25)
    anchor_strides: tuple = (2, 4, 4, 4)
    head_area_limits: tuple = (16 * 16, 16 * 32, None, None)
    quality_foreground_threshold: float = 0.3
    quality_binary_threshold: float = 0.5
    quality_edge_threshold: float = 0.3
    minimum_edge_score: float = 1.0
    minimum_maskness: float = 0.83
    border_binary_threshold: float = 0.58
    border_pixel_threshold: int = 5
    matrix_nms_threshold: float = 0.6
    within_tile_nms_threshold: float = 0.7
    cross_tile_binary_threshold: float = 0.6
    cross_tile_nms_threshold: float = 0.8


@dataclass(frozen=True)
class Window:
    y0: int
    x0: int
    y1: int
    x1: int
    scale: str

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def width(self):
        return self.x1 - self.x0


@dataclass
class Candidate:
    soft_mask: torch.Tensor
    score: float
    window: Window


@dataclass
class Prediction:
    mask: np.ndarray
    score: float
    bbox: tuple
    area: int
    scale: str


def _unwrap_state_dict(checkpoint):
    if not isinstance(checkpoint, dict):
        raise TypeError("PGM checkpoint must contain a state dictionary")
    for key in ("model", "state_dict", "module"):
        value = checkpoint.get(key)
        if isinstance(value, dict):
            checkpoint = value
            break

    state_dict = {}
    for key, value in checkpoint.items():
        if not torch.is_tensor(value):
            continue
        if key.startswith("module."):
            key = key[len("module.") :]
        state_dict[key] = value
    return state_dict


def load_pgm(checkpoint_path, device):
    """Build PGM and load a checkpoint produced by ``pgm/train.py``."""
    device = torch.device(device)
    model = DinoCluster(
        vit_base(patch_size=8, num_classes=0),
        feats_len=PROJECTION_DIM,
    )
    checkpoint = torch.load(checkpoint_path, map_location="cpu")
    model.load_state_dict(_unwrap_state_dict(checkpoint), strict=True)
    return model.to(device).eval()


def _even_pixel_size(value):
    size = max(2, int(round(value)))
    if size % 2:
        size -= 1
    return max(2, size)


def _axis_starts(length, tile_size):
    step = tile_size // 2
    count = max(1, math.ceil(max(0, length - tile_size) / step) + 1)
    return [index * step for index in range(count)]


def generate_windows(image_shape, config=InferenceConfig()):
    """Generate the global pass and exact 50%-stride square tile passes."""
    height, width = image_shape[:2]
    short_side = min(height, width)
    if short_side < 8:
        raise ValueError("PGM inference requires both image sides to be at least 8 pixels")

    windows = [Window(0, 0, height, width, "global")]
    scale_names = ("half", "quarter")
    for ratio, scale_name in zip(config.tile_scales, scale_names):
        tile_size = _even_pixel_size(short_side * ratio)
        y_starts = _axis_starts(height, tile_size)
        x_starts = _axis_starts(width, tile_size)
        windows.extend(
            Window(
                y0,
                x0,
                y0 + tile_size,
                x0 + tile_size,
                scale_name,
            )
            for y0 in y_starts
            for x0 in x_starts
        )
    return windows


def _crop_window(image, window):
    height, width = image.shape[:2]
    valid_y1 = min(window.y1, height)
    valid_x1 = min(window.x1, width)
    tile = image[window.y0:valid_y1, window.x0:valid_x1]
    pad_bottom = window.y1 - valid_y1
    pad_right = window.x1 - valid_x1
    if pad_bottom > 0 or pad_right > 0:
        tile = cv2.copyMakeBorder(
            tile,
            0,
            pad_bottom,
            0,
            pad_right,
            cv2.BORDER_REPLICATE,
        )
    return tile


def _similarity_masks(features, anchor_stride):
    if features.shape[0] != 1:
        raise ValueError("the single-image demo expects one tile at a time")
    normalized = nn.functional.normalize(features, dim=2)
    grid_size = int(normalized.shape[1] ** 0.5)
    if grid_size * grid_size != normalized.shape[1]:
        raise ValueError("PGM features must form a square patch grid")
    feature_grid = normalized.view(
        normalized.shape[0],
        grid_size,
        grid_size,
        normalized.shape[2],
    )
    anchor_indices = torch.arange(
        0,
        grid_size,
        anchor_stride,
        device=features.device,
    )
    anchors = feature_grid[:, anchor_indices]
    anchors = anchors[:, :, anchor_indices]
    anchors = anchors.reshape(1, -1, normalized.shape[2])
    similarities = torch.matmul(anchors, normalized.transpose(1, 2))
    similarities = similarities.view(-1, grid_size, grid_size)
    return torch.sigmoid((similarities - 0.5) * 10.0)


def _remove_large_masks(masks, area_limit):
    if area_limit is None:
        return masks
    binary_masks = masks > 0.5
    return masks[binary_masks.sum((1, 2)) < area_limit]


def _mask_edge(masks, gap=1):
    dy = masks[:, gap:, gap:] - masks[:, :-gap, gap:]
    dx = masks[:, gap:, gap:] - masks[:, gap:, :-gap]
    return torch.sqrt(dx * dx + dy * dy)


def _edge_score(masks, config):
    binary_masks = (masks > config.quality_binary_threshold).float()
    soft_edges = (_mask_edge(masks) > config.quality_edge_threshold).float()
    binary_edges = (_mask_edge(binary_masks) > 0).float()
    return soft_edges.sum((1, 2)) / (binary_edges.sum((1, 2)) + 1e-6)


def _select_masks(masks, config):
    foreground = masks > config.quality_foreground_threshold
    foreground_area = foreground.sum((1, 2)).float()
    maskness = (masks * foreground.float()).sum((1, 2)) / (
        foreground_area + 1e-6
    )
    edge_scores = _edge_score(masks, config)
    keep = (edge_scores > config.minimum_edge_score) & (
        maskness > config.minimum_maskness
    )
    return masks[keep], maskness[keep]


def _matrix_nms(seg_masks, labels, sigma=2.0):
    sample_count = len(labels)
    if sample_count == 0:
        return None
    mask_sums = seg_masks.sum((1, 2)).float()
    flat_masks = seg_masks.reshape(sample_count, -1).float()
    intersection = torch.mm(flat_masks, flat_masks.transpose(1, 0))
    expanded_sums = mask_sums.expand(sample_count, sample_count)
    iou = (
        intersection
        / (expanded_sums + expanded_sums.transpose(1, 0) - intersection + 1e-6)
    ).triu(diagonal=1)
    expanded_labels = labels.expand(sample_count, sample_count)
    same_label = (expanded_labels == expanded_labels.transpose(1, 0)).float()
    same_label = same_label.triu(diagonal=1)
    iou = iou * same_label
    compensation, _ = iou.max(0)
    compensation = compensation.expand(sample_count, sample_count).transpose(1, 0)
    decay = torch.exp(-sigma * (iou**2))
    compensation = torch.exp(-sigma * (compensation**2))
    coefficient, _ = (decay / compensation).min(0)
    return coefficient


def _hard_mask_nms(masks, scores, threshold):
    if len(scores) == 0:
        return masks, scores
    binary_masks = (masks > 0.5).float()
    mask_sums = binary_masks.sum((1, 2)).float()
    keep = torch.ones_like(scores, dtype=torch.bool)
    for first in range(len(scores) - 1):
        if not keep[first]:
            continue
        for second in range(first + 1, len(scores)):
            if not keep[second]:
                continue
            intersection = (binary_masks[first] * binary_masks[second]).sum()
            union = mask_sums[first] + mask_sums[second] - intersection
            if union <= 0 or intersection / union > threshold:
                keep[second] = False
    return masks[keep], scores[keep]


def _within_tile_nms(masks, scores, config):
    labels = torch.zeros_like(scores, dtype=torch.long)
    decay = _matrix_nms(masks, labels, sigma=1.4)
    if decay is None:
        return masks, scores
    keep = decay >= config.matrix_nms_threshold
    return _hard_mask_nms(
        masks[keep],
        scores[keep],
        config.within_tile_nms_threshold,
    )


def _filter_window_boundary(masks, scores, window, image_shape, config):
    if len(scores) == 0:
        return masks, scores
    binary_masks = masks > config.border_binary_threshold
    top = binary_masks[:, 0, :].sum(1)
    left = binary_masks[:, :, 0].sum(1)
    bottom = binary_masks[:, -1, :].sum(1)
    right = binary_masks[:, :, -1].sum(1)
    image_height, image_width = image_shape[:2]

    if window.y0 <= 0:
        top[:] = 0
    if window.x0 <= 0:
        left[:] = 0
    if window.y1 >= image_height:
        bottom[:] = 0
    if window.x1 >= image_width:
        right[:] = 0

    threshold = config.border_pixel_threshold
    keep = (top < threshold) & (left < threshold)
    keep &= (bottom < threshold) & (right < threshold)
    return masks[keep], scores[keep]


def _candidate_box(candidate, image_shape, config):
    binary_mask = candidate.soft_mask > config.cross_tile_binary_threshold
    if not binary_mask.any():
        return None
    box = masks_to_boxes(binary_mask.unsqueeze(0))[0]
    window = candidate.window
    mask_height, mask_width = binary_mask.shape
    x0 = window.x0 + round(float(box[0]) / mask_width * window.width)
    y0 = window.y0 + round(float(box[1]) / mask_height * window.height)
    x1 = window.x0 + round(float(box[2] + 1) / mask_width * window.width)
    y1 = window.y0 + round(float(box[3] + 1) / mask_height * window.height)
    image_height, image_width = image_shape[:2]
    x0 = min(max(x0, 0), image_width)
    x1 = min(max(x1, 0), image_width)
    y0 = min(max(y0, 0), image_height)
    y1 = min(max(y1, 0), image_height)
    if x1 <= x0 or y1 <= y0:
        return None
    return torch.tensor((x0, y0, x1, y1), dtype=torch.float32)


def _cross_tile_nms(candidates, image_shape, config):
    valid_candidates = []
    boxes = []
    scores = []
    for candidate in candidates:
        box = _candidate_box(candidate, image_shape, config)
        if box is None:
            continue
        valid_candidates.append(candidate)
        boxes.append(box)
        scores.append(candidate.score)
    if not valid_candidates:
        return []
    keep = nms(
        torch.stack(boxes),
        torch.tensor(scores, dtype=torch.float32),
        config.cross_tile_nms_threshold,
    )
    return [valid_candidates[index] for index in keep.tolist()]


def _mask_bbox(mask):
    rows, cols = np.nonzero(mask)
    if len(rows) == 0:
        return None
    return (
        int(cols.min()),
        int(rows.min()),
        int(cols.max()) + 1,
        int(rows.max()) + 1,
    )


class PGMInferencer:
    def __init__(self, model, device, config=InferenceConfig()):
        self.model = model
        self.device = torch.device(device)
        self.config = config
        self.transform = transforms.Compose(
            [
                transforms.Resize((config.image_size, config.image_size)),
                transforms.ToTensor(),
                transforms.Normalize(
                    (0.485, 0.456, 0.406),
                    (0.229, 0.224, 0.225),
                ),
            ]
        )

    def _infer_tile(self, tile):
        tensor = self.transform(data_process.opencv2pil(tile)).unsqueeze(0)
        tensor = tensor.to(self.device)
        with torch.inference_mode():
            head_features = self.model.forward_features(tensor)
            head_masks = []
            for features, anchor_stride, area_limit in zip(
                head_features,
                self.config.anchor_strides,
                self.config.head_area_limits,
            ):
                masks = _similarity_masks(features, anchor_stride)
                head_masks.append(_remove_large_masks(masks, area_limit))
            masks = torch.cat(head_masks, dim=0)
            masks, scores = _select_masks(masks, self.config)
            if len(scores) == 0:
                return masks.cpu(), scores.cpu()
            order = torch.argsort(scores, descending=True)
            masks, scores = _within_tile_nms(
                masks[order],
                scores[order],
                self.config,
            )
            masks = F.interpolate(
                masks.unsqueeze(0),
                size=(self.config.mask_size, self.config.mask_size),
                mode="bicubic",
                align_corners=False,
            )[0]
        return masks.cpu(), scores.cpu()

    def _refine_candidate(self, image, candidate):
        image_height, image_width = image.shape[:2]
        window = candidate.window
        valid_y1 = min(window.y1, image_height)
        valid_x1 = min(window.x1, image_width)
        valid_height = valid_y1 - window.y0
        valid_width = valid_x1 - window.x0
        mask_height, mask_width = candidate.soft_mask.shape
        crop_height = max(
            1,
            min(mask_height, round(valid_height / window.height * mask_height)),
        )
        crop_width = max(
            1,
            min(mask_width, round(valid_width / window.width * mask_width)),
        )
        soft_mask = candidate.soft_mask[:crop_height, :crop_width]
        soft_mask = F.interpolate(
            soft_mask[None, None].float(),
            size=(valid_height, valid_width),
            mode="bicubic",
            align_corners=False,
        )[0, 0]
        soft_mask = soft_mask.clamp(0.0, 1.0).numpy()
        image_crop = image[window.y0:valid_y1, window.x0:valid_x1]
        image_crop_rgb = np.ascontiguousarray(image_crop[:, :, ::-1])
        refined_crop = dense_crf(image_crop_rgb, soft_mask)

        full_mask = np.zeros((image_height, image_width), dtype=bool)
        full_mask[window.y0:valid_y1, window.x0:valid_x1] = refined_crop
        bbox = _mask_bbox(full_mask)
        if bbox is None:
            return None
        return Prediction(
            mask=full_mask,
            score=candidate.score,
            bbox=bbox,
            area=int(full_mask.sum()),
            scale=window.scale,
        )

    def predict(self, image):
        if image is None or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("PGM inference expects one H x W x 3 image")
        candidates = []
        for window in generate_windows(image.shape, self.config):
            tile = _crop_window(image, window)
            masks, scores = self._infer_tile(tile)
            masks, scores = _filter_window_boundary(
                masks,
                scores,
                window,
                image.shape,
                self.config,
            )
            candidates.extend(
                Candidate(mask, float(score), window)
                for mask, score in zip(masks, scores)
            )

        selected = _cross_tile_nms(candidates, image.shape, self.config)
        predictions = []
        for candidate in selected:
            prediction = self._refine_candidate(image, candidate)
            if prediction is not None:
                predictions.append(prediction)
        return predictions
