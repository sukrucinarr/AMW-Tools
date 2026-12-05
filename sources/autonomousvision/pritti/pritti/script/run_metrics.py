import logging

import hydra
import pytorch_lightning as pl
from omegaconf import DictConfig

from pritti.metrics.generation.generation_metrics_fps import run_generation_metrics_fps
from pritti.metrics.generation.generation_metrics_distance import (
    run_generation_metrics_distance,
)
from pritti.metrics.reconstruction.run_voxel_metrics import run_voxel_metrics
from pritti.metrics.reconstruction.run_pritti_metrics import run_pritti_metrics
from pritti.script.builders.logging_builder import build_logger
from pritti.script.builders.folder_builder import build_experiment_folder
from pritti.script.builders.worker_pool_builder import build_worker

# logging.getLogger("numba").setLevel(logging.WARNING)  # turns off Numba DEBUG messages?
logger = logging.getLogger(__name__)


CONFIG_PATH = "config/metrics"
CONFIG_NAME = "default_metrics"


@hydra.main(config_path=CONFIG_PATH, config_name=CONFIG_NAME)
def main(cfg: DictConfig) -> None:  # TODO: Changed Optional[TrainingEngine] to None
    """
    Main entrypoint for diffusion experiments.
    :param cfg: omegaconf dictionary
    """
    # Fix random seed
    pl.seed_everything(cfg.seed, workers=True)

    # Configure logger
    build_logger(cfg)

    # Create output storage folder
    # build_training_experiment_folder(cfg=cfg)
    build_experiment_folder(cfg=cfg)

    # Build worker
    worker = build_worker(cfg) if cfg.py_func == "voxel_metrics" else None

    if cfg.py_func == "pritti_metrics":
        run_pritti_metrics(cfg=cfg)
    elif cfg.py_func == "voxel_metrics":
        run_voxel_metrics(cfg=cfg, worker=worker)
    elif cfg.py_func == "generation_distance":
        run_generation_metrics_distance(cfg=cfg)
    elif cfg.py_func == "generation_fps":
        run_generation_metrics_fps(cfg=cfg)
    else:
        raise NameError(f"Function {cfg.py_func} does not exist")


if __name__ == "__main__":
    main()
