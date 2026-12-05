import logging
import hydra
import pytorch_lightning as pl

from omegaconf import DictConfig

from pritti.diffusion.experiments.training import run_training_diffusion
from pritti.diffusion.experiments.layouts_caching import run_layouts_caching
from pritti.diffusion.experiments.samples_caching import run_samples_caching
from pritti.diffusion.experiments.samples_visualization import run_samples_visualization
from pritti.diffusion.experiments.semantic_maps_rendering import (
    run_semantic_maps_rendering,
)
from pritti.diffusion.experiments.inpainting import run_inpainting
from pritti.diffusion.experiments.outpainting import run_outpainting
from pritti.diffusion.experiments.iterative_outpainting import run_iterative_outpainting
from pritti.script.builders.logging_builder import build_logger
from pritti.script.builders.folder_builder import build_experiment_folder
from pritti.script.builders.worker_pool_builder import build_worker

# logging.getLogger("numba").setLevel(logging.WARNING)  # turns off Numba DEBUG messages?
logger = logging.getLogger(__name__)


CONFIG_PATH = "config/diffusion"
CONFIG_NAME = "default_diffusion"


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
    build_experiment_folder(cfg=cfg)

    # Build worker
    worker = build_worker(cfg) if cfg.py_func in ["semantic_maps_rendering", "layouts_caching"] else None

    if cfg.py_func == "training":
        run_training_diffusion(cfg)
    elif cfg.py_func == "samples_caching":
        run_samples_caching(cfg)
    elif cfg.py_func == "samples_visualization":
        run_samples_visualization(cfg)
    elif cfg.py_func == "semantic_maps_rendering":
        run_semantic_maps_rendering(cfg, worker)
    elif cfg.py_func == "layouts_caching":
        run_layouts_caching(cfg, worker)
    elif cfg.py_func == "inpainting":
        run_inpainting(cfg)
    elif cfg.py_func == "outpainting":
        run_outpainting(cfg)
    elif cfg.py_func == "iterative_outpainting":
        run_iterative_outpainting(cfg)
    else:
        raise NameError(f"Function {cfg.py_func} does not exist")


if __name__ == "__main__":
    main()
