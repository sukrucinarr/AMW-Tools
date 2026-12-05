import gc
import uuid
import logging

from pathlib import Path
from typing import List, Union, Dict
from omegaconf import DictConfig

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.raster_feature import Raster
from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.autoencoder.experiments.experiment_utils import replace_cache_root
from pritti.preprocessing.feature_builders.voxel_feature_builder import (
    VoxelFeatureBuilder,
    get_non_ground_voxel_grid,
    get_ground_voxel_grid,
    combine_voxel_grids,
)

logger = logging.getLogger(__name__)


def run_voxel_caching(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Build the lightning datamodule and cache the latent of all training samples.
    :param cfg: omegaconf dictionary
    :param worker: Worker to submit tasks which can be executed in parallel
    """

    assert (
        cfg.cache.reconstructed_samples_cache_path is not None
    ), "cfg.cache.reconstructed_samples_cache_path is not specified for voxel caching!"
    reconstructed_samples_cache_path = Path(cfg.cache.reconstructed_samples_cache_path)
    reconstructed_samples_cache_split = cfg.cache.reconstructed_samples_cache_split

    raster_feature_name = RasterFeatureBuilder().get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    sample_paths = sorted(
        split_sample_paths(
            reconstructed_samples_cache_path,
            feature_names=[raster_feature_name, vector_feature_name],
        )[reconstructed_samples_cache_split]
    )

    data_points = [
        {
            "raster_path": sample_path / raster_feature_name,
            "vector_path": sample_path / vector_feature_name,
            "cfg": cfg,
        }
        for sample_path in sample_paths
    ]
    logger.info("Starting voxel caching of %s reconstructed samples...", str(len(data_points)))

    _ = worker_map(worker, voxel_caching, data_points)
    logger.info("Completed caching!")


def voxel_caching(args: List[Dict[str, Union[Path, DictConfig]]]) -> None:
    """
    Performs the caching of scenario DB files in parallel.
    :param args: A list of dicts containing the following items:
        "sample": the sample
        "cfg": the DictConfig to use to process the file.
    :return: A dict with the statistics of the job. Contains the following keys:
        "successes": The number of successfully processed scenarios.
        "failures": The number of scenarios that couldn't be processed.
    """

    # Define a wrapper method to help with memory garbage collection.
    # This way, everything will go out of scope, allowing the python GC to clean up after the function.
    #
    # This is necessary to save memory when running on large datasets.
    def voxel_caching_internal(args: List[Dict[str, Union[Path, DictConfig]]]) -> None:

        thread_id = str(uuid.uuid4())
        storing_mechanism = FeatureCachePickle()

        cfg: DictConfig = args[0]["cfg"]
        lvae_config: LVAEConfig = LVAEConfig()
        raster_sample_paths: List[Path] = [a["raster_path"] for a in args]
        vector_sample_paths: List[Path] = [a["vector_path"] for a in args]

        assert len(raster_sample_paths) == len(vector_sample_paths)

        voxel_feature_name = VoxelFeatureBuilder().get_feature_unique_name()

        logger.info(f"Extracted {len(raster_sample_paths)} scenarios for thread_id={thread_id}")

        for idx, (raster_sample_path, vector_sample_path) in enumerate(zip(raster_sample_paths, vector_sample_paths)):
            logger.info(f"Processing scenario {idx + 1} / {len(raster_sample_paths)} in thread_id={thread_id}")

            raster_rec = storing_mechanism.load_computed_feature_from_folder(raster_sample_path, Raster)
            primitive_vector_rec = storing_mechanism.load_computed_feature_from_folder(
                vector_sample_path, PrimitiveVector
            )

            ground_voxel_grid = get_ground_voxel_grid(raster_rec, lvae_config)
            non_ground_voxel_grid = get_non_ground_voxel_grid(primitive_vector_rec, lvae_config)
            combined_voxel_grid = combine_voxel_grids(ground_voxel_grid, non_ground_voxel_grid)

            save_path = replace_cache_root(raster_sample_path.parent, Path(cfg.output_dir))
            parts = list(save_path.parts)
            scene_idx = next(i for i, part in enumerate(parts) if part.startswith("2013_"))
            new_parts = parts[:scene_idx] + ["voxels_cache"] + parts[scene_idx:]
            save_path = Path(*new_parts)
            file_path = save_path / f"{voxel_feature_name}"
            file_path.parent.mkdir(parents=True, exist_ok=True)
            storing_mechanism.store_computed_feature_to_folder(file_path, combined_voxel_grid)

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return None

    # Change this line to call the remote function using .remote()
    result = voxel_caching_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
