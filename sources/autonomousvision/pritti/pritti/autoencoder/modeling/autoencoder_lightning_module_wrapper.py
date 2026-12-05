import logging
from typing import Any, Dict, List, Optional, Tuple, Union
from hydra.utils import instantiate
from omegaconf import DictConfig
from collections import defaultdict

import torch
import subprocess
from torch.optim import Optimizer
from torch.optim.lr_scheduler import OneCycleLR, _LRScheduler
import pytorch_lightning as pl
from pytorch_lightning.utilities import rank_zero_only

from pritti.autoencoder.modeling.autoencoder_torch_module_wrapper import (
    AutoencoderTorchModuleWrapper,
)
from pritti.autoencoder.modeling.matching.abstract_matching import AbstractMatching
from pritti.autoencoder.modeling.metrics.abstract_metric import AbstractMetric
from pritti.autoencoder.modeling.objectives.abstract_objective import AbstractObjective
from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.script.builders.utils.utils_type import is_target_type

logger = logging.getLogger(__name__)


def aggregate_objectives(
    objectives: Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]], agg_mode: str
) -> Tuple[torch.Tensor, torch.Tensor]:
    """
    Aggregates all computed objectives in a single scalar loss tensor used for backpropagation.

    :param objectives: dictionary of objective names and values
    :param agg_mode: how to aggregate multiple objectives. [mean, sum, max]
    :return: scalar loss tensor
    """
    objectives_weighted, objectives_unweighted = objectives
    if agg_mode == "mean":
        return (
            torch.stack(list(objectives_weighted.values())).mean(),
            torch.stack(list(objectives_unweighted.values())).mean(),
        )
    elif agg_mode == "sum":
        return (
            torch.stack(list(objectives_weighted.values())).sum(),
            torch.stack(list(objectives_unweighted.values())).sum(),
        )
    elif agg_mode == "max":
        return (
            torch.stack(list(objectives_weighted.values())).max(),
            torch.stack(list(objectives_unweighted.values())).max(),
        )
    else:
        raise ValueError("agg_mode should be one of 'mean', 'sum', and 'max'.")


class AutoencoderLightningModuleWrapper(pl.LightningModule):
    """
    Custom lightning module that wraps the training/validation/testing procedure and handles the objective/metric computation.
    """

    def __init__(
        self,
        model: AutoencoderTorchModuleWrapper,
        objectives: List[AbstractObjective],
        metrics: Optional[List[AbstractMetric]],
        matchings: Optional[List[AbstractMatching]],
        optimizer: Optional[DictConfig] = None,
        lr_scheduler: Optional[DictConfig] = None,
        warm_up_lr_scheduler: Optional[DictConfig] = None,
        objective_aggregate_mode: str = "sum",
        log_sync_dist: bool = False,
        log_objectives: bool = True,
    ) -> None:
        """
        Initialize lightning autoencoder wrapper.
        :param model: autoencoder torch module wrapper.
        :param objectives: list of autoencoder objectives computed at each step
        :param metrics: optional list of metrics to track
        :param matchings: optional list of matching objects (e.g. for hungarian objectives)
        :param optimizer: config for instantiating optimizer. Can be 'None' for older models
        :param lr_scheduler: config for instantiating lr_scheduler. Can be 'None' for older models and when an lr_scheduler is not being used.
        :param warm_up_lr_scheduler: _description_, defaults to None
        :param objective_aggregate_mode: how should different objectives be combined, can be 'sum', 'mean', and 'max'.
        """
        super().__init__()
        self.save_hyperparameters(ignore=["model"])

        self.model = model
        self.objectives = objectives
        self.metrics = metrics
        self.matchings = matchings
        self.optimizer = optimizer
        self.lr_scheduler = lr_scheduler
        self.warm_up_lr_scheduler = warm_up_lr_scheduler
        self.objective_aggregate_mode = objective_aggregate_mode
        self.log_sync_dist = log_sync_dist
        self.log_objectives = log_objectives

    def _step(self, batch: Tuple[FeaturesType, TargetsType], prefix: str) -> Dict[str, torch.Tensor]:
        """
        Propagates the model forward and backwards and computes/logs losses and metrics.

        This is called either during training, validation or testing stage.

        :param batch: input batch consisting of features and targets
        :param prefix: prefix prepended at each artifact's name during logging
        :return: model's scalar loss
        """
        # if prefix == "train":
        # subprocess.run(["nvidia-smi"])

        features, targets = batch

        predictions = self.forward(features)
        matchings = self._compute_matchings(predictions, targets)
        metrics = (
            self._compute_metrics(predictions, targets, matchings) if prefix == "val" else {}
        )  # Compute metrics only for "val"

        objectives = self._compute_objectives(predictions, targets, matchings)
        objectives_weighted, objectives_unweighted = objectives

        # Weighted objectives per category (ground, non-ground, kl)
        objectives_weighted_ground = {
            k: v for k, v in objectives_weighted.items() if k in ["ground_height", "ground_mask"]
        }
        objectives_weighted_kl = {k: v for k, v in objectives_weighted.items() if k == "kl_latent"}
        objectives_weighted_non_ground = {
            k: v for k, v in objectives_weighted.items() if k not in ["ground_height", "ground_mask", "kl_latent"]
        }

        # Unweighted objectives per category (ground, non-ground, kl)
        objectives_unweighted_ground = {
            k: v for k, v in objectives_unweighted.items() if k in ["ground_height", "ground_mask"]
        }
        objectives_unweighted_kl = {k: v for k, v in objectives_unweighted.items() if k == "kl_latent"}
        objectives_unweighted_non_ground = {
            k: v for k, v in objectives_unweighted.items() if k not in ["ground_height", "ground_mask", "kl_latent"]
        }

        # Aggregate objectives per category
        loss_weighted, loss_unweighted = aggregate_objectives(
            (objectives_weighted, objectives_unweighted),
            agg_mode=self.objective_aggregate_mode,
        )
        loss_weighted_ground, loss_unweighted_ground = aggregate_objectives(
            (objectives_weighted_ground, objectives_unweighted_ground),
            agg_mode=self.objective_aggregate_mode,
        )
        loss_weighted_non_ground, loss_unweighted_non_ground = aggregate_objectives(
            (objectives_weighted_non_ground, objectives_unweighted_non_ground),
            agg_mode=self.objective_aggregate_mode,
        )
        loss_weighted_kl, loss_unweighted_kl = aggregate_objectives(
            (objectives_weighted_kl, objectives_unweighted_kl),
            agg_mode=self.objective_aggregate_mode,
        )

        loss_dict = {
            "loss": loss_weighted,
            "loss_weighted": loss_weighted,
            "loss_unweighted": loss_unweighted,
            "ground_weighted": loss_weighted_ground,
            "ground_unweighted": loss_unweighted_ground,
            "non_ground_weighted": loss_weighted_non_ground,
            "non_ground_unweighted": loss_unweighted_non_ground,
            "kl_weighted": loss_weighted_kl,
            "kl_unweighted": loss_unweighted_kl,
        }

        self._log_step(loss_dict, objectives, metrics, prefix)

        return loss_dict

    def _compute_objectives(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]]:
        """
        Computes a set of learning objectives used for supervision given the model's predictions and targets.

        :param predictions: dictionary of predicted dataclasses.
        :param targets: dictionary of target dataclasses.
        :param matchings: dictionary of prediction-target matching.
        :param scenarios: list of scenario types (for adaptive weighting)
        :return: dictionary of objective names and values
        """
        objectives_dict_weighted, objectives_dict_unweighted = {}, {}
        for objective in self.objectives:
            objectives_weighted, objectives_unweighted = objective.compute(predictions, targets, matchings)
            objectives_dict_weighted.update(objectives_weighted)
            objectives_dict_unweighted.update(objectives_unweighted)
        return objectives_dict_weighted, objectives_dict_unweighted

    def _compute_metrics(
        self, predictions: FeaturesType, targets: TargetsType, matchings: TargetsType
    ) -> Dict[str, torch.Tensor]:
        """
        Computes a set of metrics used for logging.

        :param predictions: dictionary of predicted dataclasses.
        :param targets: dictionary of target dataclasses.
        :param matchings: dictionary of prediction-target matching.
        :param scenarios: list of scenario types (for adaptive weighting)
        :return: dictionary of metrics names and values
        """
        metrics_dict: Dict[str, torch.Tensor] = {}
        if self.metrics:
            for metric in self.metrics:
                metrics_dict.update(metric.compute(predictions, targets, matchings))
        return metrics_dict

    def _compute_matchings(self, predictions: FeaturesType, targets: TargetsType) -> FeaturesType:
        """
        Computes a the matchings (e.g. for hungarian loss) between prediction and targets.

        :param predictions: dictionary of predicted dataclasses.
        :param targets: dictionary of target dataclasses.
        :return: dictionary of matching names and matching dataclasses
        """
        matchings_dict: Dict[str, torch.Tensor] = {}
        if self.matchings:
            for matching in self.matchings:
                matchings_dict.update(matching.compute(predictions, targets))
        return matchings_dict

    def _log_step(
        self,
        loss_dict: Dict[str, torch.Tensor],
        objectives: Tuple[Dict[str, torch.Tensor], Dict[str, torch.Tensor]],
        metrics: Dict[str, torch.Tensor],
        prefix: str,
        loss_name: str = "loss",
    ) -> None:
        """
        Logs the artifacts from a training/validation/test step.

        :param loss: scalar loss value
        :type objectives: [type]
        :param metrics: dictionary of metrics names and values
        :param prefix: prefix prepended at each artifact's name
        :param loss_name: name given to the loss for logging
        """
        if prefix == "train":
            self.log(f"loss/{prefix}_{loss_name}_weighted", loss_dict["loss"])
            self.log(f"loss/{prefix}_{loss_name}_unweighted", loss_dict["loss_unweighted"])
        else:
            self.log(
                f"loss/{prefix}_{loss_name}_weighted",
                loss_dict["loss"],
                sync_dist=self.log_sync_dist,
            )
            self.log(
                f"loss/{prefix}_{loss_name}_unweighted",
                loss_dict["loss_unweighted"],
                sync_dist=self.log_sync_dist,
            )

        loss_weighted = {k: v for k, v in loss_dict.items() if "weighted" in k and "unweighted" not in k}
        loss_unweighted = {k: v for k, v in loss_dict.items() if "unweighted" in k}
        self.logger.experiment.add_scalars(
            f"loss/{prefix}_losses_weighted",
            loss_weighted,
            global_step=self.global_step,
        )

        self.logger.experiment.add_scalars(
            f"loss/{prefix}_losses_unweighted",
            loss_unweighted,
            global_step=self.global_step,
        )

        objectives_weighted, objectives_unweighted = objectives

        grouped_data_weighted = defaultdict(dict)
        grouped_data_unweighted = defaultdict(dict)

        for objectives, grouped_data, skip_key in [
            (objectives_weighted, grouped_data_weighted, "kl_latent"),
            (objectives_unweighted, grouped_data_unweighted, "kl_latent"),
        ]:
            for key, value in objectives.items():
                if skip_key in key:
                    continue

                parts = key.split("_")
                if "ground" in parts:
                    category = parts[0]
                    objective = parts[1]
                elif parts[0] == "ce":
                    objective = parts[0]
                    category = "_".join(parts[1:]) if grouped_data is grouped_data_weighted else "_".join(parts[1:-1])
                else:
                    objective = "_".join(parts[:2])
                    category = "_".join(parts[2:]) if grouped_data is grouped_data_weighted else "_".join(parts[2:-1])

                grouped_data[category][objective] = value

        grouped_data_weighted = dict(grouped_data_weighted)
        grouped_data_unweighted = dict(grouped_data_unweighted)

        @rank_zero_only
        def log_objectives(weighted_objectives, element_type, unweighted_objectives=None):

            assert rank_zero_only.rank == 0, "experiment tried to log from global_rank != 0"

            self.logger.experiment.add_scalars(
                f"objectives/{prefix}_weighted_{element_type}",
                weighted_objectives,
                global_step=self.global_step,
            )

            if unweighted_objectives is not None:
                self.logger.experiment.add_scalars(
                    f"objectives/{prefix}_unweighted_{element_type}",
                    unweighted_objectives,
                    global_step=self.global_step,
                )

        # Call the function to log
        if self.log_objectives:

            # Ground objectives
            log_objectives(grouped_data_weighted["ground"], "ground")

            # High queries count
            log_objectives(grouped_data_weighted["vegetation_cuboid"], "vegetation_cuboid")
            log_objectives(grouped_data_weighted["vegetation_ellipsoid"], "vegetation_ellipsoid")
            log_objectives(grouped_data_weighted["construction_small"], "construction_small")

            # Medium queries count
            log_objectives(grouped_data_weighted["vehicle_small"], "vehicle_small")
            log_objectives(grouped_data_weighted["construction_big"], "construction_big")
            log_objectives(grouped_data_weighted["pole"], "pole")
            log_objectives(grouped_data_weighted["traffic_control"], "traffic_control")
            log_objectives(grouped_data_weighted["object"], "object")

            # Low queries count
            log_objectives(grouped_data_weighted["human"], "human")
            log_objectives(grouped_data_weighted["vehicle_big"], "vehicle_big")
            log_objectives(grouped_data_weighted["two_wheelers"], "two_wheelers")

        if self.metrics:
            for key, value in metrics.items():
                if prefix == "train":
                    self.log(f"metrics/{prefix}_{key}", value)
                else:
                    self.log(f"metrics/{prefix}_{key}", value, sync_dist=self.log_sync_dist)

    def training_step(self, batch: Tuple[FeaturesType, TargetsType], batch_idx: int) -> Dict[str, torch.Tensor]:
        """
        Step called for each batch example during training.

        :param batch: example batch
        :param batch_idx: batch's index (unused)
        :return: model's loss tensor
        """
        return self._step(batch, "train")

    def validation_step(self, batch: Tuple[FeaturesType, TargetsType], batch_idx: int) -> Dict[str, torch.Tensor]:
        """
        Step called for each batch example during validation.

        :param batch: example batch
        :param batch_idx: batch's index (unused)
        :return: model's loss tensor
        """
        return self._step(batch, "val")

    def test_step(self, batch: Tuple[FeaturesType, TargetsType], batch_idx: int) -> Dict[str, torch.Tensor]:
        """
        Step called for each batch example during testing.

        :param batch: example batch
        :param batch_idx: batch's index (unused)
        :return: model's loss tensor
        """
        return self._step(batch, "test")

    def forward(self, features: FeaturesType) -> TargetsType:
        """
        Propagates a batch of features through the model.

        :param features: features batch
        :return: model's predictions
        """
        return self.model(features)

    def configure_optimizers(
        self,
    ) -> Union[Optimizer, Dict[str, Union[Optimizer, _LRScheduler]]]:
        """
        Configures the optimizers and learning schedules for the training.

        :return: optimizer or dictionary of optimizers and schedules
        """
        if self.optimizer is None:
            raise RuntimeError("To train, optimizer must not be None.")

        # Get optimizer
        optimizer: Optimizer = instantiate(
            config=self.optimizer,
            params=self.parameters(),
            lr=self.optimizer.lr,  # Use lr found from lr finder; otherwise use optimizer config
        )
        # Log the optimizer used
        logger.info(f"Using optimizer: {self.optimizer._target_}")

        # Get lr_scheduler
        lr_scheduler_params: Dict[str, Union[_LRScheduler, str, int]] = build_lr_scheduler(
            optimizer=optimizer,
            lr=self.optimizer.lr,
            lr_scheduler_cfg=self.lr_scheduler,
        )

        optimizer_dict: Dict[str, Any] = {}
        optimizer_dict["optimizer"] = optimizer
        if lr_scheduler_params:
            logger.info(f"Using lr_schedulers {lr_scheduler_params}")
            optimizer_dict["lr_scheduler"] = lr_scheduler_params

        return optimizer_dict if "lr_scheduler" in optimizer_dict else optimizer_dict["optimizer"]


def build_lr_scheduler(optimizer: Optimizer, lr: float, lr_scheduler_cfg: Optional[DictConfig]) -> _LRScheduler:
    """
    :param optimizer: Optimizer object
    :param lr: Initial learning rate to be used. If using OneCycleLR, this will be the max learning rate to be used instead.
    :param lr_scheduler: DictConfig for actual scheduler
    :return: aggregate lr_scheduler
    """
    lr_scheduler_params: Dict[str, Any] = {}

    # Instatiate a learning rate scheduler if it is provided
    if lr_scheduler_cfg is not None:  # instantiate lr_scheduler according to cfg provided
        lr_scheduler_params = _instantiate_main_lr_scheduler(
            optimizer=optimizer, lr_scheduler_cfg=lr_scheduler_cfg, lr=lr
        )
        # Log the learning rate scheduler used
        logger.info(f"Using lr_scheduler provided: {lr_scheduler_cfg._target_}")

    # No lr_scheduler provided
    else:
        logger.info("Not using any lr_schedulers.")

    return lr_scheduler_params


def _instantiate_main_lr_scheduler(optimizer: Optimizer, lr_scheduler_cfg: DictConfig, lr: float) -> Dict[str, Any]:
    """
    Instantiates the main learning rate scheduler to be used during training.
    :param optimizer: Optimizer used for training.
    :param lr_scheduler_cfg: Learning rate scheduler config
    :param lr: Learning rate to be used. If using OneCycleLR, then this is the maximum learning rate to be reached during training.
    :return: Learning rate scheduler and associated parameters
    """
    lr_scheduler_params: Dict[str, Any] = {}

    if is_target_type(lr_scheduler_cfg, OneCycleLR):
        # Ensure the initial learning rate used by the LR scheduler is correct by adjusting max_lr
        # This only has to be done for OneCycleLR which overrides the lr in the optimizer provided with max_lr/div_factor
        lr_scheduler_cfg.max_lr = lr

        # ensure lr_scheduler.step() is considered every step, ie every batch (default is every epoch)
        lr_scheduler_params["interval"] = "step"
        lr_scheduler_params["frequency"] = 1

    lr_scheduler: _LRScheduler = instantiate(
        config=lr_scheduler_cfg,
        optimizer=optimizer,
    )
    lr_scheduler_params["scheduler"] = lr_scheduler

    return lr_scheduler_params
