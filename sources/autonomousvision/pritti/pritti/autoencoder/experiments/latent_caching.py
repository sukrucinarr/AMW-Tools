import logging
from pathlib import Path
from typing import List
from omegaconf import DictConfig

import torch
from tqdm import tqdm

from pritti.autoencoder.data_loader.autoencoder_dataset import AutoencoderDataset
from pritti.autoencoder.experiments.experiment_utils import replace_cache_root
from pritti.common.features.indices_feature import Index
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.latent_feature import Latent
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_lightning_datamodule,
    build_autoencoder_torch_module_wrapper,
)

logger = logging.getLogger(__name__)


def run_latent_caching(cfg: DictConfig) -> None:
    """
    Build the lightning datamodule and cache the latent of all training samples.
    :param cfg: omegaconf dictionary
    """

    assert cfg.autoencoder_checkpoint is not None, "cfg.autoencoder_checkpoint is not specified for latent caching!"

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
    cache_split: str = str(cfg.cache.latent_samples_cache_split)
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
    latent_cache_path = Path(cfg.output_dir) / "latent_cache"

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    storing_mechanism = FeatureCachePickle()
    torch_module_wrapper = torch_module_wrapper.to(device)

    # Perform inference
    with torch.no_grad():
        for batch in tqdm(dataloader, total=len(dataloader), desc="Cache latents (batch-wise)"):
            # Assuming batch is a tuple of (inputs, labels, indices) where indices track sample order
            features, targets = datamodule.transfer_batch_to_device(batch, device, 0)
            predictions = torch_module_wrapper.forward(features, encode_only=True)
            assert "latent" in predictions

            indices: Index = targets["index"]

            latents: Latent = predictions["latent"]
            latents = latents.torch_to_numpy()

            for latent, index in zip(latents.unpack(), indices.unpack()):
                sample_path = replace_cache_root(sample_paths[index.index[0]], latent_cache_path)
                sample_path.mkdir(parents=True, exist_ok=True)

                file_name = sample_path / "lvae_latent"
                storing_mechanism.store_computed_feature_to_folder(file_name, latent)

    return None
