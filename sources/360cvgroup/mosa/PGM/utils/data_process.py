"""Image operations used by the original PGM data pipeline."""

import os
import random

import cv2
import numpy as np
import torch
from PIL import Image


INTERPOLATION = {
    0: cv2.INTER_NEAREST,
    1: cv2.INTER_LINEAR,
    2: cv2.INTER_CUBIC,
    3: cv2.INTER_AREA,
    4: cv2.INTER_LANCZOS4,
}


def seed_everything(seed):
    random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def resize_cv2(image, shape, order=0):
    return cv2.resize(image, tuple(shape), interpolation=INTERPOLATION[order])


def opencv2pil(image):
    return Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))


def img_copy(target, source, start_point):
    target_size = target.shape
    source_size = source.shape
    target_start = [int(round(value)) for value in start_point]
    target_end = [target_start[i] + source_size[i] for i in range(2)]
    source_start = [0, 0]
    source_end = list(source_size)
    for axis in range(2):
        if target_start[axis] < 0:
            source_start[axis] -= target_start[axis]
            target_start[axis] = 0
        if target_end[axis] > target_size[axis]:
            source_end[axis] -= target_end[axis] - target_size[axis]
            target_end[axis] = target_size[axis]
        if (
            source_end[axis] <= source_start[axis]
            or target_end[axis] <= target_start[axis]
        ):
            return
    target[
        target_start[0] : target_end[0],
        target_start[1] : target_end[1],
    ] = source[
        source_start[0] : source_end[0],
        source_start[1] : source_end[1],
    ]


def img_crop(
    image,
    start_point=None,
    end_point=None,
    bbox_2d=None,
    pad_value=0,
):
    if bbox_2d is not None:
        start_point = [bbox_2d[0], bbox_2d[1]]
        end_point = [bbox_2d[2], bbox_2d[3]]
    if start_point is None or end_point is None:
        raise ValueError("img_crop requires start/end points or bbox_2d")
    start_point = [int(round(value)) for value in start_point]
    end_point = [int(round(value)) for value in end_point]
    patch_size = (
        end_point[0] - start_point[0],
        end_point[1] - start_point[1],
    )
    if image.ndim == 3:
        patch = np.full((*patch_size, image.shape[2]), pad_value, dtype=image.dtype)
    else:
        patch = np.full(patch_size, pad_value, dtype=image.dtype)

    source_start = list(start_point)
    source_end = list(end_point)
    target_start = [0, 0]
    target_end = list(patch_size)
    for axis in range(2):
        if source_start[axis] < 0:
            target_start[axis] -= source_start[axis]
            source_start[axis] = 0
        if source_end[axis] > image.shape[axis]:
            target_end[axis] -= source_end[axis] - image.shape[axis]
            source_end[axis] = image.shape[axis]
        if (
            source_end[axis] <= source_start[axis]
            or target_end[axis] <= target_start[axis]
        ):
            return patch
    patch[
        target_start[0] : target_end[0],
        target_start[1] : target_end[1],
    ] = image[
        source_start[0] : source_end[0],
        source_start[1] : source_end[1],
    ]
    return patch
