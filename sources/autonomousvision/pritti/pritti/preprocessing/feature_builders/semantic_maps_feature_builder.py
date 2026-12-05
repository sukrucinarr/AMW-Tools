import os
import numpy as np
import open3d as o3d
from typing import Optional, Type
from pathlib import Path

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveVectorElement,
    PrimitiveIndex,
)
from pritti.preprocessing.experiments.sample import Sample
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.raster_feature import Raster
from pritti.common.features.image_feature import Image
from pritti.common.visualization.dummy import (
    add_primitive_vector_element,
    get_open3d_mesh,
)
from pritti.diffusion.experiments.layouts_caching import height_map_to_mesh

PRITTI_CACHE_ROOT = os.getenv("PRITTI_CACHE_ROOT")


def open3d_camera_setup(renderer, config: LVAEConfig):

    front_extent = config.grid_shape[0] * config.voxel_size
    side_extent = (config.grid_shape[1] / 2) * config.voxel_size

    camera_target = np.array([front_extent / 2, 0, 0])
    camera_position = camera_target - np.array([0, 0, 1]) * 50
    camera_up = np.array([1, 0, 0])  # X axis is the "up" direction

    renderer.scene.camera.look_at(camera_target, camera_position, camera_up)

    # Define the orthographic projection parameters
    left = -side_extent
    right = side_extent
    bottom = -front_extent / 2
    top = front_extent / 2
    near = 1
    far = 100.0

    # Set the orthographic projection
    renderer.scene.camera.set_projection(
        projection_type=o3d.visualization.rendering.Camera.Projection.Ortho,
        left=left,
        right=right,
        bottom=bottom,
        top=top,
        near=near,
        far=far,
    )
    return


def bev_semantic_rendering(
    renderer, raster: Raster, primitive_vector: PrimitiveVector, config: LVAEConfig
) -> Optional[Image]:

    material = o3d.visualization.rendering.MaterialRecord()
    material.shader = "defaultUnlit"

    # Add 3D non-ground meshes
    non_ground_primitives_meshes = []
    for i, primitive in enumerate(PrimitiveIndex.PRIMITIVES):
        primitive_vector_element: PrimitiveVectorElement = getattr(primitive_vector, primitive)
        if len(primitive_vector_element.states) == 0:
            continue
        open3d_geometries, _ = add_primitive_vector_element(
            primitive,
            i,
            primitive_vector_element,
            config,
        )

        for idx, open3d_mesh in enumerate(open3d_geometries):
            renderer.scene.add_geometry(f"{primitive}_{idx}", open3d_mesh, material)

        non_ground_primitives_meshes.append(open3d_geometries)

    if len(non_ground_primitives_meshes) == 0:
        return None

    # Add reconstructed 3D ground mesh
    composite_height_maps, composite_color_map, composite_label_map = raster.compose_height_maps(config=config)

    if np.all(np.isnan(composite_height_maps)):
        return None

    ground_imu_vertices, ground_faces, ground_vertex_colors, _ = height_map_to_mesh(
        config, composite_height_maps, composite_color_map, composite_label_map
    )
    ground_mesh = get_open3d_mesh(ground_imu_vertices, ground_faces, ground_vertex_colors)

    renderer.scene.add_geometry("ground", ground_mesh, material)

    open3d_camera_setup(renderer, config)
    rendered_image = renderer.render_to_image()
    rendered_image = np.asarray(rendered_image)
    if np.all(rendered_image == 0) or np.all(rendered_image == 255):
        return None
    rendered_image = Image(data=rendered_image)
    renderer.scene.clear_geometry()

    return rendered_image


class SemanticMapsFeatureBuilder(AbstractFeatureBuilder):

    def __init__(self) -> None:
        """
        Initializes SemanticMapsFeatureBuilder.
        """

    @classmethod
    def get_feature_type(cls) -> Type[AbstractFeature]:
        """Inherited, see superclass."""
        return Image

    @classmethod
    def get_feature_unique_name(cls) -> str:
        """Inherited, see superclass."""
        return "bev_semantic_map"

    def get_features_from_sample(self, sample: Sample) -> Optional[AbstractFeature]:
        """Inherited, see superclass."""

        config = LVAEConfig()

        sample_path = sample.get_sample_path()
        sample_path = (
            Path(PRITTI_CACHE_ROOT) / "autoencoder_cache" / sample_path
        )  # TODO: Take somehow the autoencoder_cache_path

        storing_mechanism = FeatureCachePickle()

        vector_feature_name = VectorFeatureBuilder().get_feature_unique_name()
        vector_feature_type = VectorFeatureBuilder().get_feature_type()
        vector_feature_path = sample_path / f"{vector_feature_name}.gz"
        if not vector_feature_path.exists():
            return None

        height_maps_feature_name = RasterFeatureBuilder().get_feature_unique_name()
        height_maps_feature_type = RasterFeatureBuilder().get_feature_type()
        height_maps_feature_path = sample_path / f"{height_maps_feature_name}.gz"
        if not height_maps_feature_path.exists():
            return None

        primitive_vector = storing_mechanism.load_computed_feature_from_folder(vector_feature_path, vector_feature_type)

        raster = storing_mechanism.load_computed_feature_from_folder(height_maps_feature_path, height_maps_feature_type)

        # Prepare the renderer
        pixel_height, pixel_width = config.pixel_frame
        renderer = o3d.visualization.rendering.OffscreenRenderer(pixel_width, pixel_height)
        renderer.scene.set_background([1.0, 1.0, 1.0, 1.0])
        renderer.scene.view.set_post_processing(False)

        return bev_semantic_rendering(renderer, raster, primitive_vector, config=config)
