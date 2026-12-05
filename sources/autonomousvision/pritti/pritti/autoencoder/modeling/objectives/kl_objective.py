from typing import Dict, Tuple

import torch

from pritti.autoencoder.modeling.objectives.abstract_objective import AbstractObjective
from pritti.common.features.latent_feature import Latent
from pritti.common.features.utils.types import FeaturesType, TargetsType


class KLObjective(AbstractObjective):
    """Kullback-Leibler divergence objective for VAEs."""

    def __init__(self, weight: float):
        """
        Initialize KL objective.
        :param weight: scalar for loss weighting (aka. β)
        :param scenario_type_loss_weighting: scenario-type specific loss weights (ignored).
        """
        self._weight = weight

    def compute(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]]:
        """Inherited, see superclass."""

        pred_latent: Latent = predictions["latent"]
        mu, log_var = pred_latent.mu, pred_latent.log_var
        kl_loss = -0.5 * torch.mean(1 + log_var - mu**2 - log_var.exp())

        return {"kl_latent": self._weight * kl_loss}, {"kl_latent": kl_loss}
