from typing import Dict, Tuple

import torch
import torch.nn.functional as F

from pritti.common.features.raster_feature import Raster
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.objectives.abstract_objective import AbstractObjective
from pritti.common.features.utils.types import FeaturesType, TargetsType


class GroundObjective(AbstractObjective):

    def __init__(self, config: LVAEConfig):
        self._config = config

    def compute(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]]:
        """Inherited, see superclass."""

        pred_raster: Raster = predictions["raster"]
        pred_raster_combined = pred_raster.combine_elements()
        pred_height_maps = pred_raster_combined.data
        pred_logits = pred_raster_combined.mask

        gt_raster: Raster = targets["raster"]
        gt_raster_combined = gt_raster.combine_elements()
        gt_height_maps = gt_raster_combined.data
        gt_masks = gt_raster_combined.mask.float()

        # Height maps reconstruction loss
        valid_mask = gt_masks == 0
        if self._config.reconstruction_loss == "mse":
            height_loss = F.mse_loss(pred_height_maps, gt_height_maps, reduction="none")
        elif self._config.reconstruction_loss == "l1":
            height_loss = F.l1_loss(pred_height_maps, gt_height_maps, reduction="none")
        else:
            raise NotImplementedError(f"reconstruction_loss {self._config.reconstruction_loss} not implemented")
        height_loss = torch.mean(height_loss[valid_mask])

        # Masks reconstruction loss
        mask_loss = F.binary_cross_entropy_with_logits(pred_logits, gt_masks, reduction="mean")

        objectives_dict_weighted = {
            "ground_height": self._config.lambda_height * height_loss,
            "ground_mask": self._config.lambda_mask * mask_loss,
        }

        objectives_dict_unweighted = {
            "ground_height": height_loss,
            "ground_mask": mask_loss,
        }

        return objectives_dict_weighted, objectives_dict_unweighted
