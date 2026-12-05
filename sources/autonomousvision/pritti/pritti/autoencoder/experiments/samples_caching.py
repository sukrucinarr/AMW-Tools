import logging
from pathlib import Path
from typing import List
from omegaconf import DictConfig

import torch
from tqdm import tqdm

from pritti.autoencoder.data_loader.autoencoder_dataset import AutoencoderDataset
from pritti.autoencoder.experiments.experiment_utils import replace_cache_root
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.indices_feature import Index
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_lightning_datamodule,
    build_autoencoder_torch_module_wrapper,
)

logger = logging.getLogger(__name__)


def run_samples_caching(cfg: DictConfig) -> None:
    """
    Build the lightning datamodule and cache the latent of all training samples.
    :param cfg: omegaconf dictionary
    """

    cache_split: str = str(cfg.cache.reconstructed_samples_cache_split)
    assert cfg.autoencoder_checkpoint is not None, "cfg.autoencoder_checkpoint is not specified for samples caching!"
    assert cache_split in ["train", "val"]

    # Create model
    logger.info("Building Autoencoder Module...")
    lvae_model = build_autoencoder_model(cfg)
    torch_module_wrapper = build_autoencoder_torch_module_wrapper(cfg, lvae_model)
    torch_module_wrapper = AutoencoderLightningModuleWrapper.load_from_checkpoint(
        cfg.autoencoder_checkpoint, model=torch_module_wrapper
    ).model
    logger.info("Building Autoencoder Module...DONE!")

    # Build the datamodule
    logger.info("Building Datamodule Module...")
    datamodule = build_autoencoder_lightning_datamodule(cfg)

    if cache_split == "train":
        datamodule.setup("fit")
        dataloader = datamodule.train_dataloader()
    elif cache_split == "val":
        datamodule.setup("fit")
        dataloader = datamodule.val_dataloader()
    else:
        raise ValueError

    logger.info("Building Datamodule Module...DONE!")

    dataset: AutoencoderDataset = dataloader.dataset
    sample_paths: List[Path] = dataset.sample_paths
    samples_cache_path = Path(cfg.output_dir) / "samples_cache"

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    storing_mechanism = FeatureCachePickle()
    torch_module_wrapper = torch_module_wrapper.to(device)

    lvae_config = lvae_model.config

    vector_feature_builder = VectorFeatureBuilder()
    vector_feature_name = vector_feature_builder.get_feature_unique_name()

    raster_feature_builder = RasterFeatureBuilder()
    raster_feature_name = raster_feature_builder.get_feature_unique_name()

    # Perform inference
    with torch.no_grad():
        for batch in tqdm(dataloader, total=len(dataloader), desc="Cache samples (batch-wise)"):
            # Assuming batch is a tuple of (inputs, labels, indices) where indices track sample order
            features, targets = datamodule.transfer_batch_to_device(batch, device, 0)
            predictions = torch_module_wrapper.forward(features)
            assert all(
                key in predictions for key in ["latent", "raster", "primitive_vector"]
            ), "Required keys are missing in predictions"

            indices: Index = targets["index"]
            pred_rasters: Raster = predictions["raster"]
            pred_primitive_vectors: PrimitiveVector = predictions["primitive_vector"]

            for pred_raster, pred_primitive_vector, index in zip(
                pred_rasters.unpack(), pred_primitive_vectors.unpack(), indices.unpack()
            ):
                sample_path = replace_cache_root(sample_paths[index.index[0]], samples_cache_path)
                pred_raster = pred_raster.torch_to_numpy(apply_sigmoid=True)
                pred_raster = pred_raster.denormalize(denormalize_minmax=True)

                pred_primitive_vector = pred_primitive_vector.torch_to_numpy(apply_sigmoid=True)
                pred_primitive_vector = pred_primitive_vector.denormalize(lvae_config)

                sample_path.mkdir(parents=True, exist_ok=True)
                raster_path = sample_path / raster_feature_name
                vector_path = sample_path / vector_feature_name

                if raster_path.with_suffix(".gz").exists():
                    logger.debug(f"Feature: {raster_path} already exists...")
                    continue

                storing_mechanism.store_computed_feature_to_folder(raster_path, pred_raster)

                storing_mechanism.store_computed_feature_to_folder(vector_path, pred_primitive_vector)

    return None
