import pandas as pd
import numpy as np
from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger

from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    get_normalization_dict,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.diffusion.experiments.samples_visualization import save_screenshot
from pritti.diffusion.experiments.layouts_caching import make_3D_scene
from pritti.autoencoder.data_augmentation.augmentation_utils import (
    element_dropout,
    element_scaling,
    element_rotation,
    element_translation,
)

logger = get_logger(__name__, log_level="INFO")


def run_layout_editing(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert (
        cfg.cache.autoencoder_cache_path is not None
    ), "cfg.cache.autoencoder_cache_path is not specified for 3D layout editing!"

    autoencoder_cache_path = Path(cfg.cache.autoencoder_cache_path)

    raster_feature_name = RasterFeatureBuilder.get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder.get_feature_unique_name()

    target_paths = split_sample_paths(autoencoder_cache_path, feature_names=[raster_feature_name, vector_feature_name])[
        "train"
    ]
    target_paths = [str(p) for p in target_paths]

    seed = 0
    np.random.seed(seed)
    np.random.shuffle(target_paths)
    num_editing_examples = 50
    target_paths_subset = np.random.choice(target_paths, num_editing_examples, replace=False)

    # Save to CSV
    save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
    save_path.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(target_paths_subset, columns=["target_path"])
    df.to_csv(save_path / "target_paths_subset.csv", index=False)

    storing_mechanism = FeatureCachePickle()
    lvae_config = LVAEConfig()

    for scene_idx, target_path in enumerate(target_paths_subset):

        target_path = Path(target_path)

        raster_path = target_path / raster_feature_name
        vector_path = target_path / vector_feature_name

        raster = storing_mechanism.load_computed_feature_from_folder(raster_path, Raster)
        vector = storing_mechanism.load_computed_feature_from_folder(vector_path, PrimitiveVector)

        # Original scene
        gt_meshes, _ = make_3D_scene(raster=raster, primitive_vector=vector, lvae_config=lvae_config)
        save_screenshot(
            gt_meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}.png",
        )

        vehicle_small_elements = getattr(vector, "vehicle_small")

        num_vehicle_small_elements = len(vehicle_small_elements.states)
        if num_vehicle_small_elements == 0:
            continue

        # num_to_select = np.random.choice([
        # 1,
        # num_vehicle_small_elements // 2,
        # num_vehicle_small_elements
        # ])
        num_to_select = num_vehicle_small_elements // 2

        mask = np.zeros(num_vehicle_small_elements, dtype=bool)
        selected_indices = np.random.choice(num_vehicle_small_elements, num_to_select, replace=False)
        mask[selected_indices] = True

        # Vehicles small dropout
        vehicles_small_dropout = element_dropout(vehicle_small_elements, dropout_mask=~mask)
        vector_vehicles_dropout = vector.clone()
        setattr(vector_vehicles_dropout, "vehicle_small", vehicles_small_dropout)

        meshes, _ = make_3D_scene(
            raster=raster,
            primitive_vector=vector_vehicles_dropout,
            lvae_config=lvae_config,
        )
        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}_dropout.png",
        )

        # Vehicles small translation
        NORMALIZATION_DICT = get_normalization_dict()
        vehicles_small_translated = element_translation(
            vehicle_small_elements,
            translation_mask=mask,
            translation_vector=np.array([2, 2, 0]),  # x translation  # y translation
            normalization_dict=NORMALIZATION_DICT["vehicle_small"],
        )
        vector_vehicles_translation = vector.clone()
        setattr(vector_vehicles_translation, "vehicle_small", vehicles_small_translated)

        meshes, _ = make_3D_scene(
            raster=raster,
            primitive_vector=vector_vehicles_translation,
            lvae_config=lvae_config,
        )
        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}_translation.png",
        )

        # Vehicles small scaling
        scale_factors = np.ones(num_vehicle_small_elements)
        scale_factors[mask] = np.random.uniform(1.5, 2.0, size=mask.sum())
        vehicles_small_scaled = element_scaling(vehicle_small_elements, scaling_mask=mask, scale_factors=scale_factors)
        vector_vehicles_scaling = vector.clone()
        setattr(vector_vehicles_scaling, "vehicle_small", vehicles_small_scaled)

        meshes, _ = make_3D_scene(
            raster=raster,
            primitive_vector=vector_vehicles_scaling,
            lvae_config=lvae_config,
        )
        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}_scaling.png",
        )

        # Vehicles small rotation
        vehicles_small_rotated = element_rotation(vehicle_small_elements, rotation_mask=mask, rotation_degrees=30)
        vector_vehicles_rotation = vector.clone()
        setattr(vector_vehicles_rotation, "vehicle_small", vehicles_small_rotated)

        meshes, _ = make_3D_scene(
            raster=raster,
            primitive_vector=vector_vehicles_rotation,
            lvae_config=lvae_config,
        )
        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}_rotation.png",
        )

    return None
