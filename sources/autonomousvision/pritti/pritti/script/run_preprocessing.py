import logging

import hydra
import pytorch_lightning as pl
from omegaconf import DictConfig

from pritti.preprocessing.experiments.preprocessing import dataset_preprocessing
from pritti.preprocessing.experiments.dataset_statistics import run_dataset_statistics
from pritti.preprocessing.experiments.distance_reference_sampling import (
    run_distance_reference_sampling,
)
from pritti.preprocessing.experiments.fps_reference_sampling import (
    run_fps_reference_sampling,
)
from pritti.preprocessing.experiments.layout_editing import run_layout_editing
from pritti.preprocessing.experiments.sample_labeling import run_samples_labeling
from pritti.preprocessing.experiments.samples_visualization import (
    run_samples_visualization,
)
from pritti.script.builders.folder_builder import build_experiment_folder
from pritti.script.builders.logging_builder import build_logger
from pritti.script.builders.worker_pool_builder import build_worker

logger = logging.getLogger(__name__)


# If set, use the env. variable to overwrite the Hydra config
CONFIG_PATH = "config/preprocessing"
CONFIG_NAME = "default_preprocessing"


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
    build_experiment_folder(cfg)

    # Build worker
    worker = (
        build_worker(cfg)
        if cfg.py_func
        not in [
            "dataset_statistics",
            "distance_reference_sampling",
            "fps_reference_sampling",
            "layout_editing",
            "samples_visualization",
        ]
        else None
    )

    # Precompute and cache all features
    logger.info("Preprocessing...")
    if cfg.worker == "ray_distributed" and cfg.worker.use_distributed:
        raise AssertionError("ray in distributed mode will not work with this job")

    if cfg.py_func == "preprocessing":
        dataset_preprocessing(cfg, worker=worker)
    elif cfg.py_func == "samples_labeling":
        run_samples_labeling(cfg, worker=worker)
    elif cfg.py_func == "dataset_statistics":
        run_dataset_statistics(cfg)
    elif cfg.py_func == "distance_reference_sampling":
        run_distance_reference_sampling(cfg)
    elif cfg.py_func == "fps_reference_sampling":
        run_fps_reference_sampling(cfg)
    elif cfg.py_func == "layout_editing":
        run_layout_editing(cfg)
    elif cfg.py_func == "samples_visualization":
        run_samples_visualization(cfg)
    else:
        raise NameError(f"Function {cfg.py_func} does not exist")
    logger.info("Preprocessing...DONE!")


if __name__ == "__main__":
    main()
