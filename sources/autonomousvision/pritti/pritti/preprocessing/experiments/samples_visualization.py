import random
import numpy as np
import pandas as pd

from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.common.features.raster_feature import Raster
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.diffusion.experiments.samples_visualization import (
    make_3D_scene,
    save_screenshot,
)
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.metrics.reconstruction.run_voxel_metrics import extract_sort_keys

logger = get_logger(__name__, log_level="INFO")


def run_samples_visualization(cfg: DictConfig) -> None:
    """
    Visualize ground truth samples from the autoencoder cache.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    autoencoder_cache_path = Path(cfg.cache.autoencoder_cache_path)

    raster_feature_name = RasterFeatureBuilder().get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    split = cfg.visualization_split
    num_samples = cfg.visualization_num_samples
    seed = cfg.seed

    sample_paths = sorted(
        split_sample_paths(
            autoencoder_cache_path,
            feature_names=[raster_feature_name, vector_feature_name],
        )[split]
    )

    random.seed(seed)
    sample_paths = random.sample(sample_paths, min(num_samples, len(sample_paths)))
    sample_paths = sorted(sample_paths, key=extract_sort_keys)

    save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
    save_path.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame({"sample_path": sample_paths})
    df.to_csv(save_path / "selected_sample_paths.csv", index=False)

    lvae_config = LVAEConfig()
    storing_mechanism = FeatureCachePickle()

    for idx, sample_path in enumerate(sample_paths):
        raster = storing_mechanism.load_computed_feature_from_folder(sample_path / raster_feature_name, Raster)
        primitive_vector = storing_mechanism.load_computed_feature_from_folder(
            sample_path / vector_feature_name, PrimitiveVector
        )

        meshes, _ = make_3D_scene(
            raster=raster,
            primitive_vector=primitive_vector,
            lvae_config=lvae_config,
        )

        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{idx}_gt.png",
        )
