import os
import open3d as o3d
import numpy as np
from typing import Tuple

from pritti.common.utils.utils import ensure_right_handed

import xml.etree.ElementTree as ET

from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import (
    StatesIndex,
    PrimitiveVector,
    PrimitiveVectorElement,
    get_normalization_dict,
    NON_GROUND_PRIMITIVES,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig

KITTI360_DATASET = os.getenv("KITTI360_DATASET")


def create_mesh_from_object(vertices, faces, color):
    mesh = o3d.geometry.TriangleMesh()
    mesh.vertices = o3d.utility.Vector3dVector(vertices)
    mesh.triangles = o3d.utility.Vector3iVector(faces)
    mesh.paint_uniform_color(np.array(color))
    mesh.compute_vertex_normals()
    return mesh


def parse_opencv_matrix(node):
    rows = int(node.find("rows").text)
    cols = int(node.find("cols").text)
    data = node.find("data").text.split(" ")

    mat = []
    for d in data:
        d = d.replace("\n", "")
        if len(d) < 1:
            continue
        mat.append(float(d))
    mat = np.reshape(mat, [rows, cols])
    return mat


def get_vertices_faces(object_type, shape_constraint=None):
    # Parse the XML file

    tree = ET.parse(os.path.join(KITTI360_DATASET, "data_3d_bboxes/train_full/2013_05_28_drive_0003_sync.xml"))
    root = tree.getroot()

    # Iterate through all objects to find the first matching label
    for child in root:
        if child.find("label").text == object_type:
            vertices = parse_opencv_matrix(child.find("vertices"))
            # Check shape constraint if provided
            if shape_constraint and vertices.shape != shape_constraint:
                continue
            faces = parse_opencv_matrix(child.find("faces"))
            return vertices, faces

    raise Exception(f"No {object_type} objects found with the specified constraints.")


def transform_vertices(vertices, transform):
    R = transform[:3, :3]
    T = transform[:3, 3]
    vertices = np.matmul(R, vertices.transpose()).transpose() + T
    return vertices


def get_combined_rotation_scaling_matrix(states):

    c1, c2, c3, c4, c5, c6 = (
        states[StatesIndex.C1],
        states[StatesIndex.C2],
        states[StatesIndex.C3],
        states[StatesIndex.C4],
        states[StatesIndex.C5],
        states[StatesIndex.C6],
    )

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

    # Step 5: Compute reconstructed 4x4 transformation matrix
    col_1, col_2, col_3 = (
        eigenvalues[0] * eigenvectors[:, 0],
        eigenvalues[1] * eigenvectors[:, 1],
        eigenvalues[2] * eigenvectors[:, 2],
    )
    reconstructed_combined_Rs = np.column_stack((col_1, col_2, col_3))

    return reconstructed_combined_Rs


def get_transformation_matrix(states):
    center_location_x, center_location_y, center_location_z = states[:3]

    reconstructed_combined_Rs = get_combined_rotation_scaling_matrix(states)
    center_location = np.array([center_location_x, center_location_y, center_location_z])

    transform = np.eye(4)
    transform[:3, 3] = center_location
    transform[:3, :3] = reconstructed_combined_Rs

    return transform


def raw_feature_processing(
    raster: Raster,
    primitive_vector: PrimitiveVector,
    config: LVAEConfig,
) -> Tuple[Raster, PrimitiveVector]:

    # Non-ground primitives
    states_dict, masks_dict = {}, {}

    for c, primitive in enumerate(NON_GROUND_PRIMITIVES):
        primitive_vector_element: PrimitiveVectorElement = getattr(primitive_vector, primitive)

        num_primitive_queries = config.num_queries_list[c]

        if len(primitive_vector_element.states) == 0:
            states_dict[primitive] = np.zeros((num_primitive_queries, StatesIndex.size()))
            masks_dict[primitive] = np.zeros(num_primitive_queries, dtype=bool)
            continue

        num_primitives = primitive_vector_element.states.shape[0]
        padding = True
        states = primitive_vector_element.states
        mask = primitive_vector_element.mask

        centers = states[:, StatesIndex.POINT]
        distances = np.linalg.norm(centers, axis=1)

        if num_primitives > num_primitive_queries:
            padding = False
            sorted_distance_indices = np.argsort(distances)[:num_primitive_queries]
            states = states[sorted_distance_indices]
            mask = mask[sorted_distance_indices]
            primitive_vector_element.states = states
            primitive_vector_element.mask = mask

        # Normalization
        NORMALIZATION_DICT = get_normalization_dict()
        normalized_primitive_vector_element = primitive_vector_element.normalize(
            NORMALIZATION_DICT["all"] if config.normalize_by_all else NORMALIZATION_DICT[primitive]
        )

        # Padding (Optional)
        if padding:
            padding_rows = num_primitive_queries - num_primitives
            states = np.pad(
                normalized_primitive_vector_element.states,
                ((0, padding_rows), (0, 0)),
                mode="constant",
                constant_values=0,
            )
            mask = np.pad(
                normalized_primitive_vector_element.mask,
                (0, padding_rows),
                mode="constant",
                constant_values=0,
            )
        else:
            states = normalized_primitive_vector_element.states
            mask = normalized_primitive_vector_element.mask

        states_dict[primitive] = np.array(states, dtype=np.float32)
        masks_dict[primitive] = mask

    # Create PrimitiveVector
    primitive_vector = PrimitiveVector(
        vegetation_cuboid=PrimitiveVectorElement(
            states=states_dict["vegetation_cuboid"],
            mask=masks_dict["vegetation_cuboid"],
        ),
        vegetation_ellipsoid=PrimitiveVectorElement(
            states=states_dict["vegetation_ellipsoid"],
            mask=masks_dict["vegetation_ellipsoid"],
        ),
        vehicle_big=PrimitiveVectorElement(
            states=states_dict["vehicle_big"],
            mask=masks_dict["vehicle_big"],
        ),
        vehicle_small=PrimitiveVectorElement(
            states=states_dict["vehicle_small"],
            mask=masks_dict["vehicle_small"],
        ),
        two_wheelers=PrimitiveVectorElement(
            states=states_dict["two_wheelers"],
            mask=masks_dict["two_wheelers"],
        ),
        human=PrimitiveVectorElement(
            states=states_dict["human"],
            mask=masks_dict["human"],
        ),
        construction_big=PrimitiveVectorElement(
            states=states_dict["construction_big"],
            mask=masks_dict["construction_big"],
        ),
        construction_small=PrimitiveVectorElement(
            states=states_dict["construction_small"],
            mask=masks_dict["construction_small"],
        ),
        pole=PrimitiveVectorElement(
            states=states_dict["pole"],
            mask=masks_dict["pole"],
        ),
        traffic_control=PrimitiveVectorElement(
            states=states_dict["traffic_control"],
            mask=masks_dict["traffic_control"],
        ),
        object=PrimitiveVectorElement(
            states=states_dict["object"],
            mask=masks_dict["object"],
        ),
    )

    raster_norm = raster.clone().normalize()
    # raster_norm = raster.normalize()

    return raster_norm, primitive_vector


vertices_and_faces = {
    "ellipsoid": get_vertices_faces("vegetation", shape_constraint=(63, 3)),
    "box": get_vertices_faces("car"),
}
