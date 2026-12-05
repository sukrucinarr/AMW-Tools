import numpy as np
import open3d as o3d
from typing import Optional, Type

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.preprocessing.experiments.sample import Sample
from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.raster_feature import (
    Raster,
    RasterIndex,
    RasterElement,
    GROUND_PRIMITIVES,
)
from pritti.preprocessing.raw_feature_processing import create_mesh_from_object


def is_close_primitive(object_vertices, config):
    x_coords = object_vertices[:, 0]
    y_coords = object_vertices[:, 1]

    front_extent = config.grid_shape[0] * config.voxel_size
    side_extent = (config.grid_shape[1] / 2) * config.voxel_size
    offset = config.voxel_size / 2

    # Check if any point is within the frame bounds
    for x, y in zip(x_coords, y_coords):
        if offset <= x <= (front_extent - offset) and (-side_extent + offset) <= y <= (side_extent - offset):
            return True
    return False


def find_primitive(window_objects, primitive):
    visible_object_indices = []
    for obj_i, obj in enumerate(window_objects):
        if obj.name == primitive:
            visible_object_indices.append(obj_i)
    return visible_object_indices


def create_birds_eye_height_map(scene):

    config = LVAEConfig()
    pixel_height, pixel_width = config.pixel_frame
    height_map = np.full((pixel_height, pixel_width), np.nan)  # Initialize with np.nan for empty space

    # Compute the world coordinates of the rays
    front_extent = config.grid_shape[0] * config.voxel_size
    side_extent = (config.grid_shape[1] / 2) * config.voxel_size
    offset = config.voxel_size / 2

    x = np.linspace(offset, front_extent - offset, config.grid_shape[0], endpoint=True)
    y = np.linspace(-side_extent + offset, side_extent - offset, config.grid_shape[1], endpoint=True)
    xv, yv = np.meshgrid(x, y)

    # Prepare the ray origins (above the scene) and directions (downward in +z)
    ray_height = -side_extent
    ray_origins = np.stack([xv, yv, np.full_like(xv, ray_height)], axis=-1).reshape(-1, 3)
    ray_directions = np.array([0, 0, 1], dtype=np.float32).reshape(1, 3).repeat(ray_origins.shape[0], axis=0)

    # Combine origins and directions into a single tensor
    rays = np.hstack((ray_origins, ray_directions))

    # Convert to Open3D Tensor
    rays_tensor = o3d.core.Tensor(rays, dtype=o3d.core.Dtype.Float32)

    # Cast rays from above the scene
    ans = scene.cast_rays(rays_tensor)

    # Extract t_hit (distance along the ray) and filter valid hits
    t_hit = ans["t_hit"].numpy()
    valid_mask = np.isfinite(t_hit)

    # Calculate hit points: hit_point = ray_origin + t_hit * ray_direction
    hit_points = ray_origins[valid_mask] + ray_directions[valid_mask] * t_hit[valid_mask, np.newaxis]

    # Scale hit points' (x, y) to pixel coordinates
    pixel_size = front_extent / pixel_height
    x_pixel = ((hit_points[:, 1] / pixel_size) + (pixel_width / 2)).astype(int)
    y_pixel = ((-hit_points[:, 0] / pixel_size) + pixel_height).astype(int)

    # Clip the coordinates to stay within the pixel grid
    x_pixel = np.clip(x_pixel, 0, pixel_width - 1)
    y_pixel = np.clip(y_pixel, 0, pixel_height - 1)

    # Fill the height map with the z-values of the hit points
    height_map[y_pixel, x_pixel] = hit_points[:, 2]

    mask = np.isnan(height_map)  # 1: NaN, 0: valid

    return height_map, mask


class RasterFeatureBuilder(AbstractFeatureBuilder):

    def __init__(self) -> None:
        """
        Initializes RasterFeatureBuilder.
        """

    @classmethod
    def get_feature_type(cls) -> Type[AbstractFeature]:
        """Inherited, see superclass."""
        return Raster

    @classmethod
    def get_feature_unique_name(cls) -> str:
        """Inherited, see superclass."""
        return "ground_raster"

    def get_features_from_sample(self, sample: Sample) -> Optional[AbstractFeature]:
        """Inherited, see superclass."""

        config = LVAEConfig()
        pixel_height, pixel_width = config.pixel_frame
        height_maps = np.zeros((pixel_height, pixel_width, RasterIndex.size()), dtype=np.float32)
        masks = np.zeros((pixel_height, pixel_width, RasterIndex.size()), dtype=bool)

        transform_world_to_imu = np.linalg.inv(sample.transform_imu_to_world)

        # Initialize the window objects
        window_objects = []
        window_objects_faces = []
        window_objects_vertices = []

        # Iterate over all objects and check if they can be added to the window
        for object in sample.objects:

            # If object is dynamic and doesn't appear in this frame, then skip
            if object.timestamp != -1 and object.timestamp != sample.frame_id:
                continue

            # Only adding ground primitives
            if object.name not in GROUND_PRIMITIVES:
                continue

            # Find the object's vertices and center coordinates with respect to IMU
            transform_local_to_world = object.transform_LW  # 4*4
            transform_final = np.dot(transform_world_to_imu, transform_local_to_world)
            R = transform_final[:3, :3]
            T = transform_final[:3, 3]
            object_vertices = np.matmul(R, object.vertices.transpose()).transpose() + T
            object_faces = object.faces

            if not is_close_primitive(object_vertices, config):
                continue

            window_objects.append(object)
            window_objects_faces.append(object_faces)
            window_objects_vertices.append(object_vertices)

        # Dont' consider sample, when no primitives in frame
        if len(window_objects) == 0:
            return None

        for c, primitive in enumerate(GROUND_PRIMITIVES):
            visible_primitive_indices = find_primitive(window_objects, primitive)

            # Initialize the scene for raycasting
            scene = o3d.t.geometry.RaycastingScene()

            for i, obj_i in enumerate(visible_primitive_indices):

                obj_vertices = window_objects_vertices[obj_i]
                obj_faces = window_objects_faces[obj_i]
                color = np.array(config.colors_list[c]) / 255

                open3d_mesh = create_mesh_from_object(obj_vertices, obj_faces.astype(np.int32), color)
                scene.add_triangles(o3d.t.geometry.TriangleMesh.from_legacy(open3d_mesh))

            height_map, mask = create_birds_eye_height_map(scene)
            height_maps[..., c] = height_map
            masks[..., c] = mask

        if np.all(masks == 1):
            return None

        return Raster(
            ground=RasterElement(
                data=height_maps[..., RasterIndex.GROUND],
                mask=masks[..., RasterIndex.GROUND],
            ),
            terrain=RasterElement(
                data=height_maps[..., RasterIndex.TERRAIN],
                mask=masks[..., RasterIndex.TERRAIN],
            ),
            sidewalk=RasterElement(
                data=height_maps[..., RasterIndex.SIDEWALK],
                mask=masks[..., RasterIndex.SIDEWALK],
            ),
            parking=RasterElement(
                data=height_maps[..., RasterIndex.PARKING],
                mask=masks[..., RasterIndex.PARKING],
            ),
            road=RasterElement(
                data=height_maps[..., RasterIndex.ROAD],
                mask=masks[..., RasterIndex.ROAD],
            ),
        )
