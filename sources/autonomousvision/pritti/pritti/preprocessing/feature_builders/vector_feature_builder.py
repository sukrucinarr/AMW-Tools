from typing import Optional, Type

import numpy as np

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveVectorElement,
    NON_GROUND_PRIMITIVES,
)
from pritti.common.features.raster_feature import GROUND_PRIMITIVES
from pritti.preprocessing.experiments.sample import Sample
from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig

category2primitives = {
    "ground": ["ground"],
    "terrain": ["terrain"],
    "sidewalk": ["sidewalk"],
    "parking": ["parking"],
    "road": ["road"],
    "vegetation_cuboid": ["vegetation"],
    "vegetation_ellipsoid": ["vegetation"],
    "vehicle_big": ["truck", "bus"],
    "vehicle_small": ["car", "trailer", "unknownVehicle"],
    "two_wheelers": ["motorcycle", "bicycle"],
    "human": ["rider", "pedestrian"],
    "construction_big": ["building", "garage", "unknownConstruction"],
    "construction_small": ["wall", "fence", "guardrail", "gate"],
    "pole": ["smallPole", "bigPole"],
    "traffic_control": ["trafficLight", "trafficSign", "lamp"],
    "object": ["trashbin", "box", "unknownObject"],
}


def is_close_primitive(object_center, config):
    front_extent = config.grid_shape[0] * config.voxel_size
    side_extent = (config.grid_shape[1] / 2) * config.voxel_size
    offset = config.voxel_size / 2

    within_x_bounds = (object_center[0] >= offset) and (object_center[0] <= front_extent - offset)
    within_y_bounds = (object_center[1] >= -side_extent + offset) and (object_center[1] <= side_extent - offset)
    within_z_bounds = (object_center[2] >= -side_extent + offset) and (object_center[2] <= side_extent - offset)
    is_close = within_x_bounds and within_y_bounds and within_z_bounds
    return is_close


def find_primitive(window_objects, primitive):
    primitive_names = category2primitives[primitive]
    expected_shape = (63, 3) if "ellipsoid" in primitive else (8, 3)

    visible_object_indices = []
    for obj_i, obj in enumerate(window_objects):
        if obj.name in primitive_names and obj.vertices.shape == expected_shape:
            visible_object_indices.append(obj_i)
    return visible_object_indices


def decompose_combined_Rs(combined_Rs):
    pure_R = combined_Rs.copy()
    sx = np.linalg.norm(combined_Rs[:, 0])
    sy = np.linalg.norm(combined_Rs[:, 1])
    sz = np.linalg.norm(combined_Rs[:, 2])
    pure_R[:, 0] *= 1.0 / sx
    pure_R[:, 1] *= 1.0 / sy
    pure_R[:, 2] *= 1.0 / sz
    return sx, sy, sz, pure_R[:, 0], pure_R[:, 1], pure_R[:, 2]


def is_positive_definite(S):
    eigenvalues = np.linalg.eigvalsh(S)
    return np.all(eigenvalues > 0)


def get_cholesky_parameters(combined_Rs):

    lambda_1, lambda_2, lambda_3, v_1, v_2, v_3 = decompose_combined_Rs(combined_Rs)

    # if not all(l > 0 for l in [lambda_1, lambda_2, lambda_3]):
    # raise ValueError("One or more eigenvalues (scaling factors) are not strictly positive")

    V = np.column_stack((v_1, v_2, v_3))
    L = np.diag((lambda_1, lambda_2, lambda_3))
    S = V @ L @ V.T

    # if not is_positive_definite(S):
    # raise ValueError("S is not positive definite")

    C = np.linalg.cholesky(S)

    # Get the indices of the lower triangular elements
    lower_tri_indices = np.tril_indices(3)

    # Extract the lower triangular elements
    c1, c2, c3, c4, c5, c6 = C[lower_tri_indices]

    return c1, c2, c3, c4, c5, c6


class VectorFeatureBuilder(AbstractFeatureBuilder):

    def __init__(self) -> None:
        """
        Initializes NonGroundFeatureBuilder.
        """

    @classmethod
    def get_feature_type(cls) -> Type[AbstractFeature]:
        """Inherited, see superclass."""
        return PrimitiveVector

    @classmethod
    def get_feature_unique_name(cls) -> str:
        """Inherited, see superclass."""
        return "objects_vector"

    def get_features_from_sample(self, sample: Sample) -> Optional[AbstractFeature]:
        """Inherited, see superclass."""

        config = LVAEConfig()

        transform_world_to_imu = np.linalg.inv(sample.transform_imu_to_world)

        # Initialize the window objects, their vertices, and centers
        window_objects = []
        window_objects_vertices = []
        window_objects_centers = []
        window_objects_transformation_matrices = []

        # Iterate over all objects and check if they can be added to the window
        for object in sample.objects:

            # If object is dynamic and doesn't appear in this frame, then skip
            if object.timestamp != -1 and object.timestamp != sample.frame_id:
                continue

            # Only adding non-ground primitives
            if object.name in GROUND_PRIMITIVES:
                continue

            # Find the object's vertices and center coordinates with respect to IMU
            transform_local_to_world = object.transform_LW  # 4*4
            transform_final = np.dot(transform_world_to_imu, transform_local_to_world)
            R = transform_final[:3, :3]
            T = transform_final[:3, 3]
            object_vertices = np.matmul(R, object.vertices.transpose()).transpose() + T
            object_center = np.mean(object_vertices, axis=0)

            if not is_close_primitive(object_center, config):
                continue

            window_objects.append(object)
            window_objects_vertices.append(object_vertices)
            window_objects_centers.append(object_center)
            window_objects_transformation_matrices.append(transform_final)

        # Dont' consider sample, when no primitives in frame
        if len(window_objects) == 0:
            return None

        states_dict, masks_dict = {}, {}
        for primitive in NON_GROUND_PRIMITIVES:
            visible_primitive_indices = find_primitive(window_objects, primitive)

            primitive_states = []
            for i, obj_i in enumerate(visible_primitive_indices):

                center_location_x, center_location_y, center_location_z = window_objects_centers[obj_i]
                transformation_matrix = window_objects_transformation_matrices[obj_i]
                combined_Rs = transformation_matrix[:3, :3]

                c1, c2, c3, c4, c5, c6 = get_cholesky_parameters(combined_Rs)

                primitive_states.append(
                    [
                        center_location_x,
                        center_location_y,
                        center_location_z,
                        c1,
                        c2,
                        c3,
                        c4,
                        c5,
                        c6,
                    ]
                )

            primitive_states = np.array(primitive_states)
            states_dict[primitive] = primitive_states
            masks_dict[primitive] = np.ones(primitive_states.shape[0], dtype=bool)

        return PrimitiveVector(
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
