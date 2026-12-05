import torch
import logging
from pathlib import Path
from typing import List, cast

import pytorch_lightning as pl

from pytorch_lightning.strategies import DDPStrategy

from omegaconf import DictConfig
from hydra.utils import instantiate

from pritti.autoencoder.modeling.models.lvae.lvae_model import LVAEModel
from pritti.autoencoder.data_loader.autoencoder_datamodule import AutoencoderDataModule
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.autoencoder.modeling.autoencoder_torch_module_wrapper import (
    AutoencoderTorchModuleWrapper,
)
from pritti.script.builders.augmentation_builder import build_augmentations
from pritti.script.builders.matching_builder import build_matching
from pritti.script.builders.metric_builder import build_objectives, build_metrics
from pritti.script.builders.utils.utils_type import validate_type

logger = logging.getLogger(__name__)


def build_autoencoder_model(cfg: DictConfig) -> LVAEModel:
    model = instantiate(cfg.autoencoder_model)
    return model


def build_autoencoder_torch_module_wrapper(cfg: DictConfig, model: LVAEModel) -> AutoencoderTorchModuleWrapper:
    """
    Builds the autoencoder module.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    :return: Instance of AutoencoderTorchModuleWrapper.
    """
    logger.info("Building AutoencoderTorchModuleWrapper...")
    validate_type(model, AutoencoderTorchModuleWrapper)
    if cfg.autoencoder_checkpoint:
        model = AutoencoderLightningModuleWrapper.load_from_checkpoint(cfg.autoencoder_checkpoint, model=model).model
        logger.info(f"Load from checkpoint {cfg.autoencoder_checkpoint}...DONE!")
    logger.info("Building AutoencoderTorchModuleWrapper...DONE!")

    return model


def build_autoencoder_lightning_datamodule(cfg: DictConfig) -> AutoencoderDataModule:
    """
    Build the autoencoder lightning datamodule for SLEDGE from the config.
    :param cfg: Omegaconf dictionary.
    :return: Instantiated datamodule object.
    """

    # TODO: load feature dynamically from feature builder

    # Create data augmentation
    augmentations = build_augmentations(cfg.data_augmentation) if "data_augmentation" in cfg else None

    # Create custom datamodule (always applies data augmentation for pre-processing)
    datamodule: pl.LightningDataModule = AutoencoderDataModule(
        cache_path=Path(cfg.cache.autoencoder_cache_path),
        dataloader_params=cfg.data_loader.params,
        augmentations=augmentations,
        **cfg.data_loader.datamodule,
    )

    return datamodule


def build_autoencoder_lightning_module(
    cfg: DictConfig, torch_module_wrapper: AutoencoderTorchModuleWrapper
) -> pl.LightningModule:
    """
    Builds the lightning module from the config.
    :param cfg: omegaconf dictionary
    :param torch_module_wrapper: NN model used for training
    :return: built object.
    """
    # Build loss
    objectives = build_objectives(cfg)

    # Build metrics to evaluate the performance of predictions
    metrics = build_metrics(cfg) if "metrics" in cfg else None

    # Build matcher
    matchings = build_matching(cfg.matching) if "matching" in cfg else None

    # Create the complete Module
    model = AutoencoderLightningModuleWrapper(
        model=torch_module_wrapper,
        objectives=objectives,
        metrics=metrics,
        matchings=matchings,
        optimizer=cfg.optimizer,
        lr_scheduler=cfg.lr_scheduler if "lr_scheduler" in cfg else None,
        warm_up_lr_scheduler=(cfg.warm_up_lr_scheduler if "warm_up_lr_scheduler" in cfg else None),
        objective_aggregate_mode=cfg.objective_aggregate_mode,
        log_sync_dist=True if torch.cuda.device_count() > 1 else False,
    )

    return cast(pl.LightningModule, model)


def build_callbacks(cfg: DictConfig) -> List[pl.Callback]:
    """
    Build callbacks based on config.
    :param cfg: Dict config.
    :return List of callbacks.
    """
    logger.info("Building callbacks...")

    instantiated_callbacks = []
    for callback_type in cfg.callbacks.values():
        callback: pl.Callback = instantiate(callback_type)
        validate_type(callback, pl.Callback)
        instantiated_callbacks.append(callback)

    logger.info("Building callbacks...DONE!")

    return instantiated_callbacks


def build_autoencoder_trainer(cfg: DictConfig) -> pl.Trainer:
    """
    Builds the lightning trainer from the config.
    :param cfg: omegaconf dictionary
    :return: built object.
    """
    logger.info("Building Trainer...")
    params = cfg.lightning.trainer.params

    callbacks = build_callbacks(cfg)

    loggers = [
        pl.loggers.TensorBoardLogger(
            save_dir=cfg.output_dir,
            name="",
            log_graph=False,
            version="",
            prefix="",
        ),
    ]

    # TODO: remove this workaround
    # del cfg.lightning.trainer.params.gpus

    trainer = pl.Trainer(
        callbacks=callbacks,
        strategy=DDPStrategy(find_unused_parameters=False),
        logger=loggers,
        **params,
    )
    logger.info("Building Trainer...DONE!")

    return trainer
