import random
import numpy as np
import pandas as pd

from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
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
from pritti.autoencoder.experiments.experiment_utils import replace_cache_root
from pritti.metrics.reconstruction.run_voxel_metrics import extract_sort_keys

logger = get_logger(__name__, log_level="INFO")


def run_samples_visualization(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    autoencoder_cache_path = Path(cfg.cache.autoencoder_cache_path)

    assert (
        cfg.cache.reconstructed_samples_cache_path is not None
    ), "cfg.cache.reconstructed_samples_cache_path is not specified for reconstructed samples visualization!"

    reconstructed_samples_cache_path = Path(cfg.cache.reconstructed_samples_cache_path)
    reconstructed_sampled_cache_split = cfg.cache.reconstructed_samples_cache_split

    raster_feature_name = RasterFeatureBuilder().get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    sample_paths = sorted(
        split_sample_paths(
            reconstructed_samples_cache_path,
            feature_names=[raster_feature_name, vector_feature_name],
        )[reconstructed_sampled_cache_split]
    )
    seed = 0
    random.seed(seed)
    sample_paths = random.sample(sample_paths, 100)
    sample_paths = sorted(sample_paths, key=extract_sort_keys)

    # Save to CSV
    save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
    save_path.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({"target_path": sample_paths})
    df.to_csv(save_path / "selected_target_paths.csv", index=False)

    lvae_config = LVAEConfig()
    storing_mechanism = FeatureCachePickle()

    for idx, sample_path in enumerate(sample_paths):

        gt_sample_path = replace_cache_root(sample_path, autoencoder_cache_path)

        frame_id: str = sample_path.name
        split: str = sample_path.parent.name
        sequence: str = sample_path.parent.parent.name

        assert gt_sample_path.name == frame_id
        assert gt_sample_path.parent.name == split
        assert gt_sample_path.parent.parent.name == sequence

        raster_path_rec = sample_path / raster_feature_name
        vector_path_rec = sample_path / vector_feature_name

        raster_rec = storing_mechanism.load_computed_feature_from_folder(raster_path_rec, Raster)
        primitive_vector_rec = storing_mechanism.load_computed_feature_from_folder(vector_path_rec, PrimitiveVector)

        raster_path_gt = gt_sample_path / raster_feature_name
        vector_path_gt = gt_sample_path / vector_feature_name

        raster_gt = storing_mechanism.load_computed_feature_from_folder(raster_path_gt, Raster)
        primitive_vector_gt = storing_mechanism.load_computed_feature_from_folder(vector_path_gt, PrimitiveVector)

        meshes_rec, _ = make_3D_scene(
            raster=raster_rec,
            primitive_vector=primitive_vector_rec,
            lvae_config=lvae_config,
        )

        meshes_gt, _ = make_3D_scene(
            raster=raster_gt,
            primitive_vector=primitive_vector_gt,
            lvae_config=lvae_config,
        )

        save_screenshot(
            meshes_gt["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{idx}_gt.png",
        )

        save_screenshot(
            meshes_rec["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{idx}_reconstructed.png",
        )
