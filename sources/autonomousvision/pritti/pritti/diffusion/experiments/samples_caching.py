import time
from pathlib import Path
from tqdm import tqdm
from omegaconf import DictConfig
from accelerate.logging import get_logger

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
from pritti.diffusion.dataset.lvae_latent_dataset import MAP_ID_TO_RANGE_STR
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.script.builders.diffusion_builder import (
    build_pipeline_from_checkpoint,
    build_accelerator,
)

logger = get_logger(__name__, log_level="INFO")


def run_samples_caching(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert (
        cfg.cache.generated_samples_cache_path is not None
    ), "cfg.cache.generated_samples_cache_path is not specified for samples caching!"

    # Build accelerator
    accelerator = build_accelerator(cfg)

    logger.info("Building pipeline from checkpoint...")
    pipeline = build_pipeline_from_checkpoint(cfg)
    pipeline.to("cuda")
    logger.info("Building pipeline from checkpoint...DONE!")

    logger.info("Generated samples caching...")
    storing_mechanism = FeatureCachePickle()

    current_cache_size: int = 0
    class_labels = list(range(cfg.num_classes)) * (cfg.inference_batch_size // cfg.num_classes)
    num_total_batches = (cfg.cache.generated_samples_cache_size // cfg.inference_batch_size) + 1

    raster_feature_name = RasterFeatureBuilder().get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    lvae_config: LVAEConfig = LVAEConfig()

    # Keep track of time
    total_samples_generated = 0
    start_time = time.time()

    for _ in tqdm(range(num_total_batches), desc="Load cache files..."):

        batch_needed = False
        batch_paths = []
        for idx in range(cfg.inference_batch_size):
            raster_file_name = (
                Path(cfg.cache.generated_samples_cache_path)
                / MAP_ID_TO_RANGE_STR[class_labels[idx]]
                / str(current_cache_size + idx)
                / f"{raster_feature_name}"
            )
            vector_file_name = (
                Path(cfg.cache.generated_samples_cache_path)
                / MAP_ID_TO_RANGE_STR[class_labels[idx]]
                / str(current_cache_size + idx)
                / f"{vector_feature_name}"
            )
            batch_paths.append((raster_file_name, vector_file_name))

            if not (raster_file_name.with_suffix(".gz").exists() and vector_file_name.with_suffix(".gz").exists()):
                batch_needed = True

        if not batch_needed:
            current_cache_size += cfg.inference_batch_size
            continue

        rasters_generated_list, vectors_generated_list = pipeline(
            class_labels=class_labels,
            num_inference_timesteps=cfg.num_inference_timesteps,
            guidance_scale=cfg.guidance_scale,
            num_classes=cfg.num_classes,
        )

        assert len(rasters_generated_list) == len(vectors_generated_list) == len(class_labels)

        for (raster_gen, vector_gen, cluster_id), (
            raster_file_name,
            vector_file_name,
        ) in zip(
            zip(rasters_generated_list, vectors_generated_list, class_labels),
            batch_paths,
        ):

            if raster_file_name.with_suffix(".gz").exists() and vector_file_name.with_suffix(".gz").exists():
                logger.debug(f"Feature: {raster_file_name} already exists...")
                current_cache_size += 1
                continue

            raster_gen: Raster = raster_gen.torch_to_numpy(apply_sigmoid=True).denormalize(denormalize_minmax=True)
            primitive_vector_gen: PrimitiveVector = vector_gen.torch_to_numpy(apply_sigmoid=True).denormalize(
                lvae_config
            )

            raster_file_name.parent.mkdir(parents=True, exist_ok=True)
            storing_mechanism.store_computed_feature_to_folder(raster_file_name, raster_gen)
            storing_mechanism.store_computed_feature_to_folder(vector_file_name, primitive_vector_gen)

            current_cache_size += 1
            total_samples_generated += 1

            if current_cache_size >= cfg.cache.generated_samples_cache_size:
                break

    # NOTE: Comment out VAE decoding for timing the diffusion sampling
    # Calculate total time
    end_time = time.time()
    duration = end_time - start_time
    avg_time_per_sample = duration / total_samples_generated if total_samples_generated > 0 else float("inf")

    logger.info(f"Generated {total_samples_generated} samples in {duration:.2f} seconds.")
    logger.info(f"Average time per sample: {avg_time_per_sample:.4f} seconds.")

    logger.info("Generated samples caching...DONE!")
    return None
