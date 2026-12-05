import numpy as np

from pritti.common.features.primitive_vector_feature import (
    StatesIndex,
    PrimitiveVectorElement,
    PrimitiveIndex,
    PrimitiveVector,
    get_normalization_dict,
)
from pritti.preprocessing.raw_feature_processing import (
    get_combined_rotation_scaling_matrix,
)


def rotation_matrix_z(angle_in_degrees):
    angle_in_radians = np.deg2rad(angle_in_degrees)
    cos_theta = np.cos(angle_in_radians)
    sin_theta = np.sin(angle_in_radians)
    return np.array([[cos_theta, -sin_theta, 0], [sin_theta, cos_theta, 0], [0, 0, 1]])


def decompose_combined_Rs(combined_Rs):
    scales_vector = np.linalg.norm(combined_Rs, axis=0)
    rotation_matrix = combined_Rs / scales_vector
    return rotation_matrix, scales_vector


def scaling_augmentation(matrix, scale_factor):
    # Compute the current scaling factors
    rotation_matrix, current_scales = decompose_combined_Rs(matrix)

    # Apply the scale factor to the current scaling factors
    augmented_scales = current_scales * scale_factor

    # Update the scaling factors in the augmented matrix
    # augmented_matrix = rotation_matrix * augmented_scales

    return rotation_matrix, augmented_scales


def rotation_augmentation(matrix, rotation_degrees):
    # Get the scales and rotation matrix
    current_rotation_matrix, scales = decompose_combined_Rs(matrix)

    # Apply a small rotation around the Z-axis
    small_rotation = rotation_matrix_z(rotation_degrees)
    augmented_rotation_matrix = small_rotation @ current_rotation_matrix

    # Recombine the augmented rotation with the original scales
    # augmented_matrix = augmented_rotation_matrix * scales

    return augmented_rotation_matrix, scales


def get_cholesky_parameters(rotation_matrix, scales_vector):
    V = rotation_matrix
    L = np.diag((scales_vector[0], scales_vector[1], scales_vector[2]))
    S = V @ L @ V.T
    C = np.linalg.cholesky(S)

    # Get the indices of the lower triangular elements
    lower_tri_indices = np.tril_indices(3)

    # Extract the lower triangular elements
    c1, c2, c3, c4, c5, c6 = C[lower_tri_indices]

    return c1, c2, c3, c4, c5, c6


def vector_dropout(primitive_vector: PrimitiveVector, p: float) -> PrimitiveVector:

    for primitive in PrimitiveIndex.PRIMITIVES:

        element = getattr(primitive_vector, primitive)
        dropout_mask = np.random.choice([True, False], size=len(element.states), p=[1 - p, p])
        element_dropped = element_dropout(element, dropout_mask)
        setattr(primitive_vector, primitive, element_dropped)

    return primitive_vector


def element_dropout(element: PrimitiveVectorElement, dropout_mask: np.ndarray) -> PrimitiveVectorElement:
    """
    Random dropout of entities in vector element dataclass
    :param element: sledge vector element dataclass (e.g. lines, vehicles)
    :param p: probability of removing entity from vector element collection
    :return: augmented vector element dataclass
    """

    num_entities = len(element.states)
    if num_entities == 0:
        return element

    states = element.states[dropout_mask]
    mask = element.mask[dropout_mask]

    return PrimitiveVectorElement(states, mask)


def vector_scaling(primitive_vector: PrimitiveVector, p: float, scale_factor: float) -> PrimitiveVector:

    for primitive in PrimitiveIndex.PRIMITIVES:

        element = getattr(primitive_vector, primitive)
        scaling_mask = np.random.choice([True, False], size=len(element.states), p=[p, 1 - p])
        element_scaled = element_scaling(element, scaling_mask, scale_factor)
        setattr(primitive_vector, primitive, element_scaled)

    return primitive_vector


def element_scaling(
    element: PrimitiveVectorElement, scaling_mask: np.ndarray, scale_factors: np.ndarray
) -> PrimitiveVectorElement:
    """
    Random dropout of entities in vector element dataclass
    :param element: sledge vector element dataclass (e.g. lines, vehicles)
    :param p: probability of removing entity from vector element collection
    :return: augmented vector element dataclass
    """
    num_entities = len(element.states)
    if num_entities == 0:
        return element

    new_states = []

    for i in range(num_entities):

        # Get the current state
        state = element.states[i, :]

        if scaling_mask[i]:

            # Get the combined scaling and rotation matrix based on the current state
            combined_matrix = get_combined_rotation_scaling_matrix(state)

            # Apply scaling
            scale_factor = scale_factors[i]
            rotation_matrix, augmented_scales = scaling_augmentation(combined_matrix, scale_factor)

            # Find the new Cholesky parameters
            C1, C2, C3, C4, C5, C6 = get_cholesky_parameters(rotation_matrix, augmented_scales)

            new_states.append(
                np.array(
                    [
                        state[StatesIndex.X],
                        state[StatesIndex.Y],
                        state[StatesIndex.Z],
                        C1,
                        C2,
                        C3,
                        C4,
                        C5,
                        C6,
                    ]
                )
            )

        else:
            new_states.append(state)

    # Convert the list of new states back to a numpy array
    new_states = np.array(new_states)

    return PrimitiveVectorElement(new_states, element.mask)


def vector_rotation(primitive_vector: PrimitiveVector, p: float, rotation_degrees: float) -> PrimitiveVector:

    for primitive in PrimitiveIndex.PRIMITIVES:

        element = getattr(primitive_vector, primitive)
        rotation_mask = np.random.choice([True, False], size=len(element.states), p=[p, 1 - p])
        element_rotated = element_rotation(element, rotation_mask, rotation_degrees)
        setattr(primitive_vector, primitive, element_rotated)

    return primitive_vector


def element_rotation(
    element: PrimitiveVectorElement, rotation_mask: np.ndarray, rotation_degrees: float
) -> PrimitiveVectorElement:
    """
    Random dropout of entities in vector element dataclass
    :param element: sledge vector element dataclass (e.g. lines, vehicles)
    :param p: probability of removing entity from vector element collection
    :return: augmented vector element dataclass
    """

    num_entities = len(element.states)
    if num_entities == 0:
        return element

    new_states = []

    for i in range(num_entities):

        # Get the current state
        state = element.states[i, :]

        if rotation_mask[i]:

            # Get the combined scaling and rotation matrix based on the current state
            combined_matrix = get_combined_rotation_scaling_matrix(state)

            # Apply scaling
            augmented_rotation_matrix, scales = rotation_augmentation(combined_matrix, rotation_degrees)

            # Find the new Cholesky parameters
            C1, C2, C3, C4, C5, C6 = get_cholesky_parameters(augmented_rotation_matrix, scales)

            new_states.append(
                np.array(
                    [
                        state[StatesIndex.X],
                        state[StatesIndex.Y],
                        state[StatesIndex.Z],
                        C1,
                        C2,
                        C3,
                        C4,
                        C5,
                        C6,
                    ]
                )
            )

        else:
            new_states.append(state)

    # Convert the list of new states back to a numpy array
    new_states = np.array(new_states)

    return PrimitiveVectorElement(new_states, element.mask)


def vector_translation(primitive_vector: PrimitiveVector, p: float, translation_vector: np.array) -> PrimitiveVector:

    NORMALIZATION_DICT = get_normalization_dict()

    for primitive in PrimitiveIndex.PRIMITIVES:

        element = getattr(primitive_vector, primitive)
        translation_mask = np.random.choice([True, False], size=len(element.states), p=[p, 1 - p])
        element_translated = element_translation(
            element, translation_mask, translation_vector, NORMALIZATION_DICT[primitive]
        )
        setattr(primitive_vector, primitive, element_translated)

    return primitive_vector


def element_translation(
    element: PrimitiveVectorElement,
    translation_mask: np.ndarray,
    translation_vector: np.array,
    normalization_dict,
) -> PrimitiveVectorElement:
    """
    Apply random translation to entities in a vector element dataclass.

    :param element: PrimitiveVectorElement dataclass containing entities (e.g., lines, vehicles).
    :param p: Probability of translating an entity in the vector element collection.
    :param translation_vector: Translation vector [dx, dy, dz] to apply to each selected entity.
    :return: Augmented vector element dataclass with translated entities.
    """

    num_entities = len(element.states)
    if num_entities == 0:
        return element

    # Calculate minimum and maximum x and y world coordinates
    min_x, max_x = (
        normalization_dict["states_min"][0],
        normalization_dict["states_max"][0],
    )
    min_y, max_y = (
        normalization_dict["states_min"][1],
        normalization_dict["states_max"][1],
    )
    min_z, max_z = (
        normalization_dict["states_min"][2],
        normalization_dict["states_max"][2],
    )

    new_states = []

    for i in range(num_entities):
        # Get the current state
        state = element.states[i, :]

        if translation_mask[i]:
            # Apply the translation vector to the coordinates (X, Y, Z)
            translated_x = state[StatesIndex.X] + translation_vector[0]
            translated_y = state[StatesIndex.Y] + translation_vector[1]
            translated_z = state[StatesIndex.Z] + translation_vector[2]

            # Clip x and y coordinates to stay within bounds
            translated_x = np.clip(translated_x, min_x, max_x)
            translated_y = np.clip(translated_y, min_y, max_y)
            translated_z = np.clip(translated_z, min_z, max_z)

            translated_state = np.array(
                [
                    translated_x,
                    translated_y,
                    translated_z,
                    *state[3:],  # Keep the rest of the state unchanged
                ]
            )

            new_states.append(translated_state)
        else:
            # If not applying translation, keep the original state
            new_states.append(state)

    # Convert the list of new states back to a numpy array
    new_states = np.array(new_states)

    return PrimitiveVectorElement(new_states, element.mask)
