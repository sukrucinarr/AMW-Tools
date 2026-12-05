import os
import torch
import logging
import diffusers
import accelerate
import torch.nn as nn

from shutil import rmtree
from pathlib import Path
from omegaconf import DictConfig
from datasets import load_dataset
from hydra.utils import instantiate
from diffusers import DiTTransformer2DModel
from pritti.diffusion.modeling.ldm_pipeline import LDMPipeline
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_torch_module_wrapper,
)
from pritti.script.builders.utils.utils_type import validate_type
from pritti.autoencoder.modeling.models.lvae.lvae_wrapper import LVAEDecoderWrapper

logger = logging.getLogger(__name__)


def build_accelerator(cfg: DictConfig) -> accelerate.Accelerator:
    """
    Build accelerator from config file.
    :param cfg: Omegaconf dictionary
    :return: accelerator
    """
    kwargs_handlers = []
    logger.info("Building Accelerator...")
    accelerator: accelerate.Accelerator = instantiate(config=cfg.accelerator, kwargs_handlers=kwargs_handlers)
    validate_type(accelerator, accelerate.Accelerator)
    logger.info("Building Accelerator...DONE!")
    return accelerator


def build_diffusion_model(cfg: DictConfig) -> DiTTransformer2DModel:
    """
    Build diffusion model from config file.
    :param cfg: Omegaconf dictionary
    :return: diffusion model
    """
    logger.info("Building Diffusion Model...")
    diffusion_model: DiTTransformer2DModel = instantiate(cfg.diffusion_model)
    validate_type(diffusion_model, DiTTransformer2DModel)
    logger.info("Building Diffusion Model...DONE!")
    return diffusion_model


def build_noise_scheduler(cfg: DictConfig) -> diffusers.SchedulerMixin:
    """
    Build noise scheduler for diffusion training from config file.
    :param cfg: Omegaconf dictionary
    :return: noise scheduler
    """
    logger.info("Building Noise Scheduler...")
    noise_scheduler: diffusers.SchedulerMixin = instantiate(cfg.noise_scheduler)
    validate_type(noise_scheduler, diffusers.SchedulerMixin)
    logger.info("Building Noise Scheduler...DONE!")
    return noise_scheduler


def build_optimizer(cfg: DictConfig, diffusion_model: nn.Module) -> torch.optim.Optimizer:
    """
    Build torch optimizer from config file.
    :param cfg: Omegaconf dictionary
    :return: torch optimizer
    """
    logger.info("Building Optimizer...")
    optimizer: torch.optim.Optimizer = instantiate(config=cfg.optimizer, params=diffusion_model.parameters())
    validate_type(optimizer, torch.optim.Optimizer)
    logger.info("Building Optimizer...DONE!")
    return optimizer


def build_dataset(cfg: DictConfig) -> torch.utils.data.Dataset:
    """
    Build torch dataset for diffusion training from config file.
    :param cfg: Omegaconf dictionary
    :return: torch dataset
    """

    logger.info("Building Dataset...")
    if cfg.cache.cleanup_diffusion_cache and Path(cfg.cache.diffusion_cache_path).exists():
        logger.info("Deleting existing dataset...")
        rmtree(cfg.cache.diffusion_cache_path)
        logger.info("Deleting existing dataset...DONE!")

    dataset_file_path = Path(os.getenv("PRITTI_DEVKIT_ROOT")) / "pritti/diffusion/dataset/lvae_latent_dataset.py"
    dataset = load_dataset(
        path=str(dataset_file_path),
        data_dir=cfg.cache.latent_cache_path,
        cache_dir=cfg.cache.diffusion_cache_path,
        split="train",
        trust_remote_code=True,
    )

    def transform(examples):
        latents = [torch.as_tensor(latent, dtype=torch.float32) for latent in examples["latent"]]
        labels = examples["label"]
        samples = examples["sample"]
        return {"latents": latents, "labels": labels, "samples": samples}

    dataset.set_transform(transform)
    logger.info("Building Dataset...DONE!")
    return dataset


def build_dataloader(cfg: DictConfig, dataset: torch.utils.data.Dataset) -> torch.utils.data.DataLoader:
    """
    Build torch dataloader for diffusion training from config file.
    :param cfg: Omegaconf dictionary
    :return: torch dataloader
    """

    logger.info("Building Dataloader...")
    dataloader = torch.utils.data.DataLoader(dataset, **cfg.data_loader.params)
    logger.info("Building Dataloader...DONE!")
    return dataloader


def build_lr_scheduler(
    cfg: DictConfig, optimizer: torch.optim.Optimizer, num_training_steps: int
) -> torch.optim.lr_scheduler.LRScheduler:
    """
    Build learning rate scheduler for diffusion training from config file.
    :param cfg: Omegaconf dictionary
    :return: torch learning rate scheduler
    """

    logger.info("Building LR Scheduler...DONE!")
    lr_scheduler = diffusers.optimization.get_scheduler(
        cfg.lr_scheduler.name,
        optimizer=optimizer,
        num_warmup_steps=cfg.lr_scheduler.num_warmup_steps * cfg.accelerator.gradient_accumulation_steps,
        num_training_steps=num_training_steps,
    )
    logger.info("Building LR Scheduler...DONE!")
    return lr_scheduler


def build_decoder(cfg: DictConfig) -> LVAEDecoderWrapper:
    """
    Build decoder from autoencoder for diffusion training from config file.
    :param cfg: Omegaconf dictionary
    :return: decoder as torch module
    """

    logger.info("Building Decoder...DONE!")
    assert cfg.autoencoder_checkpoint is not None, "cfg.autoencoder_checkpoint is not specified!"
    rvae_model = build_autoencoder_model(cfg)
    torch_module_wrapper = build_autoencoder_torch_module_wrapper(cfg, rvae_model)
    decoder = torch_module_wrapper.get_decoder()
    logger.info("Building Decoder...DONE!")

    return decoder


def build_pipeline_from_checkpoint(cfg: DictConfig) -> LDMPipeline:
    """
    Build latent diffusion pipeline from config file.
    :param cfg: Omegaconf dictionary
    :return: latent diffusion pipeline
    """

    logger.info("Building LDMPipeline...")
    assert cfg.diffusion_checkpoint is not None, "cfg.diffusion_checkpoint is not specified!"
    pipeline = LDMPipeline.from_pretrained(cfg.diffusion_checkpoint, use_safetensors=True)
    logger.info(f"Load from checkpoint {cfg.diffusion_checkpoint}...DONE!")
    logger.info("Building LDMPipeline...DONE!")

    return pipeline
