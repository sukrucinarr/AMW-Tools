import open3d as o3d
import uuid
import gc
import logging

from typing import Dict, List, Union
from pathlib import Path
from omegaconf import DictConfig

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
from pritti.common.features.image_feature import Image
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.preprocessing.feature_builders.semantic_maps_feature_builder import (
    SemanticMapsFeatureBuilder,
    bev_semantic_rendering,
)
from pritti.diffusion.experiments.layouts_caching import split_generated_sample_paths
from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map

logger = logging.getLogger(__name__)


def run_semantic_maps_rendering(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert (
        cfg.cache.generated_samples_cache_path is not None
    ), "cfg.cache.generated_samples_cache_path is not specified for latent caching!"

    generated_samples_cache_path = Path(cfg.cache.generated_samples_cache_path)

    target_raster_name = RasterFeatureBuilder.get_feature_unique_name()
    target_vector_name = VectorFeatureBuilder.get_feature_unique_name()
    target_paths = sorted(
        split_generated_sample_paths(
            generated_samples_cache_path,
            feature_names=[target_raster_name, target_vector_name],
        )
    )

    assert len(target_paths) == cfg.cache.generated_samples_cache_size

    data_points = [
        {
            "raster_path": target_path / target_raster_name,
            "vector_path": target_path / target_vector_name,
            "cfg": cfg,
        }
        for target_path in target_paths
    ]

    logger.info("Starting semantic BEV rendering of %s files...", str(len(data_points)))

    _ = worker_map(worker, semantic_map_rendering, data_points)
    logger.info("Completed semantic BEV rendering!")

    return None


def semantic_map_rendering(args: List[Dict[str, Union[Path, DictConfig]]]) -> None:
    """
    Process and cache a single sample.
    :param sample: Dictionary containing frame and object information for a single frame.
    """

    def semantic_map_rendering_internal(
        args: List[Dict[str, Union[Path, DictConfig]]],
    ) -> None:
        thread_id = str(uuid.uuid4())

        raster_paths: List[Path] = [a["raster_path"] for a in args]
        vector_paths: List[Path] = [a["vector_path"] for a in args]
        cfg: DictConfig = args[0]["cfg"]

        # Prepare the renderer
        lvae_config: LVAEConfig = LVAEConfig()
        pixel_height, pixel_width = lvae_config.pixel_frame
        renderer = o3d.visualization.rendering.OffscreenRenderer(pixel_width, pixel_height)
        renderer.scene.set_background([1.0, 1.0, 1.0, 1.0])
        renderer.scene.view.set_post_processing(False)

        storing_mechanism = FeatureCachePickle()

        semantic_map_feature_name = SemanticMapsFeatureBuilder().get_feature_unique_name()

        logger.info(f"Extracted {len(raster_paths)} scenarios for thread_id={thread_id}")

        for idx, (raster_path, vector_path) in enumerate(zip(raster_paths, vector_paths)):
            logger.info(f"Processing scenario {idx + 1} / {len(raster_paths)} in thread_id={thread_id}")

            sample_id: str = raster_path.parent.name
            sequence_name: str = raster_path.parent.parent.name

            semantic_file_path = (
                Path(cfg.output_dir) / "semantic_cache" / sequence_name / sample_id / f"{semantic_map_feature_name}"
            )

            if semantic_file_path.with_suffix(".gz").exists():
                logger.info(f"Semantic file path {semantic_file_path} already exists!")
                continue

            assert sample_id == vector_path.parent.name
            assert sequence_name == vector_path.parent.parent.name

            generated_raster = storing_mechanism.load_computed_feature_from_folder(raster_path, Raster)
            generated_vector = storing_mechanism.load_computed_feature_from_folder(vector_path, PrimitiveVector)

            semantic_map: Image = bev_semantic_rendering(
                renderer, generated_raster, generated_vector, config=lvae_config
            )

            if semantic_map is None:
                logger.info(f"Empty semantic map found for {sample_id}")
                break

            if (semantic_map.data == 0).all(axis=-1).any():
                logger.info(f"Semantic map for {sequence_name} {sample_id} contains black pixels — skipping.")
                break

            semantic_file_path.parent.mkdir(parents=True, exist_ok=True)
            storing_mechanism.store_computed_feature_to_folder(semantic_file_path, semantic_map)

            logger.info(
                "Saved semantic map for sample %d of sequence '%s' at '%s'.",
                int(sample_id),
                sequence_name,
                semantic_file_path,
            )

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return None

    result = semantic_map_rendering_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
