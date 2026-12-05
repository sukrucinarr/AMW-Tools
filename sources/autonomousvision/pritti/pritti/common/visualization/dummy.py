from typing import Any, Dict
import numpy as np
import open3d as o3d
import torch

from pyquaternion import Quaternion
from pritti.common.utils.utils import ensure_right_handed
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveVectorElement,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.raster_feature import GROUND_PRIMITIVES
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.preprocessing.raw_feature_processing import (
    get_transformation_matrix,
    transform_vertices,
    vertices_and_faces,
)


def get_open3d_mesh(vertices, faces, vertex_colors):
    mesh = o3d.geometry.TriangleMesh()
    mesh.vertices = o3d.utility.Vector3dVector(vertices)
    mesh.triangles = o3d.utility.Vector3iVector(faces)
    mesh.vertex_colors = o3d.utility.Vector3dVector(vertex_colors)
    mesh.compute_vertex_normals()
    return mesh


def get_open3d_geometries_dict_from_vector(
    primitive_vector: PrimitiveVector,
    config: LVAEConfig,
    reparameterized: bool = False,
):
    open3d_geometries_dict = {}
    for idx, element in enumerate(NON_GROUND_PRIMITIVES):
        element_dataclass = getattr(primitive_vector, element)
        open3d_geometries, _ = add_primitive_vector_element(element, idx, element_dataclass, config, reparameterized)
        open3d_geometries_dict[element] = open3d_geometries
    return open3d_geometries_dict


def get_open3d_geometries_from_vector(
    primitive_vector: PrimitiveVector,
    config: LVAEConfig,
    reparameterized: bool = False,
):
    open3d_geometries_list = []
    for idx, element in enumerate(NON_GROUND_PRIMITIVES):
        element_dataclass = getattr(primitive_vector, element)
        open3d_geometries, _ = add_primitive_vector_element(element, idx, element_dataclass, config, reparameterized)
        open3d_geometries_list.append(open3d_geometries)
    return open3d_geometries_list


def get_transformation_matrix_reparameterized(states):
    # center_location_x, center_location_y, center_location_z, sx, sy, sz, yaw, roll, pitch = states
    # r = R.from_euler('zxy', [yaw, roll, pitch])
    # rotation_matrix = r.as_matrix()

    (
        center_location_x,
        center_location_y,
        center_location_z,
        sx,
        sy,
        sz,
        quaternion,
        _,
        _,
    ) = states
    rotation_matrix = quaternion.rotation_matrix

    # Scale the rotation matrix
    transformation_matrix = rotation_matrix.copy()
    transformation_matrix[:, 0] *= sx
    transformation_matrix[:, 1] *= sy
    transformation_matrix[:, 2] *= sz

    # Combine with the center location
    translation = np.array([center_location_x, center_location_y, center_location_z])

    # Full 4x4 transformation matrix
    full_transformation = np.eye(4)
    full_transformation[:3, :3] = transformation_matrix
    full_transformation[:3, 3] = translation

    return full_transformation


def change_parameterization(primitive_states):

    center_location_x, center_location_y, center_location_z = primitive_states[:3]
    c1, c2, c3, c4, c5, c6 = primitive_states[3:]

    # Step 1: Construct lower triangular matrix
    lower_tri = np.zeros((3, 3))
    lower_tri_indices = np.tril_indices(3)
    lower_tri[lower_tri_indices] = np.array([c1, c2, c3, c4, c5, c6])

    # Step 2: Compute scatter matrix
    reconstructed_S = lower_tri @ lower_tri.T

    # Step 3: Compute eigenvalues and eigenvectors
    eigenvalues, eigenvectors = np.linalg.eig(reconstructed_S)

    # Step 4: Check for right-handed coordinate system
    eigenvectors = ensure_right_handed(eigenvectors)

    # Step 5: Compute reconstructed 3x3 combined rotation-scaling matrix
    col_1, col_2, col_3 = (
        eigenvalues[0] * eigenvectors[:, 0],
        eigenvalues[1] * eigenvectors[:, 1],
        eigenvalues[2] * eigenvectors[:, 2],
    )
    combined_Rs = np.column_stack((col_1, col_2, col_3))

    sx = np.linalg.norm(combined_Rs[:, 0])
    sy = np.linalg.norm(combined_Rs[:, 1])
    sz = np.linalg.norm(combined_Rs[:, 2])

    pure_R = combined_Rs.copy()
    pure_R[:, 0] *= 1.0 / sx
    pure_R[:, 1] *= 1.0 / sy
    pure_R[:, 2] *= 1.0 / sz

    # r = R.from_matrix(pure_R)
    # yaw, roll, pitch = r.as_euler('zxy', degrees=False)

    # new_primitive_states = np.array([center_location_x, center_location_y, center_location_z, sx, sy, sz, yaw, roll, pitch])

    # Convert the rotation matrix to a quaternion
    q = Quaternion(matrix=pure_R, atol=1e-07)  # by default the tolerance is 1e-08 which is quite small

    new_primitive_states = np.array([center_location_x, center_location_y, center_location_z, sx, sy, sz, q, -1, -1])

    return new_primitive_states


def quaternion_yaw(q: Quaternion) -> float:
    """
    Calculate the yaw angle from a quaternion.
    Note that this only works for a quaternion that represents a box in lidar or global coordinate frame.
    It does not work for a box in the camera frame.
    :param q: Quaternion of interest.
    :return: Yaw angle in radians.
    """

    # Project into xy plane.
    v = np.dot(q.rotation_matrix, np.array([1, 0, 0]))

    # Measure yaw using arctan.
    yaw = np.arctan2(v[1], v[0])

    return yaw


def reparameterize_primitive_vector(
    primitive_vector: PrimitiveVector,
):
    cloned_primitive_vector = primitive_vector.clone()
    for idx, element in enumerate(NON_GROUND_PRIMITIVES):
        element_dataclass = getattr(primitive_vector, element)
        primitive_vector_element_parameterized = reparameterize_primitive_vector_element(element_dataclass)
        setattr(cloned_primitive_vector, element, primitive_vector_element_parameterized)
    return cloned_primitive_vector


def reparameterize_primitive_vector_element(
    primitive_vector_element: PrimitiveVectorElement,
):
    cloned_element = primitive_vector_element.clone()

    reparameterized_states = []
    for states in primitive_vector_element.states:

        new_primitive_states = change_parameterization(states)
        reparameterized_states.append(new_primitive_states)

    if len(reparameterized_states) == 0:
        return cloned_element

    cloned_element.states = np.vstack(reparameterized_states)

    return cloned_element


def get_object_layout(element_type, element_idx, states, reparameterized: bool = False):
    config: LVAEConfig = LVAEConfig()
    if reparameterized:
        transformation_matrix = get_transformation_matrix_reparameterized(states)
    else:
        transformation_matrix = get_transformation_matrix(states)
    if element_type == "vegetation_ellipsoid":
        vertices, faces = vertices_and_faces["ellipsoid"]
    else:
        vertices, faces = vertices_and_faces["box"]
    vertices_final = transform_vertices(vertices, transformation_matrix)
    primitive_idx = element_idx + len(GROUND_PRIMITIVES)
    color = config.colors_list[primitive_idx]
    color_norm = np.array(color) / 255
    vertex_colors = np.tile(color_norm, (len(vertices_final), 1))
    vertex_labels = np.tile(primitive_idx, (len(vertices_final), 1))
    object_layout_dict = {
        "vertices": vertices_final,
        "faces": faces,
        "vertex_colors": vertex_colors,
        "vertex_labels": vertex_labels,
        "name": element_type,
        "transform": np.eye(4),
    }
    return object_layout_dict


def add_primitive_vector_element(
    element_type: str,
    element_idx: int,
    primitive_vector_element: PrimitiveVectorElement,
    config: LVAEConfig,
    reparameterized: bool = False,
):
    """
    Draws vector element on numpy RGB image.
    :param open3d_meshes: List of open3d meshes
    :param primitive_vector_element: vector element to draw
    :param config: dataclass config of autoencoder
    :param color: color helper class
    :return: tuple of numpy RGB image and element count
    """

    open3d_meshes = []
    objects_layout_dict = []

    for states, p in zip(primitive_vector_element.states, primitive_vector_element.mask):
        if type(p) is np.bool_:
            draw_element = p
        else:
            draw_element = p > config.threshold
        if not draw_element:
            continue

        object_layout_dict = get_object_layout(element_type, element_idx, states, reparameterized)
        objects_layout_dict.append(object_layout_dict)
        vertices, faces, vertex_colors = (
            object_layout_dict["vertices"],
            object_layout_dict["faces"],
            object_layout_dict["vertex_colors"],
        )
        open3d_mesh = get_open3d_mesh(vertices, faces.astype(np.int32), vertex_colors)
        open3d_meshes.append(open3d_mesh)

    return open3d_meshes, objects_layout_dict


def combine_geometries(geometries_list):
    combined_geometries = o3d.geometry.TriangleMesh()

    for geometries in geometries_list:
        for geometry in geometries:
            combined_geometries += geometry  # Use += to merge meshes

    return combined_geometries


def get_geometry_dict(geometries_list) -> Dict[str, Any]:
    combined_geometries = combine_geometries(geometries_list)

    vertices_np = np.asarray(combined_geometries.vertices)
    vertices_tensor = torch.tensor(vertices_np, dtype=torch.float).unsqueeze(0)  # Shape: [1, N, 3]

    colors_np = np.asarray(combined_geometries.vertex_colors)
    colors_tensor = torch.tensor(colors_np * 255, dtype=torch.uint8).unsqueeze(0)  # Shape: [1, N, 3]

    triangles_np = np.asarray(combined_geometries.triangles)
    triangles_tensor = torch.tensor(triangles_np, dtype=torch.int).unsqueeze(0)  # Shape: [1, M, 3]

    normals_np = np.asarray(combined_geometries.vertex_normals)
    normals = torch.tensor(normals_np, dtype=torch.int).unsqueeze(0)  # Shape: [1, M, 3]

    # Example usage of add_3d function for each scene
    geometry_dict = {
        "vertex_positions": vertices_tensor,
        "vertex_colors": colors_tensor,
        "triangle_indices": triangles_tensor,
        "vertex_normals": normals,
    }

    return geometry_dict
