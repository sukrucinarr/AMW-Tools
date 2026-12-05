import random
import numpy as np
import open3d as o3d

from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger
from collections import defaultdict

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.diffusion.experiments.layouts_caching import (
    split_generated_sample_paths,
    make_3D_scene,
)
from pritti.common.utils.line_mesh import LineMesh

logger = get_logger(__name__, log_level="INFO")


def save_screenshot(primitive_meshes, lookat_custom, eye_custom, save_file, render_bev: bool = False):
    vis = o3d.visualization.Visualizer()
    vis.create_window(window_name="Screenshot Viewer", width=1024, height=1024, visible=True)

    for primitive in primitive_meshes:
        if isinstance(primitive, LineMesh):
            for cylinder in primitive.cylinder_segments:
                vis.add_geometry(cylinder)
        else:
            vis.add_geometry(primitive)

    vis.poll_events()
    vis.update_renderer()

    # Get view control
    view_ctl = vis.get_view_control()

    # Compute front direction
    front = eye_custom - lookat_custom
    front /= np.linalg.norm(front)

    if render_bev:
        up = np.array([1, 0, 0])
    else:
        up = np.array([0, 0, -1])

    # Set camera
    view_ctl.set_lookat(lookat_custom.tolist())
    view_ctl.set_front(front.tolist())
    view_ctl.set_up(up.tolist())
    view_ctl.set_zoom(0.7)  # between 0.5 and 0.8

    # Update view and capture screenshot
    vis.poll_events()
    vis.update_renderer()
    vis.capture_screen_image(str(save_file))

    vis.destroy_window()


def run_samples_visualization(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert (
        cfg.cache.generated_samples_cache_path is not None
    ), "cfg.cache.generated_samples_cache_path is not specified for latent caching!"

    generated_samples_cache_path = Path(cfg.cache.generated_samples_cache_path)

    height_maps_feature_name = RasterFeatureBuilder().get_feature_unique_name()
    non_ground_feature_name = VectorFeatureBuilder().get_feature_unique_name()

    sample_paths = sorted(
        split_generated_sample_paths(
            generated_samples_cache_path,
            feature_names=[height_maps_feature_name, non_ground_feature_name],
        )
    )

    assert len(sample_paths) == cfg.cache.generated_samples_cache_size

    # Group paths by class label
    label_to_paths = defaultdict(list)
    for path in sample_paths:
        label = path.parent.name
        label_to_paths[label].append(path)

    # Sample 50 from each class
    seed = 0
    random.seed(seed)
    sampled_paths = {label: random.sample(paths, min(len(paths), 50)) for label, paths in label_to_paths.items()}

    all_sampled = sampled_paths["low"] + sampled_paths["medium"] + sampled_paths["high"]

    lvae_config = LVAEConfig()
    storing_mechanism = FeatureCachePickle()

    for i, sample_path in enumerate(all_sampled):

        generated_sample_label: str = sample_path.parent.name

        save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
        save_path.mkdir(parents=True, exist_ok=True)

        raster_path = sample_path / height_maps_feature_name
        vector_path = sample_path / non_ground_feature_name

        raster_gen = storing_mechanism.load_computed_feature_from_folder(raster_path, Raster)
        primitive_vector_gen = storing_mechanism.load_computed_feature_from_folder(vector_path, PrimitiveVector)

        meshes, _ = make_3D_scene(
            raster=raster_gen,
            primitive_vector=primitive_vector_gen,
            lvae_config=lvae_config,
        )
        save_screenshot(
            meshes["all_meshes"],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{generated_sample_label}_{i}.png",
        )

        # Open3D Visualization
        # normal_frame = o3d.geometry.TriangleMesh.create_coordinate_frame(size=3.0)
        # o3d.visualization.draw_geometries(meshes["all_meshes"] + [normal_frame], window_name=f"{generated_sample_label}")
