import os
import gc
import uuid
import logging
import itertools
import numpy as np
import open3d as o3d

from pathlib import Path
from typing import List, Dict, Union
from omegaconf import DictConfig
from scipy.ndimage import binary_fill_holes, grey_dilation

from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.raster_feature import Raster
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.multithreading.worker_pool import WorkerPool
from pritti.common.multithreading.worker_utils import worker_map
from pritti.common.visualization.dummy import (
    add_primitive_vector_element,
    get_open3d_mesh,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)

KITTI360_DATASET = Path(os.getenv("KITTI360_DATASET"))

logger = logging.getLogger(__name__)


def split_generated_sample_paths(cache_path: Path, feature_names: List[str]) -> List[Path]:

    sample_paths: List[Path] = []

    for sequence_path in cache_path.iterdir():
        for sample_path in sequence_path.iterdir():
            has_features = [(sample_path / f"{feature_name}.gz").is_file() for feature_name in feature_names]

            if all(has_features):
                sample_paths.append(sample_path)

    return sample_paths


def get_boundary_edges(faces):

    tri = np.asarray(faces)

    # Handle empty
    if tri.size == 0:
        return np.empty((0, 2), dtype=np.int64)

    # If a single triangle like [i0,i1,i2], reshape to (1,3)
    if tri.ndim == 1:
        if tri.size % 3 != 0:
            raise ValueError(f"Expected a multiple of 3 indices, got {tri.size}. faces={faces}")
        tri = tri.reshape(-1, 3)

    if tri.shape[1] != 3:
        raise ValueError(f"faces must be (N,3), got {tri.shape}")

    tri = tri.astype(np.int64, copy=False)

    # Extract all edges from triangles
    edges = np.vstack(
        [
            np.sort(tri[:, [0, 1]], axis=1),  # Edge v0 -> v1
            np.sort(tri[:, [1, 2]], axis=1),  # Edge v1 -> v2
            np.sort(tri[:, [2, 0]], axis=1),  # Edge v2 -> v0
        ]
    )

    uniq, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = uniq[counts == 1]
    return boundary


def extrude_downward(vertices, faces, vertex_colors, vertex_labels, extrusion_height=10.0):
    v = np.asarray(vertices, dtype=float)

    # Reshape faces
    f = np.asarray(faces)
    if f.size == 0:
        return (
            v,
            f.reshape(0, 3).astype(np.int64),
            np.asarray(vertex_colors),
            np.asarray(vertex_labels),
        )
    if f.ndim == 1:
        if f.size % 3 != 0:
            raise ValueError(f"faces has {f.size} indices; not divisible by 3")
        f = f.reshape(-1, 3)
    elif f.ndim != 2 or f.shape[1] != 3:
        raise ValueError(f"faces must be (N,3), got {f.shape}")
    f = f.astype(np.int64, copy=False)

    boundary_edges = get_boundary_edges(f)  # (B,2)
    if boundary_edges.size == 0:
        # Closed mesh: nothing to extrude on the boundary
        return v, f, np.asarray(vertex_colors), np.asarray(vertex_labels)

    boundary_vertices = np.unique(boundary_edges.flatten()).astype(np.int64)

    # Lower the boundary vertices (down = +Z)
    v_ex = v.copy()
    v_ex[boundary_vertices, 2] += extrusion_height

    # Append new (lowered) boundary vertices
    new_vertex_indices = np.arange(len(v), len(v) + len(boundary_vertices), dtype=np.int64)
    v_updated = np.vstack([v, v_ex[boundary_vertices]])

    # Map old boundary -> new extruded index
    vmap = {int(old): int(new) for old, new in zip(boundary_vertices, new_vertex_indices)}

    # Side faces
    new_faces_list = []
    for v1, v2 in boundary_edges:
        nv1, nv2 = vmap[int(v1)], vmap[int(v2)]
        new_faces_list.append([int(v1), int(v2), nv2])
        new_faces_list.append([int(v1), nv2, nv1])

    # Ensure (0,3) when empty
    new_faces_arr = np.asarray(new_faces_list, dtype=np.int64).reshape(-1, 3)
    f_updated = np.vstack([f, new_faces_arr]) if new_faces_arr.size else f

    vc = np.asarray(vertex_colors)
    vl = np.asarray(vertex_labels)
    vc_updated = np.vstack([vc, vc[boundary_vertices]]) if vc.size else vc
    vl_updated = np.concatenate([vl, vl[boundary_vertices]]) if vl.size else vl

    return v_updated, f_updated, vc_updated, vl_updated


def height_map_to_mesh(config: LVAEConfig, height_map, color_map, label_map):
    pixel_height, pixel_width = height_map.shape
    front_extent = config.grid_shape[0] * config.voxel_size
    pixel_size = front_extent / pixel_height

    # Create a list to hold vertex data and a dictionary to map pixel indices to vertex indices
    vertices = []
    vertex_colors = []
    vertex_labels = []
    pixel_to_vertex_index = {}

    # Loop through each row and column of the height map
    for y in range(pixel_height):
        for x in range(pixel_width):
            # Calculate x and y world coordinates based on pixel position
            x_coordinate = (pixel_height * pixel_size) - (y * pixel_size)
            y_coordinate = (x * pixel_size) - (pixel_width * pixel_size) / 2
            z_coordinate = height_map[y, x]

            if np.isnan(z_coordinate):
                continue

            vertex_index = len(vertices)
            vertices.append((x_coordinate, y_coordinate, z_coordinate))
            vertex_colors.append(color_map[y, x])
            vertex_labels.append(label_map[y, x])
            pixel_to_vertex_index[(y, x)] = vertex_index  # Map pixel to vertex index

    if len(vertices) < 3:
        return (
            np.empty((0, 3), dtype=np.float32),  # vertices
            np.empty((0, 3), dtype=np.int32),  # faces
            np.empty((0, 3), dtype=np.float32),  # vertex_colors
            np.empty((0, 1), dtype=np.int32),  # vertex_labels
        )

    # Create faces for the triangles
    faces = []

    # Loop through each row and column of the height map to create vertices and faces
    for y in range(pixel_height - 1):
        for x in range(pixel_width - 1):
            # Retrieve available vertex indices from the pixel-to-vertex index map
            v0 = pixel_to_vertex_index.get((y, x))
            v1 = pixel_to_vertex_index.get((y, x + 1))
            v2 = pixel_to_vertex_index.get((y + 1, x))
            v3 = pixel_to_vertex_index.get((y + 1, x + 1))

            # Form triangles based on available vertices (need at least three points to form a triangle)
            if v0 is not None and v1 is not None and v2 is not None:
                faces.append([v0, v2, v1])
            if v1 is not None and v2 is not None and v3 is not None:
                faces.append([v1, v2, v3])

    vertices = np.array(vertices)
    vertex_colors = np.array(vertex_colors)
    vertex_labels = np.array(vertex_labels)
    vertex_labels = vertex_labels[:, np.newaxis]
    faces = np.array(faces)

    return vertices, faces, vertex_colors, vertex_labels


def fill_composite_maps(
    height_map: np.ndarray,
    label_map: np.ndarray,
    color_list: list,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:

    # Identify interior NaN mask
    nan_mask = np.isnan(height_map)
    valid_mask = ~nan_mask
    filled_mask = binary_fill_holes(valid_mask)
    interior_mask = filled_mask & nan_mask

    # Fill height and label maps via dilation
    filled_labels = label_map.copy()
    while np.any(filled_labels[interior_mask] == 0):
        dilated = grey_dilation(filled_labels, size=(3, 3))
        filled_labels[interior_mask] = dilated[interior_mask]

    filled_height = height_map.copy()
    for _ in range(10):
        nan_mask_iter = np.isnan(filled_height)
        if not np.any(nan_mask_iter & interior_mask):
            break
        dilated = grey_dilation(np.nan_to_num(filled_height, nan=0.0), size=(3, 3))
        filled_height[interior_mask] = dilated[interior_mask]

    # Rebuild color map from filled labels
    h, w = filled_labels.shape
    filled_color_map = np.zeros((h, w, 3), dtype=np.float32)
    for idx, color in enumerate(color_list):
        filled_color_map[filled_labels == idx + 1] = np.array(color) / 255.0

    return filled_height, filled_labels, filled_color_map


def make_3D_scene(
    raster: Raster,
    primitive_vector: PrimitiveVector,
    lvae_config: LVAEConfig,
    translation_offset: np.ndarray = np.array([0, 0, 0]),
    extrude: bool = False,
):
    objects_layout_dict = {"objs": []}

    composite_height_map, _, composite_label_map = raster.compose_height_maps(lvae_config)

    # Remove holes
    filled_height_map, filled_label_map, filled_color_map = fill_composite_maps(
        composite_height_map, composite_label_map, lvae_config.colors_list
    )
    is_all_nan = np.isnan(filled_height_map).all()

    if not is_all_nan:
        (
            ground_imu_vertices,
            ground_faces,
            ground_vertex_colors,
            ground_vertex_labels,
        ) = height_map_to_mesh(lvae_config, filled_height_map, filled_color_map, filled_label_map)
        if ground_imu_vertices.shape[0] == 0:
            ground_mesh = o3d.geometry.TriangleMesh()
        else:
            ground_imu_vertices += translation_offset[np.newaxis, :]
            if extrude:
                (
                    ground_imu_vertices,
                    ground_faces,
                    ground_vertex_colors,
                    ground_vertex_labels,
                ) = extrude_downward(
                    ground_imu_vertices,
                    ground_faces,
                    ground_vertex_colors,
                    ground_vertex_labels,
                )
            ground_vertex_labels = ground_vertex_labels - 1
            # ground_vertex_names = np.vectorize(RasterIndex.get_name)(ground_vertex_labels)

            assert len(ground_imu_vertices) == len(ground_vertex_colors) == len(ground_vertex_labels)

            ground_mesh = get_open3d_mesh(ground_imu_vertices, ground_faces, ground_vertex_colors)

            ground_layout_dict = {
                "vertices": ground_imu_vertices,
                "faces": ground_faces,
                "vertex_colors": ground_vertex_colors,
                "vertex_labels": ground_vertex_labels,
                "name": "ground",
                "transform": np.eye(4),
            }
            objects_layout_dict["objs"].append(ground_layout_dict)
    else:
        ground_mesh = o3d.geometry.TriangleMesh()

    non_ground_meshes = []
    primitive_vector_translated = primitive_vector.translate(translation_offset)
    for idx, element in enumerate(NON_GROUND_PRIMITIVES):
        element_dataclass = getattr(primitive_vector_translated, element)
        meshes, object_layouts = add_primitive_vector_element(element, idx, element_dataclass, lvae_config)
        non_ground_meshes.append(meshes)
        for object_layout_dict in object_layouts:
            objects_layout_dict["objs"].append(object_layout_dict)
    non_ground_meshes = list(itertools.chain.from_iterable(non_ground_meshes))

    all_meshes = non_ground_meshes + [ground_mesh]
    meshes_dict = {
        "all_meshes": all_meshes,
        "non_ground_meshes": non_ground_meshes,
        "ground_mesh": ground_mesh,
    }

    return meshes_dict, objects_layout_dict


def run_layouts_caching(cfg: DictConfig, worker: WorkerPool) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert (
        cfg.cache.generated_samples_cache_path is not None
    ), "cfg.cache.generated_samples_cache_path is not specified for layouts caching!"

    generated_samples_cache_path = Path(cfg.cache.generated_samples_cache_path)

    raster_feature_name = RasterFeatureBuilder.get_feature_unique_name()
    vector_feature_name = VectorFeatureBuilder.get_feature_unique_name()

    target_paths = split_generated_sample_paths(
        generated_samples_cache_path,
        feature_names=[raster_feature_name, vector_feature_name],
    )

    data_points = [
        {
            "raster_path": target_path / raster_feature_name,
            "vector_path": target_path / vector_feature_name,
            "cfg": cfg,
        }
        for target_path in target_paths
    ]

    logger.info("Starting caching of %s generated 3D layouts...", str(len(data_points)))

    _ = worker_map(worker, layouts_caching, data_points)
    logger.info("Completed generated height maps extrusion!")

    return None


def layouts_caching(args: List[Dict[str, Union[Path, DictConfig]]]) -> None:
    """
    Process and cache a single sample.
    :param sample: Dictionary containing frame and object information for a single frame.
    """

    def layouts_caching_internal(
        args: List[Dict[str, Union[Path, DictConfig]]],
    ) -> None:

        thread_id = str(uuid.uuid4())

        raster_paths: List[Path] = [a["raster_path"] for a in args]
        vector_paths: List[Path] = [a["vector_path"] for a in args]
        cfg: DictConfig = args[0]["cfg"]
        lvae_config: LVAEConfig = LVAEConfig()

        storing_mechanism = FeatureCachePickle()

        logger.info(f"Extracted {len(raster_paths)} scenarios for thread_id={thread_id}")

        for idx, (raster_path, vector_path) in enumerate(zip(raster_paths, vector_paths)):
            logger.info(f"Processing scenario {idx + 1} / {len(raster_paths)} in thread_id={thread_id}")

            sample_id: str = raster_path.parent.name
            sequence_name: str = raster_path.parent.parent.name

            raster = storing_mechanism.load_computed_feature_from_folder(raster_path, Raster)
            primitive_vector = storing_mechanism.load_computed_feature_from_folder(vector_path, PrimitiveVector)

            _, layout_dict = make_3D_scene(
                raster=raster,
                primitive_vector=primitive_vector,
                lvae_config=lvae_config,
            )
            layout_dict["type"] = "generated"
            layout_dict["poses"] = np.tile(np.eye(4), (1, 1, 1))

            # Save the layout dictionary for this frame
            output_path = Path(cfg.output_dir) / "layout_cache" / sequence_name / sample_id / "layout.npy"
            output_path.parent.mkdir(parents=True, exist_ok=True)
            np.save(output_path, layout_dict)

            logger.info(
                "Saved layout for generated sample %d of sequence '%s' at '%s'.",
                int(sample_id),
                sequence_name,
                output_path,
            )

        logger.info(f"Finished processing scenarios for thread_id={thread_id}")
        return

    result = layouts_caching_internal(args)

    # Force a garbage collection to clean up any unused resources
    gc.collect()

    return result
