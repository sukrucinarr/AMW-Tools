import torch
import numpy as np

from typing import Dict
from torchmetrics import JaccardIndex

from pritti.common.features.voxel_feature import VoxelGrid, VoxelGridClass


def calculate_binary_iou(predicted_voxel_grid: VoxelGrid, target_voxel_grid: VoxelGrid) -> Dict[str, float]:
    assert target_voxel_grid.data.shape == predicted_voxel_grid.data.shape

    # foreground (all non-zero/empty classes) = 1, background (empty class) = 0
    target_binary = (target_voxel_grid.data != 0).astype(np.int64)
    pred_binary = (predicted_voxel_grid.data != 0).astype(np.int64)

    if np.all(target_binary == 0):  # no foreground classes at all
        return {"iou": float("nan")}

    target_tensor = torch.tensor(target_binary, dtype=torch.int64)
    pred_tensor = torch.tensor(pred_binary, dtype=torch.int64)

    jaccard = JaccardIndex(task="binary")
    iou = float(jaccard(pred_tensor, target_tensor))

    return {"iou": iou}


def calculate_mean_iou(
    predicted_voxel_grid: VoxelGrid, target_voxel_grid: VoxelGrid, ignore_index=None
) -> Dict[str, float]:

    assert target_voxel_grid.data.shape == predicted_voxel_grid.data.shape

    target_tensor = torch.tensor(target_voxel_grid.data, dtype=torch.int64)
    pred_tensor = torch.tensor(predicted_voxel_grid.data, dtype=torch.int64)

    jaccard = JaccardIndex(
        task="multiclass",
        num_classes=len(VoxelGridClass),
        average=None,
        ignore_index=ignore_index,
    )
    iou_class_tensor = jaccard(pred_tensor, target_tensor)

    gt_labels = np.unique(target_voxel_grid.data)

    result: Dict[str, float] = {}
    valid_iou_values = []

    for enum in VoxelGridClass:
        if enum.value == ignore_index:
            result[f"{enum.name.lower()}_iou"] = float("nan")
            continue

        if enum.value in gt_labels:
            iou_val = float(iou_class_tensor[enum.value])
            result[f"{enum.name.lower()}_iou"] = iou_val
            valid_iou_values.append(iou_val)
        else:
            result[f"{enum.name.lower()}_iou"] = float("nan")  # Label not present in GT

    result["mean_iou"] = float(np.mean(valid_iou_values)) if valid_iou_values else float("nan")

    return result
