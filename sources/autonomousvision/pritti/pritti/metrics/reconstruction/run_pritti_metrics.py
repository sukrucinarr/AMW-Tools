import torch
import logging
import pandas as pd

from tqdm import tqdm
from pathlib import Path
from typing import List, Dict, Union
from omegaconf import DictConfig

from pritti.autoencoder.data_loader.autoencoder_dataset import AutoencoderDataset
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.common.features.indices_feature import Index
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_lightning_datamodule,
    build_autoencoder_torch_module_wrapper,
)
from pritti.autoencoder.modeling.metrics.raster_metrics import RasterMetrics
from pritti.autoencoder.modeling.metrics.vector_metrics import Omni3DMetrics

logger = logging.getLogger(__name__)


def save_results(results: List[Dict[str, Union[str, float]]], output_dir: Path, file_name: str) -> None:
    reconstruction_metric_df = pd.DataFrame(results)
    mean_row = reconstruction_metric_df.drop(columns=["name"]).mean(skipna=True)
    mean_row["name"] = "mean"
    reconstruction_metric_df.loc[len(reconstruction_metric_df)] = mean_row

    output_csv = output_dir / f"{file_name}"
    reconstruction_metric_df.to_csv(output_csv, index=False)


def run_pritti_metrics(cfg: DictConfig) -> None:
    """
    Build the lightning datamodule and cache the latent of all training samples.
    :param cfg: omegaconf dictionary
    """

    cache_split: str = str(cfg.cache.reconstructed_samples_cache_split)
    assert cfg.autoencoder_checkpoint is not None, "cfg.autoencoder_checkpoint is not specified for samples caching!"
    assert cache_split in ["train", "val"]

    # Create model
    logger.info("Building Autoencoder Module...")
    rvae_model = build_autoencoder_model(cfg)
    torch_module_wrapper = build_autoencoder_torch_module_wrapper(cfg, rvae_model)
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

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    torch_module_wrapper = torch_module_wrapper.to(device)

    raster_metrics = RasterMetrics()
    vector_metrics = Omni3DMetrics()

    raster_results: List[Dict[str, Union[str, float]]] = []
    vector_results: List[Dict[str, Union[str, float]]] = []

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

            # GT
            gt_rasters: Raster = targets["raster"]
            gt_primitive_vectors: PrimitiveVector = targets["primitive_vector"]

            # Predictions
            pred_rasters: Raster = predictions["raster"]
            pred_primitive_vectors: PrimitiveVector = predictions["primitive_vector"]

            for (
                gt_raster,
                gt_primitive_vector,
                pred_raster,
                pred_primitive_vector,
                index,
            ) in zip(
                gt_rasters.unpack(),
                gt_primitive_vectors.unpack(),
                pred_rasters.unpack(),
                pred_primitive_vectors.unpack(),
                indices.unpack(),
            ):
                sample_path = sample_paths[index.index]

                frame_id: str = sample_path.name
                split: str = sample_path.parent.name
                sequence: str = sample_path.parent.parent.name

                name = f"{sequence}/{split}/{frame_id}"
                raster_result = {"name": name}
                vector_result = {"name": name}

                targets["index"] = index
                targets["raster"] = gt_raster
                targets["primitive_vector"] = gt_primitive_vector

                predictions["raster"] = pred_raster
                predictions["primitive_vector"] = pred_primitive_vector

                raster_result_dict = raster_metrics.compute(predictions, targets, matchings={})
                raster_result.update(raster_result_dict)

                vector_result_dict = vector_metrics.compute(predictions, targets, matchings={})
                vector_result_float_dict = {
                    k: (v.item() if torch.is_tensor(v) and not torch.isnan(v) else float("nan"))
                    for k, v in vector_result_dict.items()
                }
                vector_result.update(vector_result_float_dict)

                raster_results.append(raster_result)
                vector_results.append(vector_result)

        save_dir = Path(cfg.output_dir)
        save_results(raster_results, save_dir, "raster_results.csv")
        save_results(vector_results, save_dir, "vector_results.csv")

    return None
