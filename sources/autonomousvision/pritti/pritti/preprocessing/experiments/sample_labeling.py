import gc
import uuid
import logging
import numpy as np
import pandas as pd

from pathlib import Path
from omegaconf import DictConfig
from scipy.spatial import ConvexHull
from sklearn.decomposition import PCA
from typing import List, Dict, Union

from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map
from pritti.preprocessing.raw_feature_processing import (
    vertices_and_faces,
    get_transformation_matrix,
    transform_vertices,
)

logger = logging.getLogger(__name__)


def cuboid_volume(vertices):
    hull = ConvexHull(vertices)
    return hull.volume


def ellipsoid_volume(points):

    points_centered = points - np.mean(points, axis=0)

    pca = PCA(n_components=3)
    pca.fit(points_centered)
    semi_axes = np.sqrt(pca.explained_variance_)

    volume = (4 / 3) * np.pi * semi_axes[0] * semi_axes[1] * semi_axes[2]

    return volume


def calculate_vegetation_volume(vegetation_states, vegetation_type: str):
    transformation_matrix = get_transformation_matrix(vegetation_states)
    vertices, faces = vertices_and_faces[vegetation_type]
    vertices_final = transform_vertices(vertices, transformation_matrix)
    if vegetation_type == "box":
        volume = cuboid_volume(vertices_final)
    else:
        volume = ellipsoid_volume(vertices_final)
    return volume


def run_samples_labeling(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Build the reconstruction metric
    :param cfg: omegaconf dictionary
    :param worker: Worker to submit tasks which can be executed in parallel
    """

    assert (
        cfg.cache.autoencoder_cache_path is not None
    ), "cfg.cache.autoencoder_cache_path is not specified for sample labeling!"

    autoencoder_cache_path = Path(cfg.cache.autoencoder_cache_path)

    non_ground_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    sample_paths = split_sample_paths(autoencoder_cache_path, feature_names=[non_ground_feature_name])["all"]

    data_points = [
        {
            "sample_path": sample_path / non_ground_feature_name,
            "cfg": cfg,
        }
        for sample_path in sample_paths
    ]

    all_vegetation_statistics = worker_map(worker, sample_labeling, data_points)

    assert len(all_vegetation_statistics) == len(data_points)

    all_num_vegetation_primitives = [stat["num_primitives"] for stat in all_vegetation_statistics]
    all_total_vegetation_volumes = [stat["total_volume"] for stat in all_vegetation_statistics]

    low_threshold_volume = np.percentile(all_total_vegetation_volumes, 25)
    high_threshold_volume = np.percentile(all_total_vegetation_volumes, 75)

    low_threshold_primitives = np.percentile(all_num_vegetation_primitives, 25)
    high_threshold_primitives = np.percentile(all_num_vegetation_primitives, 75)

    def classify_sample_by_vegetation_stats(num_primitives, total_volume):
        if num_primitives < low_threshold_primitives and total_volume < low_threshold_volume:
            return "low"
        elif num_primitives > high_threshold_primitives and total_volume > high_threshold_volume:
            return "high"
        else:
            return "medium"

    data = []
    for stat in all_vegetation_statistics:
        sample_path = stat["sample_path"]
        num_primitives = stat["num_primitives"]
        total_volume = stat["total_volume"]
        label = classify_sample_by_vegetation_stats(num_primitives, total_volume)
        data.append(
            {
                "sample_path": sample_path,
                "num_vegetation_primitives": num_primitives,
                "total_vegetation_volume": total_volume,
                "label": label,
            }
        )

    # Create DataFrame
    df = pd.DataFrame(data)
    csv_path = Path(cfg.cache.autoencoder_cache_path) / "labels.csv"
    df.to_csv(csv_path, index=False)

    logger.info(f"Stored .csv with samples labels at {csv_path}")

    return None


def sample_labeling(
    args: List[Dict[str, Union[Path, DictConfig]]],
) -> List[Dict[str, float]]:
    """
    Build the lightning datamodule and cache all samples.
    :param cfg: omegaconf dictionary
    :param worker: Worker to submit tasks which can be executed in parallel
    """

    def sample_labeling_internal(
        args: List[Dict[str, Union[Path, DictConfig]]],
    ) -> List[Dict[str, float]]:

        thread_id = str(uuid.uuid4())

        # cfg: DictConfig = args[0]["cfg"]
        sample_paths: List[Path] = [a["sample_path"] for a in args]

        logger.info(f"Extracted {len(sample_paths)} scenarios for thread_id={thread_id}")

        storing_mechanism = FeatureCachePickle()
        non_ground_feature_type = VectorFeatureBuilder().get_feature_type()

        all_vegetation_statistics: List[Dict[str, float]] = []
        for idx, sample_path in enumerate(sample_paths):
            logger.info(f"Processing scenario {idx + 1} / {len(sample_paths)} in thread_id={thread_id}")

            frame_id: str = sample_path.parent.name
            split: str = sample_path.parent.parent.name
            sequence: str = sample_path.parent.parent.parent.name

            name = f"{sequence}/{split}/{frame_id}"
            vegetation_statistics = {"sample_path": name}

            num_vegetation_primitives = 0
            total_vegetation_volume = 0

            non_ground_primitive_vector = storing_mechanism.load_computed_feature_from_folder(
                sample_path, non_ground_feature_type
            )

            vegetation_cuboid_element = getattr(non_ground_primitive_vector, "vegetation_cuboid")
            num_vegetation_primitives += vegetation_cuboid_element.states.shape[0]
            for i in range(vegetation_cuboid_element.states.shape[0]):
                total_vegetation_volume += calculate_vegetation_volume(vegetation_cuboid_element.states[i], "box")

            vegetation_ellipsoid_element = getattr(non_ground_primitive_vector, "vegetation_ellipsoid")
            num_vegetation_primitives += vegetation_ellipsoid_element.states.shape[0]
            for i in range(vegetation_ellipsoid_element.states.shape[0]):
                total_vegetation_volume += calculate_vegetation_volume(
                    vegetation_ellipsoid_element.states[i], "ellipsoid"
                )

            vegetation_statistics["num_primitives"] = num_vegetation_primitives
            vegetation_statistics["total_volume"] = total_vegetation_volume

            all_vegetation_statistics.append(vegetation_statistics)

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return all_vegetation_statistics

    result = sample_labeling_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
