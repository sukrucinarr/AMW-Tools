from typing import Dict
import numpy as np
import torch

from skimage.metrics import structural_similarity as ssim
from pritti.common.features.raster_feature import RasterIndex
from pritti.common.features.primitive_vector_feature import get_normalization_dict
from pritti.common.features.indices_feature import Index
from pritti.autoencoder.modeling.metrics.abstract_metric import AbstractMetric
from pritti.common.features.utils.types import FeaturesType, TargetsType


def assert_normalized(arr):
    """
    Assert that the given numpy array is normalized to the range [0, 1].
    If the values are not in the range [0, 1], raise an AssertionError.
    """
    assert np.min(arr) >= 0, f"Array has values below 0. Min value: {np.min(arr)}"
    assert np.max(arr) <= 1, f"Array has values above 1. Max value: {np.max(arr)}"


def replace_nans(arr, value=0):
    return np.nan_to_num(arr, nan=value)


def calculate_dice_coefficient(pred_masks, gt_masks, smooth=1e-6):
    pred_masks = pred_masks.astype(float)
    gt_masks = gt_masks.astype(float)

    assert pred_masks.shape == gt_masks.shape, "Predicted and ground truth masks shapes must match."

    dice_coefficient_values = []

    for class_idx in range(pred_masks.shape[-1]):
        pred_mask = pred_masks[:, :, class_idx]
        gt_mask = gt_masks[:, :, class_idx]

        intersection = (pred_mask * gt_mask).sum()
        union = pred_mask.sum() + gt_mask.sum() - intersection

        dice = (2.0 * intersection) / (union + intersection + smooth)
        dice_coefficient_values.append(dice)

    # Mean across all classes
    return np.mean(dice_coefficient_values)


def calculate_iou(pred_masks, gt_masks, smooth=1e-6):
    pred_masks = pred_masks.astype(float)
    gt_masks = gt_masks.astype(float)

    assert pred_masks.shape == gt_masks.shape, "Predicted and ground truth masks shapes must match."

    iou_values = []

    for class_idx in range(pred_masks.shape[-1]):
        pred_mask = pred_masks[:, :, class_idx]
        gt_mask = gt_masks[:, :, class_idx]

        intersection = (pred_mask * gt_mask).sum()
        union = pred_mask.sum() + gt_mask.sum() - intersection

        iou = intersection / (union + smooth)
        iou_values.append(iou)

    # Mean iou across all classes
    return np.mean(iou_values)


def calculate_precision(pred_masks, gt_masks, smooth=1e-6):
    pred_masks = pred_masks.astype(float)
    gt_masks = gt_masks.astype(float)

    assert pred_masks.shape == gt_masks.shape, "Predicted and ground truth masks shapes must match."

    precision_values = []

    for class_idx in range(pred_masks.shape[-1]):
        pred_mask = pred_masks[:, :, class_idx]
        gt_mask = gt_masks[:, :, class_idx]

        true_positive = (pred_mask * gt_mask).sum()
        predicted_positive = pred_mask.sum()

        precision = true_positive / (predicted_positive + smooth)
        precision_values.append(precision)

    # Mean precision across all classes
    return np.mean(precision_values)


def calculate_recall(pred_masks, gt_masks, smooth=1e-6):
    pred_masks = pred_masks.astype(float)
    gt_masks = gt_masks.astype(float)

    assert pred_masks.shape == gt_masks.shape, "Predicted and ground truth masks shapes must match."

    recall_values = []

    for class_idx in range(pred_masks.shape[-1]):
        pred_mask = pred_masks[:, :, class_idx]
        gt_mask = gt_masks[:, :, class_idx]

        true_positive = (pred_mask * gt_mask).sum()
        actual_positive = gt_mask.sum()

        recall = true_positive / (actual_positive + smooth)
        recall_values.append(recall)

    # Mean recall across all classes
    return np.mean(recall_values)


def calculate_ssim(pred_height_maps, gt_height_maps):

    assert pred_height_maps.shape == gt_height_maps.shape, "Predicted and ground truth height maps shapes must match."

    ssim_values = []
    NORMALIZATION_DICT = get_normalization_dict()

    for class_idx in range(pred_height_maps.shape[-1]):
        pred_height_map = pred_height_maps[:, :, class_idx]
        gt_height_map = gt_height_maps[:, :, class_idx]

        class_name = RasterIndex.get_name(id=class_idx)
        min_limit = NORMALIZATION_DICT[class_name]["z_min"]
        max_limit = NORMALIZATION_DICT[class_name]["z_max"]

        pred_height_map = (pred_height_map - min_limit) / (max_limit - min_limit)
        gt_height_map = (gt_height_map - min_limit) / (max_limit - min_limit)

        assert_normalized(pred_height_map)
        assert_normalized(gt_height_map)

        ssim_value = ssim(
            gt_height_map,
            pred_height_map,
            multichannel=False,
            gaussian_weights=True,
            sigma=1.5,
            use_sample_covariance=False,
            data_range=1.0,
        )
        ssim_values.append(ssim_value)

    # Mean ssim across all classes
    return np.mean(ssim_values)


def calculate_mae(pred, target):
    pred = pred.astype(float)
    target = target.astype(float)
    mae = np.abs(pred - target).mean()
    return mae


def calculate_mse(pred, target):
    pred = pred.astype(float)
    target = target.astype(float)
    mse = ((pred - target) ** 2).mean()
    return mse


def calculate_masked_mse(pred_height_maps, gt_height_maps, gt_masks):
    valid_mask = gt_masks == 0

    # Compute squared difference only in valid regions
    squared_error = (pred_height_maps - gt_height_maps) ** 2
    masked_squared_error = squared_error[valid_mask]  # (N_valid_pixels, )

    # Compute mean over valid pixels
    mse = masked_squared_error.mean()

    return mse


class RasterMetrics(AbstractMetric):
    def __init__(self):
        """
        Initializes the class
        """
        pass

    def compute(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Dict[str, torch.Tensor]:
        """Inherited, see superclass."""

        indices: Index = targets["index"]
        gt_rasters = targets["raster"]
        pred_rasters = predictions["raster"]

        # Initialize lists to store metrics for each batch sample
        precision_values = []
        recall_values = []
        iou_values = []
        dice_values = []
        mae_values = []
        mse_values = []
        ssim_values = []
        masked_mse_values = []

        for gt_raster, pred_raster, index in zip(
            gt_rasters.clone().unpack(),
            pred_rasters.clone().unpack(),
            indices.clone().unpack(),
        ):

            # GT Raster
            gt_raster = gt_raster.torch_to_numpy(apply_sigmoid=False)
            gt_raster = gt_raster.denormalize(
                denormalize_minmax=True
            )  # denormalized values in occupied regions & NaN in empty
            gt_raster_combined = gt_raster.combine_elements()
            gt_height_maps = gt_raster_combined.data  # (256, 256, 5)
            gt_masks = gt_raster_combined.mask  # (256, 256, 5)

            # PRED Raster
            pred_raster = pred_raster.torch_to_numpy(apply_sigmoid=True)
            pred_raster = pred_raster.denormalize(
                denormalize_minmax=True
            )  # denormalized values in occupied regions & NaN in empty
            pred_raster_combined = pred_raster.combine_elements()
            pred_height_maps = pred_raster_combined.data  # (256, 256, 5)
            pred_masks = pred_raster_combined.mask  # (256, 256, 5)

            # Mask-related metrics
            precision = calculate_precision(pred_masks, gt_masks)
            recall = calculate_recall(pred_masks, gt_masks)
            iou = calculate_iou(pred_masks, gt_masks)
            dice = calculate_dice_coefficient(pred_masks, gt_masks)
            mae = calculate_mae(pred_masks, gt_masks)
            mse = calculate_mse(pred_masks, gt_masks)

            # Height-maps related metrics
            pred_height_maps = replace_nans(pred_height_maps, value=0)
            gt_height_maps = replace_nans(gt_height_maps, value=0)
            ssim = calculate_ssim(pred_height_maps, gt_height_maps)
            masked_mse = calculate_masked_mse(pred_height_maps, gt_height_maps, gt_masks)

            precision_values.append(precision)
            recall_values.append(recall)
            iou_values.append(iou)
            dice_values.append(dice)
            mae_values.append(mae)
            mse_values.append(mse)
            ssim_values.append(ssim)
            masked_mse_values.append(masked_mse)

        # Aggregate metrics across all samples in the batch
        mean_metrics = {
            "precision": np.mean(precision_values),
            "recall": np.mean(recall_values),
            "iou": np.mean(iou_values),
            "dice": np.mean(dice_values),
            "mae": np.mean(mae_values),
            "mse": np.mean(mse_values),
            "ssim": np.mean(ssim_values),
            "masked_mse": np.mean(masked_mse_values),
        }

        return mean_metrics
