import cv2
import numpy as np
import numpy.typing as npt

from skan import Skeleton
from skimage import morphology
from PIL import Image, ImageFilter
from typing import Union, Tuple, Optional
from pritti.diffusion.experiments.outpainting import find_translation_offset


def apply_gaussian_blur(image: npt.NDArray[np.float32], radius: int = 10) -> npt.NDArray[np.float32]:
    uint8_array = (image * 255).astype(np.uint8)
    pil_image = Image.fromarray(uint8_array, mode="L")
    blurred_image = pil_image.filter(ImageFilter.GaussianBlur(radius=radius))
    blurred_image = np.array(blurred_image, dtype=np.float32)
    return blurred_image


def skeletonize_image(image: npt.NDArray[np.float32], threshold: int = 100, padding: int = 20):

    # Extract binary mask with threshold
    binary_mask = (image < threshold).astype(np.uint8)

    # Add padding to the border (to avoid cutting off skeleton at borders)
    padded_image = cv2.copyMakeBorder(
        binary_mask,
        padding,
        padding,
        padding,
        padding,
        cv2.BORDER_REPLICATE,  # top, bottom, left, right padding
    )

    # Apply skeletonize from skimage
    skeleton = morphology.skeletonize(padded_image)

    # Remove padding & return
    h, w = image.shape
    skeleton_cropped = skeleton[padding : padding + h, padding : padding + w]
    return skeleton_cropped


def pixel_to_imu_coordinates(
    pixel_coords: npt.NDArray[np.int64],
    pixel_height: int = 256,
    pixel_width: int = 256,
    front_extent: float = 64.0,
    side_extent: float = 32.0,
):

    pixel_size_front = front_extent / pixel_height
    pixel_size_side = (2 * side_extent) / pixel_width

    imu_x = front_extent - (pixel_coords[:, 0] * pixel_size_front)
    imu_y = (pixel_coords[:, 1] * pixel_size_side) - side_extent

    return np.column_stack((imu_x, imu_y))


def extract_centerlines(
    road_mask: npt.NDArray[np.float32],
    road_height_map: npt.NDArray[np.float32],
    direction: str,
    offset_multiplier: Union[int, Tuple[int, int]],
) -> Optional[npt.NDArray[np.float32]]:

    blurred_mask = apply_gaussian_blur(road_mask)
    skeleton_image = skeletonize_image(blurred_mask)
    if np.count_nonzero(skeleton_image) == 0:
        print("Empty skeleton image — skipping centerline extraction.")
        return None
    skeleton = Skeleton(skeleton_image, spacing=1)

    translation_offset = find_translation_offset(direction, offset_multiplier)

    line_list = []
    for line_idx, line_distance in enumerate(skeleton.path_lengths()):

        pixel_coords = np.array(skeleton.coordinates[skeleton.path(line_idx)], dtype=np.int64)
        height_values = road_height_map[pixel_coords[:, 0], pixel_coords[:, 1]]
        height_values = np.nan_to_num(height_values, nan=0.0)
        imu_coords = pixel_to_imu_coordinates(pixel_coords)
        imu_coords_with_height = np.hstack([imu_coords, height_values.reshape(-1, 1)])
        imu_coords_with_height += translation_offset
        imu_coords_with_height[:, 2] -= 0.5
        line_list.append(imu_coords_with_height)

    return np.vstack(line_list)
