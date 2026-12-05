import numpy as np
import logging
import random

from pathlib import Path
from omegaconf import DictConfig

from pritti.preprocessing.feature_builders.semantic_maps_feature_builder import (
    SemanticMapsFeatureBuilder,
)
from pritti.diffusion.experiments.layouts_caching import split_generated_sample_paths
from pritti.metrics.generation.utils import get_npz

logger = logging.getLogger(__name__)


def run_generation_metrics_distance(cfg: DictConfig) -> None:

    # Set random seeds for reproducibility
    seed = cfg.get("seed", 0)
    random.seed(seed)
    np.random.seed(seed)

    assert cfg.cache.semantic_cache_path is not None, "cfg.cache.semantic_cache_path is not specified!"
    assert (
        cfg.cache.generated_samples_cache_path is not None
    ), "cfg.cache.generated_samples_cache_path is not specified!"

    real_samples_cache_path = Path(cfg.cache.semantic_cache_path)
    generated_samples_cache_path = Path(cfg.cache.generated_samples_cache_path)

    semantic_map_feature_builder = SemanticMapsFeatureBuilder()
    semantic_map_feature_name = semantic_map_feature_builder.get_feature_unique_name()

    distance_threshold = cfg.cache.distance_threshold
    reference_batch_path = real_samples_cache_path / f"reference_batch_distance_{distance_threshold}m.txt"
    assert reference_batch_path.exists(), f"Reference batch file not found: {reference_batch_path}"

    reference_sample_paths = []

    with open(reference_batch_path, "r") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) < 3:
                continue
            sequence_name = parts[1]
            frame_id = parts[2]

            sample_path = real_samples_cache_path / sequence_name / "train" / str(int(float(frame_id)))
            reference_sample_paths.append(sample_path)

    logger.info(f"Loaded {len(reference_sample_paths)} reference paths from {reference_batch_path}")
    num_samples = len(reference_sample_paths)

    generated_sample_paths = split_generated_sample_paths(
        generated_samples_cache_path, feature_names=[semantic_map_feature_name]
    )
    assert len(generated_sample_paths) == cfg.cache.generated_samples_cache_size

    selected_generated_sample_paths = random.sample(
        generated_sample_paths, min(num_samples, len(generated_sample_paths))
    )

    assert len(reference_sample_paths) == len(selected_generated_sample_paths) == num_samples

    reference_maps = get_npz(reference_sample_paths)
    generated_maps = get_npz(selected_generated_sample_paths)

    logger.info(f"Found {reference_maps.shape[0]} reference maps and {generated_maps.shape[0]} generated maps")

    reference_save_path = Path(cfg.output_dir) / f"ref_batch_distance_{distance_threshold}m.npz"
    generated_save_path = Path(cfg.output_dir) / f"samples_batch_distance_{distance_threshold}m.npz"

    np.savez_compressed(reference_save_path, arr_0=reference_maps)
    np.savez_compressed(generated_save_path, arr_0=generated_maps)

    logger.info(f"Saved {reference_maps.shape[0]} reference images to {reference_save_path}.")
    logger.info(f"Saved {generated_maps.shape[0]} generated images to {generated_save_path}.")

    return None
