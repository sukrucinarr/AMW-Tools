from typing import Dict, Tuple

import torch
import torch.nn.functional as F

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.objectives.abstract_objective import AbstractObjective
from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.common.features.primitive_vector_feature import (
    StatesIndex,
    PrimitiveVectorElement,
)
from pritti.common.features.lvae_matching_feature import LVAEMatchingFeature


class LVAEHungarianObjective(AbstractObjective):
    """Object for hungarian loss (ie. lw + bce) for LVAE model."""

    def __init__(self, key: str, config: LVAEConfig):
        """
        Initialize hungarian loss object.
        :param key: string identifier if sledge vector dataclass
        :param config: config dataclass of LVAE
        """
        self._key = key
        self._config = config

    def compute(
        self,
        predictions: FeaturesType,
        targets: TargetsType,
        matchings: TargetsType,
    ) -> Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]]:
        """Inherited, see superclass."""

        # Retrieve all relevant predictions, targets, matchings
        pred_vector_element: PrimitiveVectorElement = getattr(predictions["primitive_vector"], self._key)
        gt_vector_element: PrimitiveVectorElement = getattr(targets["primitive_vector"], self._key)

        assert pred_vector_element.states.shape[1] == gt_vector_element.states.shape[1]

        matching: LVAEMatchingFeature = matchings[f"{self._key}_matching"]

        # Unpack predictions and targets
        gt_states, gt_mask = gt_vector_element.states, gt_vector_element.mask
        pred_states, pred_logits = pred_vector_element.states, pred_vector_element.mask

        # Arrange predictions and targets according to matching
        indices, permutation_indices = matching.indices, _get_src_permutation_idx(matching.indices)

        pred_states_idx = pred_states[permutation_indices]  # (bs * num_x_queries, 9)
        gt_states_idx = torch.cat([t[i] for t, (_, i) in zip(gt_states, indices)], dim=0)  # (bs * num_x_queries, 9)

        pred_logits_idx = pred_logits[permutation_indices]  # (bs * num_x_queries)
        gt_mask_idx = torch.cat([t[i] for t, (_, i) in zip(gt_mask, indices)], dim=0).float()  # (bs * num_x_queries)

        # L1 center locations loss
        gt_centers = gt_states_idx[:, StatesIndex.POINT]  # (bs * num_x_queries, 3)
        pred_centers = pred_states_idx[:, StatesIndex.POINT]  # (bs * num_x_queries, 3)
        l1_center_loss = F.l1_loss(pred_centers, gt_centers, reduction="none")  # (bs * num_x_queries, 3)
        if self._config.apply_gt_mask:
            l1_center_loss = l1_center_loss.sum(-1) * gt_mask_idx  # (bs * num_x_queries)
        else:
            l1_center_loss = l1_center_loss.sum(-1)  # (bs * num_x_queries)

        # L1 cholesky parameters loss
        gt_cholesky = gt_states_idx[:, StatesIndex.C]  # (bs * num_x_queries, 6)
        pred_cholesky = pred_states_idx[:, StatesIndex.C]  # (bs * num_x_queries, 6)
        l1_cholesky_loss = F.l1_loss(pred_cholesky, gt_cholesky, reduction="none")  # (bs * num_x_queries, 6)
        if self._config.apply_gt_mask:
            l1_cholesky_loss = l1_cholesky_loss.sum(-1) * gt_mask_idx  # (bs * num_x_queries)
        else:
            l1_cholesky_loss = l1_cholesky_loss.sum(-1)  # (bs * num_x_queries)

        bce_weight, l1_center_weight, l1_cholesky_weight = self._config.get_weights()[self._key]["objective"]

        # CE loss
        ce_loss = F.binary_cross_entropy_with_logits(
            pred_logits_idx, gt_mask_idx, reduction="none"
        )  # (bs * num_x_queries)

        # Whether to average by batch size or entity count
        bs = gt_mask.shape[0]
        if self._config.norm_by_count_new:
            num_gt_instances = gt_mask.float().sum(dim=-1)  # (bs,)
            num_gt_instances = num_gt_instances + (num_gt_instances == 0)
            l1_center_loss = (l1_center_loss.view(bs, -1).sum(dim=-1) / num_gt_instances).mean()
            l1_cholesky_loss = (l1_cholesky_loss.view(bs, -1).sum(dim=-1) / num_gt_instances).mean()
            ce_loss = (ce_loss.view(bs, -1).sum(dim=-1) / num_gt_instances).mean()
        elif self._config.norm_by_count:
            num_gt_instances = gt_mask.float().sum()  # across all batch samples
            num_gt_instances = num_gt_instances if num_gt_instances > 0 else num_gt_instances + 1
            l1_center_loss = l1_center_loss.view(bs, -1).sum() / num_gt_instances
            l1_cholesky_loss = l1_cholesky_loss.view(bs, -1).sum() / num_gt_instances
            ce_loss = ce_loss.view(bs, -1).sum() / num_gt_instances
        else:
            l1_center_loss = l1_center_loss.view(bs, -1).mean()
            l1_cholesky_loss = l1_cholesky_loss.view(bs, -1).mean()
            ce_loss = ce_loss.view(bs, -1).mean()

        objectives_dict_weighted = {
            f"l1_center_{self._key}": l1_center_weight * l1_center_loss,
            f"l1_cholesky_{self._key}": l1_cholesky_weight * l1_cholesky_loss,
            f"ce_{self._key}": bce_weight * ce_loss,
        }

        objectives_dict_unweighted = {
            f"l1_center_{self._key}": l1_center_loss,
            f"l1_cholesky_{self._key}": l1_cholesky_loss,
            f"ce_{self._key}": ce_loss,
        }

        return objectives_dict_weighted, objectives_dict_unweighted


def _get_src_permutation_idx(indices) -> Tuple[torch.Tensor, torch.Tensor]:
    """Helper function for permutation of matched indices."""

    # permute predictions following indices
    batch_idx = torch.cat([torch.full_like(src, i) for i, (src, _) in enumerate(indices)])
    src_idx = torch.cat([src for (src, _) in indices])

    return batch_idx, src_idx
