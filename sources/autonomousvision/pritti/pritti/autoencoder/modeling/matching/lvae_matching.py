import torch
from scipy.optimize import linear_sum_assignment
from typing import Tuple

from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.autoencoder.modeling.matching.abstract_matching import AbstractMatching
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.lvae_matching_feature import LVAEMatchingFeature
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVectorElement,
    StatesIndex,
)


class LVAEHungarianMatching(AbstractMatching):
    """Object for hungarian matching of LVAE model"""

    def __init__(self, key: str, config: LVAEConfig):
        """
        Initialize matching object of LVAE
        :param key: string identifier if sledge vector dataclass
        :param config: config dataclass of LVAE
        """

        self._key = key
        self._config = config

    @torch.no_grad()
    def compute(self, predictions: FeaturesType, targets: TargetsType) -> TargetsType:
        """Inherited from superclass."""

        pred_vector_element: PrimitiveVectorElement = getattr(predictions["primitive_vector"], self._key)
        gt_vector_element: PrimitiveVectorElement = getattr(targets["primitive_vector"], self._key)

        assert pred_vector_element.states.shape[1] == gt_vector_element.states.shape[1]

        gt_states, gt_mask = gt_vector_element.states, gt_vector_element.mask
        pred_states, pred_logits = pred_vector_element.states, pred_vector_element.mask

        ce_cost = _get_ce_cost(gt_mask, pred_logits)

        l1_center_cost, l1_cholesky_cost = _get_l1_cost(gt_states, pred_states, gt_mask)

        bce_weight, l1_center_weight, l1_cholesky_weight = (
            self._config.bce_weight_matching,
            self._config.l1_center_weight_matching,
            self._config.l1_cholesky_weight_matching,
        )

        cost = bce_weight * ce_cost + l1_center_weight * l1_center_cost + l1_cholesky_weight * l1_cholesky_cost
        cost = cost.cpu()  # (bs, num_x_queries, num_x_queries)

        indices = [linear_sum_assignment(c) for i, c in enumerate(cost)]
        matching = [
            (
                torch.as_tensor(i, dtype=torch.int64),
                torch.as_tensor(j, dtype=torch.int64),
            )
            for i, j in indices
        ]

        return {f"{self._key}_matching": LVAEMatchingFeature(matching)}


@torch.no_grad()
def _get_ce_cost(gt_mask: torch.Tensor, pred_logits: torch.Tensor) -> torch.Tensor:
    """
    Calculated cross-entropy matching cost based on numerically stable PyTorch version, see:
    https://github.com/pytorch/pytorch/blob/c64e006fc399d528bb812ae589789d0365f3daf4/aten/src/ATen/native/Loss.cpp#L214
    :param gt_mask: ground-truth binary existence labels, shape: (batch, num_gt)
    :param pred_logits: predicted (normalized) logits of existence, shape: (batch, num_pred)
    :return: cross-entropy cost tensor of shape (batch, num_pred, num_gt)
    """

    gt_mask_expanded = gt_mask[:, :, None].detach().float()  # (b, ng, 1)
    pred_logits_expanded = pred_logits[:, None, :].detach()  # (b, 1, np)

    max_val = torch.relu(-pred_logits_expanded)
    helper_term = max_val + torch.log(torch.exp(-max_val) + torch.exp(-pred_logits_expanded - max_val))
    ce_cost = (1 - gt_mask_expanded) * pred_logits_expanded + helper_term  # (b, ng, np)
    ce_cost = ce_cost.permute(0, 2, 1)  # (b, np, ng)

    return ce_cost


@torch.no_grad()
def _get_l1_cost(
    gt_states: torch.Tensor, pred_states: torch.Tensor, gt_mask: torch.Tensor
) -> Tuple[torch.Tensor, torch.Tensor]:
    """
    Calculates the L1 matching cost for bounding box state tensors, based on the (x,y,z) position.
    :param gt_states: ground-truth box tensor, shape: (batch, num_gt, state_size)
    :param pred_states: predicted box tensor, shape: (batch, num_pred, state_size)
    :param gt_mask: ground-truth binary existence labels for masking, shape: (batch, num_gt)
    :return: L1 cost tensor of shape (batch, num_pred, num_gt)
    """

    # center locations
    gt_centers_expanded = gt_states[:, :, None, StatesIndex.POINT].detach()  # (b, ng, 1, 3)
    pred_centers_expanded = pred_states[:, None, :, StatesIndex.POINT].detach()  # (b, 1, np, 3)
    l1_center_cost = gt_mask[..., None] * (gt_centers_expanded - pred_centers_expanded).abs().sum(dim=-1)  # (b, ng, np)
    l1_center_cost = l1_center_cost.permute(0, 2, 1)  # (b, np, ng)

    # cholesky parameters
    gt_cholesky_expanded = gt_states[:, :, None, StatesIndex.C].detach()  # (b, ng, 1, 6)
    pred_cholesky_expanded = pred_states[:, None, :, StatesIndex.C].detach()  # (b, 1, np, 6)
    l1_cholesky_cost = gt_mask[..., None] * (gt_cholesky_expanded - pred_cholesky_expanded).abs().sum(
        dim=-1
    )  # (b, ng, np)
    l1_cholesky_cost = l1_cholesky_cost.permute(0, 2, 1)  # (b, np, ng)

    return l1_center_cost, l1_cholesky_cost
