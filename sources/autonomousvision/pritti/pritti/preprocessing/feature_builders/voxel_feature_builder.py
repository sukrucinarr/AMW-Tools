from typing import Optional, Type
from pathlib import Path
import cv2
import os
import numpy as np
import open3d as o3d
import trimesh


from pritti.common.features.abstract_feature import AbstractFeature
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.common.features.raster_feature import Raster, RasterIndex
from pritti.common.features.voxel_feature import VoxelGrid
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
from pritti.common.visualization.dummy import get_open3d_geometries_dict_from_vector
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig

PRITTI_CACHE_ROOT = os.getenv("PRITTI_CACHE_ROOT")


def get_voxel_coords(grid_shape, voxel_size, voxel_z_offset):

    front_extent = grid_shape[0] * voxel_size
    side_extent = (grid_shape[1] / 2) * voxel_size
    height_extent = grid_shape[2] * voxel_size
    offset = voxel_size / 2

    # Create the 3D voxel grid, where each field will contain the (x, y, z) coordinates
    # We use np.meshgrid to create coordinate grids for x, y, and z
    endpoint = True
    x = np.linspace(offset, front_extent - offset, grid_shape[0], endpoint=endpoint)
    y = np.linspace(-side_extent + offset, side_extent - offset, grid_shape[1], endpoint=endpoint)
    z = np.linspace(voxel_z_offset - height_extent, voxel_z_offset, grid_shape[2], endpoint=endpoint)

    # Create a meshgrid of the coordinates
    X, Y, Z = np.meshgrid(x, y, z, indexing="ij")

    # Stack the coordinate arrays into the desired shape (grid_shape[0], grid_shape[1], grid_shape[2], 3)
    voxel_grid = np.stack((X, Y, Z), axis=-1)

    return voxel_grid


def height_map_to_voxel_grid(height_map, label_map, config: LVAEConfig):

    if height_map.shape[0] != config.grid_shape[0]:
        height_map = cv2.resize(
            height_map,
            (config.grid_shape[0], config.grid_shape[1]),
            interpolation=cv2.INTER_NEAREST,
        )
        label_map = cv2.resize(
            label_map,
            (config.grid_shape[0], config.grid_shape[1]),
            interpolation=cv2.INTER_NEAREST,
        )

    voxel_grid = np.zeros(config.grid_shape, dtype=np.int32)

    height_extent = config.grid_shape[2] * config.voxel_size
    z_min = config.voxel_z_offset - height_extent
    z_max = config.voxel_z_offset
    z_levels = np.linspace(z_min, z_max, config.grid_shape[2], endpoint=True)

    # Iterate over the height map to populate the voxel grid
    for y in range(height_map.shape[0]):
        for x in range(height_map.shape[1]):
            z_value = height_map[y, x]
            label = label_map[y, x]

            if not z_min <= z_value:
                continue

            if np.isnan(z_value):
                continue

            # Find the Z index in the voxel grid that corresponds to this height
            z_index = np.searchsorted(z_levels, z_value, side="right") - 1
            z_index = np.clip(z_index, 0, config.grid_shape[2] - 1)

            voxel_grid[y, x, z_index] = label

    return np.flip(voxel_grid, axis=0)


class VoxelFeatureBuilder(AbstractFeatureBuilder):

    def __init__(self) -> None:
        """
        Initializes VoxelFeatureBuilder.
        """

    @classmethod
    def get_feature_type(cls) -> Type[AbstractFeature]:
        """Inherited, see superclass."""
        return VoxelGrid

    @classmethod
    def get_feature_unique_name(cls) -> str:
        """Inherited, see superclass."""
        return "voxel_grid"

    def get_features_from_sample(self, sample: Sample) -> Optional[AbstractFeature]:

        config = LVAEConfig()

        sample_path = sample.get_sample_path()
        sample_path = (
            Path(PRITTI_CACHE_ROOT) / "autoencoder_cache" / sample_path
        )  # TODO: Take somehow the autoencoder_cache_path

        storing_mechanism = FeatureCachePickle()

        non_ground_feature_name = VectorFeatureBuilder().get_feature_unique_name()
        non_ground_feature_type = VectorFeatureBuilder().get_feature_type()
        non_ground_feature_path = sample_path / f"{non_ground_feature_name}.gz"
        if not non_ground_feature_path.exists():
            return None

        height_maps_feature_name = RasterFeatureBuilder().get_feature_unique_name()
        height_maps_feature_type = RasterFeatureBuilder().get_feature_type()
        height_maps_feature_path = sample_path / f"{height_maps_feature_name}.gz"
        if not height_maps_feature_path.exists():
            return None

        non_ground_primitive_vector = storing_mechanism.load_computed_feature_from_folder(
            non_ground_feature_path, non_ground_feature_type
        )

        raster = storing_mechanism.load_computed_feature_from_folder(height_maps_feature_path, height_maps_feature_type)

        ground_voxel_grid = get_ground_voxel_grid(raster, config)
        non_ground_voxel_grid = get_non_ground_voxel_grid(non_ground_primitive_vector, config)
        combined_voxel_grid = combine_voxel_grids(ground_voxel_grid, non_ground_voxel_grid)

        return combined_voxel_grid


def get_non_ground_voxel_grid(primitive_vector: PrimitiveVector, config: LVAEConfig) -> VoxelGrid:

    voxel_coords = get_voxel_coords(config.grid_shape, config.voxel_size, config.voxel_z_offset)
    voxel_grid = VoxelGrid(data=np.zeros(voxel_coords.shape[:-1], dtype=int))

    query_points = o3d.core.Tensor(voxel_coords, dtype=o3d.core.Dtype.Float32)

    open3d_geometries_dict = get_open3d_geometries_dict_from_vector(primitive_vector, config)

    for idx, mesh_list in enumerate(open3d_geometries_dict.values()):
        if len(mesh_list) > 0:
            intersection = None
            for mesh in mesh_list:

                if intersection is None:
                    intersection = trimesh.Trimesh(
                        vertices=np.asarray(mesh.vertices),
                        faces=np.asarray(mesh.triangles),
                    )
                else:
                    trimesh_mesh = trimesh.Trimesh(
                        vertices=np.asarray(mesh.vertices),
                        faces=np.asarray(mesh.triangles),
                    )
                    try:
                        intersection = intersection.union(trimesh_mesh, check_volume=False)
                    except ValueError:
                        continue

            combined_mesh_o3d = o3d.geometry.TriangleMesh(
                o3d.utility.Vector3dVector(intersection.vertices),
                o3d.utility.Vector3iVector(intersection.faces),
            )

            scene = o3d.t.geometry.RaycastingScene()
            mesh_old = o3d.t.geometry.TriangleMesh.from_legacy(combined_mesh_o3d)
            scene.add_triangles(mesh_old)

            occupancy = scene.compute_occupancy(query_points).numpy()
            voxel_grid.data[occupancy > 0] = idx + (RasterIndex.size() + 1)

    return voxel_grid


def get_ground_voxel_grid(raster: Raster, config: LVAEConfig) -> VoxelGrid:

    composite_height_maps, _, composite_label_map = raster.compose_height_maps(config=config)

    voxel_grid = height_map_to_voxel_grid(composite_height_maps, composite_label_map, config)

    return VoxelGrid(data=voxel_grid)


def combine_voxel_grids(ground_voxel_grid: VoxelGrid, non_ground_voxel_grid: VoxelGrid) -> VoxelGrid:

    assert ground_voxel_grid.data.shape == non_ground_voxel_grid.data.shape, "Voxel grids must have the same shape"

    non_ground_mask = non_ground_voxel_grid.data > 0
    combined_voxel_grid_data = np.where(non_ground_mask, non_ground_voxel_grid.data, ground_voxel_grid.data)

    return VoxelGrid(data=combined_voxel_grid_data)
