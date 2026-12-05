import re
import gc
import uuid
import logging

from pathlib import Path
from typing import Dict, List, Union
from omegaconf import DictConfig

from pritti.preprocessing.feature_builders.voxel_feature_builder import (
    VoxelFeatureBuilder,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.common.features.voxel_feature import VoxelGrid
from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map
from pritti.autoencoder.modeling.metrics.voxel_metrics import (
    calculate_mean_iou,
    calculate_binary_iou,
)
from pritti.metrics.reconstruction.run_pritti_metrics import save_results
from pritti.preprocessing.feature_storing import FeatureCachePickle

logger = logging.getLogger(__name__)


def extract_sort_keys(path):
    sequence_name = path.parent.parent.name
    frame_id_str = path.name

    # Extract sequence number
    sequence_match = re.search(r"drive_(\d+)_sync", sequence_name)
    sequence_num = int(sequence_match.group(1)) if sequence_match else float("inf")

    # Convert frame_id to int for numeric sorting
    try:
        frame_id = int(frame_id_str)
    except ValueError:
        frame_id = float("inf")  # in case it's not a number

    return (sequence_num, frame_id)


def run_voxel_metrics(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Build the reconstruction metric
    :param cfg: omegaconf dictionary
    :param worker: Worker to submit tasks which can be executed in parallel
    """

    reconstructed_samples_cache_split: str = str(cfg.cache.reconstructed_samples_cache_split)
    assert cfg.cache.voxel_cache_path is not None, "cfg.cache.voxel_cache_path is not specified!"
    assert (
        cfg.cache.reconstructed_samples_cache_path is not None
    ), "cfg.cache.reconstructed_samples_cache_path is not specified!"
    assert reconstructed_samples_cache_split in ["train", "val"]

    voxel_cache_path = Path(cfg.cache.voxel_cache_path)
    reconstructed_samples_cache_path = Path(cfg.cache.reconstructed_samples_cache_path)

    target_name = VoxelFeatureBuilder.get_feature_unique_name()

    target_paths = split_sample_paths(voxel_cache_path, feature_names=[target_name])[reconstructed_samples_cache_split]
    prediction_paths = split_sample_paths(reconstructed_samples_cache_path, feature_names=[target_name])[
        reconstructed_samples_cache_split
    ]

    target_paths = sorted(target_paths, key=extract_sort_keys)
    prediction_paths = sorted(prediction_paths, key=extract_sort_keys)

    assert len(target_paths) == len(prediction_paths)

    data_points = [
        {
            "target_path": target_path / target_name,
            "prediction_path": prediction_path / target_name,
            "cfg": cfg,
        }
        for target_path, prediction_path in zip(target_paths, prediction_paths)
    ]
    results = worker_map(worker, voxel_metrics, data_points)

    save_results(results, Path(cfg.output_dir), "voxel_metrics.csv")

    return None


def voxel_metrics(
    args: List[Dict[str, Union[Path, DictConfig]]],
) -> List[Dict[str, float]]:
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
    def voxel_metrics_internal(
        args: List[Dict[str, Union[Path, DictConfig]]],
    ) -> List[Dict[str, float]]:

        thread_id = str(uuid.uuid4())

        # cfg: DictConfig = args[0]["cfg"]
        target_paths: List[Path] = [a["target_path"] for a in args]
        prediction_paths: List[Path] = [a["prediction_path"] for a in args]

        assert len(target_paths) == len(prediction_paths)
        logger.info(f"Extracted {len(target_paths)} scenarios for thread_id={thread_id}")

        storing_mechanism = FeatureCachePickle()

        results: List[Dict[str, Union[str, float]]] = []
        for idx, (target_path, prediction_path) in enumerate(zip(target_paths, prediction_paths)):
            logger.info(f"Processing scenario {idx + 1} / {len(target_paths)} in thread_id={thread_id}")

            frame_id: str = target_path.parent.name
            split: str = target_path.parent.parent.name
            sequence: str = target_path.parent.parent.parent.name

            assert frame_id == prediction_path.parent.name
            assert split == prediction_path.parent.parent.name
            assert sequence == prediction_path.parent.parent.parent.name

            name = f"{sequence}/{split}/{frame_id}"
            result = {"name": name}

            target_voxel_grid = storing_mechanism.load_computed_feature_from_folder(target_path, VoxelGrid)
            predicted_voxel_grid = storing_mechanism.load_computed_feature_from_folder(prediction_path, VoxelGrid)

            mean_iou_result = calculate_mean_iou(predicted_voxel_grid, target_voxel_grid, ignore_index=0)
            iou_result = calculate_binary_iou(predicted_voxel_grid, target_voxel_grid)
            result.update(mean_iou_result)
            result.update(iou_result)
            results.append(result)

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return results

    result = voxel_metrics_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
