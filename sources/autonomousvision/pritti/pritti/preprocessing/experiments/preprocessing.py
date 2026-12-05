import gc
import os
import uuid
import logging
import numpy as np
import pandas as pd
from pathlib import Path
from omegaconf import DictConfig
from typing import Any, Dict, List, Union

from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map
from pritti.common.features.raster_feature import GROUND_PRIMITIVES
from pritti.preprocessing.experiments.sample import Sample
from pritti.preprocessing.experiments.preprocessing_utils import get_outlier_object_ids
from pritti.preprocessing.feature_processor import FeaturePreprocessor
from pritti.script.builders.feature_builder_builder import build_feature_builders
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    decompose_combined_Rs,
)
from kitti360scripts.helpers.annotation import Annotation3D_fixed, KITTI360Bbox3D_fixed

logger = logging.getLogger(__name__)

KITTI360_DATASET = Path(os.getenv("KITTI360_DATASET"))


def get_pure_rotation_matrix(combined_Rs):
    _, _, _, col1, col2, col3 = decompose_combined_Rs(combined_Rs)
    pure_R = np.column_stack((col1, col2, col3))
    return pure_R


def is_rotation_matrix(matrix, tol=1e-2):
    # Ensure the matrix is square
    if matrix.shape[0] != matrix.shape[1]:
        return False

    # Check orthogonality
    transpose = np.transpose(matrix)
    product = np.dot(transpose, matrix)
    identity = np.eye(matrix.shape[0])
    orthogonal_check = np.allclose(product, identity, atol=tol)

    # Check determinant
    determinant = np.linalg.det(matrix)
    determinant_check = np.isclose(determinant, 1.0, atol=tol)

    return orthogonal_check, product, determinant_check, determinant


def get_objects(annotations: Annotation3D_fixed, sequence_name: str) -> List[KITTI360Bbox3D_fixed]:
    objects = []
    for globalId in list(annotations.objects.keys())[:]:
        for timestamp in annotations.objects[globalId].keys():
            for obj in annotations.objects[globalId][timestamp]:  # obj: kitti360BBox3D_fixed

                # Skipping rare classes
                if obj.name in [
                    "railtrack",
                    "tunnel",
                    "bridge",
                    "train",
                    "vendingmachine",
                    "stop",
                    "caravan",
                ]:
                    continue

                if obj.name not in GROUND_PRIMITIVES and obj.vertices.shape != (8, 3) and obj.vertices.shape != (63, 3):
                    continue
                outlier_ids = get_outlier_object_ids(sequence_name)
                if obj.annotationId in outlier_ids:
                    continue
                if obj.name == "vegetation" and obj.timestamp != -1:
                    raise Exception("Wrong primitive")

                # Find the object's vertices and center coordinates with respect to IMU
                transform_local_to_world = obj.transform_LW  # 4*4

                combined_Rs = transform_local_to_world[:3, :3]
                pure_R = get_pure_rotation_matrix(combined_Rs)
                orthogonal_check, product, determinant_check, determinant = is_rotation_matrix(pure_R)

                if not orthogonal_check or not determinant_check:
                    print(f"Excluding object {obj.annotationId} because of invalid rotation matrix")
                    continue

                objects.append(obj)

    return objects


def dataset_preprocessing(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Build the lightning datamodule and cache all samples.
    :param cfg: omegaconf dictionary
    :param worker: Worker to submit tasks which can be executed in parallel
    """
    assert (
        cfg.cache.autoencoder_cache_path is not None
    ), f"Cache path cannot be None when caching, got {cfg.cache.autoencoder_cache_path}"

    sequence_ids = [
        "0000",
        "0002",
        "0003",
        "0004",
        "0005",
        "0006",
        "0007",
        "0009",
        "0010",
    ]
    sequence_names = [f"2013_05_28_drive_{sequence_id}_sync" for sequence_id in sequence_ids]

    poses_path = f"{KITTI360_DATASET}/data_poses/poses_5_15_5.txt"
    df = pd.read_csv(poses_path, delim_whitespace=True, header=None)

    annotations_path = KITTI360_DATASET / "data_3d_bboxes" / "train_full"
    samples: List[Sample] = []
    for sequence_name in sequence_names:

        # Filter rows where the sequence (column 1) matches the specific kitti360 sequence
        filtered_df = df[df[1] == sequence_name]

        # Convert the filtered DataFrame to a NumPy array
        imu_data = filtered_df.values

        frame_ids = imu_data[:, 2].astype(float)
        splits = imu_data[:, 3]
        imu_matrices = np.concatenate(
            [
                imu_data[:, 4:].astype(float),
                np.repeat(np.array([[0, 0, 0, 1]]), len(frame_ids), axis=0),
            ],
            axis=1,
        ).reshape(-1, 4, 4)

        annotations = Annotation3D_fixed(labelDir=annotations_path, sequence=sequence_name)
        objects = get_objects(annotations, sequence_name)

        num_frame_ids = len(frame_ids)
        for frame_idx, frame_id in enumerate(frame_ids):
            split = splits[frame_idx]
            if split == "ignore":
                continue
            sample = Sample(
                sequence_name=sequence_name,
                split=split,
                frame_idx=frame_idx,
                frame_id=int(frame_id),
                num_frame_ids=num_frame_ids,
                objects=objects,
                transform_imu_to_world=imu_matrices[frame_idx],
            )
            samples.append(sample)

    data_points = [{"sample": sample, "cfg": cfg} for sample in samples]
    logger.info("Starting dataset caching of %s files...", str(len(data_points)))

    _ = worker_map(worker, cache_samples, data_points)
    logger.info("Completed dataset caching!")


def cache_samples(args: List[Dict[str, Union[List[str], DictConfig]]]) -> None:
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
    # def cache_scenarios_internal(args: List[Dict[str, Union[List[Any], DictConfig]]]) -> List[CacheResult]:
    def cache_samples_internal(
        args: List[Dict[str, Union[List[Any], DictConfig]]],
    ) -> None:

        thread_id = str(uuid.uuid4())

        samples: List[Sample] = [a["sample"] for a in args]
        cfg: DictConfig = args[0]["cfg"]

        feature_builders = build_feature_builders(cfg)

        # Create feature preprocessor
        assert (
            cfg.cache.autoencoder_cache_path is not None
        ), f"Cache path cannot be None when caching, got {cfg.cache.autoencoder_cache_path}"
        preprocessor = FeaturePreprocessor(
            cache_path=cfg.cache.autoencoder_cache_path,
            force_feature_computation=cfg.cache.force_feature_computation,
            feature_builders=feature_builders,
        )

        logger.info(f"Extracted {len(samples)} scenarios for thread_id={thread_id}")

        for idx, sample in enumerate(samples):
            logger.info(f"Processing scenario {idx + 1} / {len(samples)} in thread_id={thread_id}")
            _ = preprocessor.compute_features(sample)

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return [0]

    result = cache_samples_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
