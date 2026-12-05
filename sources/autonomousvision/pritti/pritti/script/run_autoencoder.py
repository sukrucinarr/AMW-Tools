import logging
import torch

torch.multiprocessing.set_sharing_strategy("file_system")

import hydra
import pytorch_lightning as pl
from omegaconf import DictConfig

from pritti.autoencoder.experiments.training import run_autoencoder_training
from pritti.autoencoder.experiments.latent_caching import run_latent_caching
from pritti.autoencoder.experiments.samples_caching import run_samples_caching
from pritti.autoencoder.experiments.voxel_caching import run_voxel_caching
from pritti.autoencoder.experiments.samples_visualization import (
    run_samples_visualization,
)
from pritti.script.builders.folder_builder import build_experiment_folder
from pritti.script.builders.logging_builder import build_logger
from pritti.script.builders.worker_pool_builder import build_worker

logger = logging.getLogger(__name__)

CONFIG_PATH = "config/autoencoder"
CONFIG_NAME = "default_autoencoder"


@hydra.main(config_path=CONFIG_PATH, config_name=CONFIG_NAME)
def main(cfg: DictConfig) -> None:
    """
    Main entrypoint for autoencoder experiments.
    :param cfg: omegaconf dictionary
    """
    # Fix random seed
    pl.seed_everything(cfg.seed, workers=True)

    # Configure logger
    build_logger(cfg)

    # Create output storage folder
    build_experiment_folder(cfg=cfg)

    # Build worker
    worker = (
        build_worker(cfg) if cfg.py_func in ["voxels_caching", "layouts_caching"] else None
    )

    if cfg.py_func == "training":
        run_autoencoder_training(cfg)
    elif cfg.py_func == "latent_caching":
        run_latent_caching(cfg=cfg)
    elif cfg.py_func == "samples_caching":
        run_samples_caching(cfg=cfg)
    elif cfg.py_func == "samples_visualization":
        run_samples_visualization(cfg=cfg)
    elif cfg.py_func == "voxels_caching":
        run_voxel_caching(cfg=cfg, worker=worker)
    else:
        raise NameError(f"Function {cfg.py_func} does not exist")


if __name__ == "__main__":
    main()
