from __future__ import annotations

import torch
import numpy as np

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple, Union, Optional

from pritti.common.features.primitive_vector_feature import get_normalization_dict
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.abstract_feature import AbstractFeature, FeatureDataType
from pritti.script.builders.utils.utils_type import validate_type


def get_pixel_range_from_coordinates(
    x_min: Optional[float],
    x_max: Optional[float],
    y_min: Optional[float],
    y_max: Optional[float],
):
    config = LVAEConfig()
    pixel_height, pixel_width = config.pixel_frame
    front_extent = config.grid_shape[0] * config.voxel_size
    side_extent = (config.grid_shape[1] / 2) * config.voxel_size
    pixel_size = front_extent / pixel_height

    if x_min is None:
        x_min = 0
    if x_max is None:
        x_max = front_extent
    if y_min is None:
        y_min = -side_extent
    if y_max is None:
        y_max = side_extent

    # Convert IMU coordinates to pixel coordinates
    min_pixel_x = (y_min + side_extent) / pixel_size
    max_pixel_x = (y_max + side_extent) / pixel_size
    min_pixel_y = (front_extent - x_max) / pixel_size
    max_pixel_y = (front_extent - x_min) / pixel_size

    min_pixel_x, max_pixel_x = int(np.floor(min_pixel_x)), int(np.ceil(max_pixel_x))
    min_pixel_y, max_pixel_y = int(np.floor(min_pixel_y)), int(np.ceil(max_pixel_y))

    return min_pixel_x, max_pixel_x, min_pixel_y, max_pixel_y


@dataclass
class Raster(AbstractFeature):

    ground: RasterElement
    terrain: RasterElement
    sidewalk: RasterElement
    parking: RasterElement
    road: RasterElement

    def size(self):
        size_data = [
            self.ground.size(),
            self.terrain.size(),
            self.sidewalk.size(),
            self.parking.size(),
            self.road.size(),
        ]

        # Print the sizes of each element
        for i, size in enumerate(size_data):
            print(f"Element {GROUND_PRIMITIVES[i]} size: {size}")

    def to_device(self, device: torch.device) -> Raster:
        """Implemented. See interface."""
        return Raster(
            ground=self.ground.to_device(device=device),
            terrain=self.terrain.to_device(device=device),
            sidewalk=self.sidewalk.to_device(device=device),
            parking=self.parking.to_device(device=device),
            road=self.road.to_device(device=device),
        )

    def add_dimension(self) -> Raster:
        return Raster(
            ground=self.ground.add_dimension(),
            terrain=self.terrain.add_dimension(),
            sidewalk=self.sidewalk.add_dimension(),
            parking=self.parking.add_dimension(),
            road=self.road.add_dimension(),
        )

    def filter_raster(
        self,
        x_min: Optional[float] = None,
        y_min: Optional[float] = None,
        x_max: Optional[float] = None,
        y_max: Optional[float] = None,
    ) -> Raster:
        return Raster(
            ground=self.ground.filter_raster(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max),
            terrain=self.terrain.filter_raster(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max),
            sidewalk=self.sidewalk.filter_raster(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max),
            parking=self.parking.filter_raster(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max),
            road=self.road.filter_raster(x_min=x_min, y_min=y_min, x_max=x_max, y_max=y_max),
        )

    def to_feature_tensor(self) -> Raster:
        """Inherited, see superclass."""
        return Raster(
            ground=self.ground.to_feature_tensor(),
            terrain=self.terrain.to_feature_tensor(),
            sidewalk=self.sidewalk.to_feature_tensor(),
            parking=self.parking.to_feature_tensor(),
            road=self.road.to_feature_tensor(),
        )

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> Raster:
        """Implemented. See interface."""
        return Raster(
            ground=RasterElement.deserialize(data["ground"]),
            terrain=RasterElement.deserialize(data["terrain"]),
            sidewalk=RasterElement.deserialize(data["sidewalk"]),
            parking=RasterElement.deserialize(data["parking"]),
            road=RasterElement.deserialize(data["road"]),
        )

    def unpack(self) -> List[Raster]:
        """Implemented. See interface."""
        return [
            Raster(ground, terrain, sidewalk, parking, road)
            for ground, terrain, sidewalk, parking, road in zip(
                self.ground.unpack(),
                self.terrain.unpack(),
                self.sidewalk.unpack(),
                self.parking.unpack(),
                self.road.unpack(),
            )
        ]

    def clone(self) -> Raster:
        """Clone the PrimitiveVector, making a deep copy of each element."""
        return Raster(
            ground=self.ground.clone(),
            terrain=self.terrain.clone(),
            sidewalk=self.sidewalk.clone(),
            parking=self.parking.clone(),
            road=self.road.clone(),
        )

    @staticmethod
    def from_feature_tensors(height_maps: torch.Tensor, masks: torch.Tensor) -> Raster:
        """Convert a PyTorch tensor to a Raster object with RasterElements for each feature."""

        # bs, _, H, W = height_maps.shape
        # dummy_tensor = torch.zeros((bs, 5, H, W), device=height_maps.device)

        assert height_maps.shape == masks.shape

        if height_maps.dim() == 4:

            height_maps = height_maps.sigmoid()

            return Raster(
                ground=RasterElement(
                    data=height_maps[:, RasterIndex.GROUND],
                    mask=masks[:, RasterIndex.GROUND],
                ),
                terrain=RasterElement(
                    data=height_maps[:, RasterIndex.TERRAIN],
                    mask=masks[:, RasterIndex.TERRAIN],
                ),
                sidewalk=RasterElement(
                    data=height_maps[:, RasterIndex.SIDEWALK],
                    mask=masks[:, RasterIndex.SIDEWALK],
                ),
                parking=RasterElement(
                    data=height_maps[:, RasterIndex.PARKING],
                    mask=masks[:, RasterIndex.PARKING],
                ),
                road=RasterElement(
                    data=height_maps[:, RasterIndex.ROAD],
                    mask=masks[:, RasterIndex.ROAD],
                ),
            )
        elif height_maps.dim() == 3:

            height_maps = height_maps.sigmoid()

            return Raster(
                ground=RasterElement(data=height_maps[RasterIndex.GROUND], mask=masks[RasterIndex.GROUND]),
                terrain=RasterElement(
                    data=height_maps[RasterIndex.TERRAIN],
                    mask=masks[RasterIndex.TERRAIN],
                ),
                sidewalk=RasterElement(
                    data=height_maps[RasterIndex.SIDEWALK],
                    mask=masks[RasterIndex.SIDEWALK],
                ),
                parking=RasterElement(
                    data=height_maps[RasterIndex.PARKING],
                    mask=masks[RasterIndex.PARKING],
                ),
                road=RasterElement(data=height_maps[RasterIndex.ROAD], mask=masks[RasterIndex.ROAD]),
            )
        else:
            raise ValueError(f"Unsupported tensor dimension: {height_maps.dim()}. Expected 3 or 4 dimensions.")

    def torch_to_numpy(self, apply_sigmoid: bool = True) -> Raster:
        """Helper method to convert feature from torch tensor to numpy array."""
        return Raster(
            ground=self.ground.torch_to_numpy(apply_sigmoid),
            terrain=self.terrain.torch_to_numpy(apply_sigmoid),
            sidewalk=self.sidewalk.torch_to_numpy(apply_sigmoid),
            parking=self.parking.torch_to_numpy(apply_sigmoid),
            road=self.road.torch_to_numpy(apply_sigmoid),
        )

    def normalize(self) -> Raster:

        NORMALIZATION_DICT = get_normalization_dict()

        return Raster(
            ground=self.ground.normalize(NORMALIZATION_DICT["ground"]),
            terrain=self.terrain.normalize(NORMALIZATION_DICT["terrain"]),
            sidewalk=self.sidewalk.normalize(NORMALIZATION_DICT["sidewalk"]),
            parking=self.parking.normalize(NORMALIZATION_DICT["parking"]),
            road=self.road.normalize(NORMALIZATION_DICT["road"]),
        )

    def denormalize(self, denormalize_minmax: bool = False) -> Raster:

        NORMALIZATION_DICT = get_normalization_dict()

        return Raster(
            ground=self.ground.denormalize(NORMALIZATION_DICT["ground"], denormalize_minmax),
            terrain=self.terrain.denormalize(NORMALIZATION_DICT["terrain"], denormalize_minmax),
            sidewalk=self.sidewalk.denormalize(NORMALIZATION_DICT["sidewalk"], denormalize_minmax),
            parking=self.parking.denormalize(NORMALIZATION_DICT["parking"], denormalize_minmax),
            road=self.road.denormalize(NORMALIZATION_DICT["road"], denormalize_minmax),
        )

    def combine_elements(self) -> RasterElement:
        # List of data elements to combine
        elements_data = [
            self.ground.data,
            self.terrain.data,
            self.sidewalk.data,
            self.parking.data,
            self.road.data,
        ]

        # List of masks to combine
        elements_masks = [
            self.ground.mask,
            self.terrain.mask,
            self.sidewalk.mask,
            self.parking.mask,
            self.road.mask,
        ]

        if isinstance(elements_data[0], np.ndarray):
            combined_data = np.stack(elements_data, axis=-1)  # (H, W, num_categories)
            combined_masks = np.stack(elements_masks, axis=-1)
        else:
            combined_data = torch.stack(elements_data, dim=1)  # (bs, num_categories, H, W)
            combined_masks = torch.stack(elements_masks, dim=1)

        return RasterElement(data=combined_data, mask=combined_masks)

    def compose_height_maps(self, config: LVAEConfig) -> Tuple[FeatureDataType, FeatureDataType, FeatureDataType]:

        height_maps = [
            self.ground.data,
            self.terrain.data,
            self.sidewalk.data,
            self.parking.data,
            self.road.data,
        ]

        # Stack all height maps along a new axis and take the minimum height at each (x, y) position
        stacked_height_maps = np.stack(height_maps, axis=0)  # (5, 256, 256)
        composite_height_maps = np.nanmin(stacked_height_maps, axis=0)  # (256, 256)
        nan_mask = np.isnan(composite_height_maps)  # (256, 256)

        # Fill NaNs in stacked_height_maps with +inf to avoid all-NaN slices in np.nanargmin
        filled_height_maps = np.where(np.isnan(stacked_height_maps), np.inf, stacked_height_maps)
        labels = np.nanargmin(filled_height_maps, axis=0)

        composite_label_map = np.zeros(composite_height_maps.shape, dtype=int)  # (256, 256)
        composite_label_map[~nan_mask] = labels[~nan_mask] + 1

        # Create a color map for the composite height maps
        composite_color_map = np.zeros((*composite_height_maps.shape, 3))  # (256, 256, 3)
        ground_colors = config.colors_list[: RasterIndex.size()]
        for idx, color in enumerate(ground_colors):
            composite_color_map[labels == idx] = np.array(color) / 255

        composite_color_map[nan_mask] = [1, 1, 1]

        return composite_height_maps, composite_color_map, composite_label_map


@dataclass
class RasterElement(AbstractFeature):

    data: FeatureDataType
    mask: FeatureDataType  # Binary mask indicating NaN regions (1 for NaN, 0 for valid)

    def size(self) -> Tuple[int, ...]:
        """Return the size of the data."""
        return self.data.shape

    def to_feature_tensor(self) -> RasterElement:
        if type(self.data) != type(self.mask):
            raise TypeError(f"Data and mask must be of the same type, but got {type(self.data)} and {type(self.mask)}")

        if self.data.shape != self.mask.shape:
            raise ValueError(f"Data and mask must have the same shape, but got {self.data.shape} and {self.mask.shape}")

        if isinstance(self.data, torch.Tensor):
            tensor_data = self.data
            tensor_mask = self.mask
        elif isinstance(self.data, np.ndarray):
            tensor_data = torch.from_numpy(self.data)
            tensor_mask = torch.from_numpy(self.mask)
        else:
            raise ValueError(f"Unknown type: {type(self.data)}")

        return RasterElement(data=tensor_data, mask=tensor_mask)

    def to_device(self, device: Union[str, torch.device]) -> RasterElement:
        """Implemented. See interface."""
        validate_type(self.data, torch.Tensor)
        validate_type(self.mask, torch.Tensor)
        return RasterElement(data=self.data.to(device=device), mask=self.mask.to(device=device))

    def add_dimension(self) -> RasterElement:
        validate_type(self.data, torch.Tensor)
        validate_type(self.mask, torch.Tensor)
        return RasterElement(data=self.data.unsqueeze(dim=0), mask=self.mask.unsqueeze(dim=0))

    def filter_raster(
        self,
        x_min: Optional[float] = None,
        x_max: Optional[float] = None,
        y_min: Optional[float] = None,
        y_max: Optional[float] = None,
    ) -> RasterElement:
        min_pixel_x, max_pixel_x, min_pixel_y, max_pixel_y = get_pixel_range_from_coordinates(
            x_min, x_max, y_min, y_max
        )

        # Copy the original mask
        filtered_mask = np.copy(self.mask)

        # Set everything outside the selected region to 1.0
        filtered_mask[:min_pixel_y, :] = 1.0
        filtered_mask[max_pixel_y:, :] = 1.0
        filtered_mask[:, :min_pixel_x] = 1.0
        filtered_mask[:, max_pixel_x:] = 1.0

        filtered_data = np.full_like(self.data, np.nan, dtype=np.float32)
        filtered_data[min_pixel_y:max_pixel_y, min_pixel_x:max_pixel_x] = self.data[
            min_pixel_y:max_pixel_y, min_pixel_x:max_pixel_x
        ]
        return RasterElement(data=filtered_data, mask=filtered_mask)

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> RasterElement:
        """Implemented. See interface."""
        return RasterElement(data=data["data"], mask=data["mask"])

    def unpack(self) -> List[RasterElement]:
        """Implemented. See interface."""
        return [RasterElement(data[None], mask[None]) for data, mask in zip(self.data, self.mask)]

    def clone(self) -> RasterElement:
        """Clone the PrimitiveVector, making a deep copy of each element."""
        if isinstance(self.data, torch.Tensor):
            return RasterElement(data=self.data.clone(), mask=self.mask.clone())
        elif isinstance(self.data, np.ndarray):
            return RasterElement(data=self.data.copy(), mask=self.mask.copy())
        else:
            raise TypeError("Unsupported data type. Expected torch.Tensor or numpy.ndarray.")

    def torch_to_numpy(self, apply_sigmoid: bool = True) -> RasterElement:
        """Helper method to convert feature from torch tensor to numpy array."""
        _mask = torch.round(self.mask.sigmoid()) if apply_sigmoid else self.mask

        return RasterElement(
            data=self.data.squeeze(dim=0).detach().cpu().numpy(),
            mask=_mask.squeeze(dim=0).detach().cpu().numpy(),
        )

    def normalize(self, normalization_dict) -> RasterElement:
        min_limit = normalization_dict["z_min"]
        max_limit = normalization_dict["z_max"]

        normalized_data = np.zeros_like(self.data, dtype=np.float32)  # Normalized height channel

        if isinstance(self.mask, np.ndarray):
            if np.all(self.mask.astype(bool)):  # only empty regions
                return RasterElement(data=normalized_data, mask=self.mask)
            valid_mask = ~self.mask.astype(bool)

        elif isinstance(self.mask, torch.Tensor):
            if torch.all(self.mask.bool()):
                return RasterElement(data=normalized_data, mask=self.mask)
            valid_mask = ~self.mask.bool()

        else:
            raise TypeError(f"Unsupported mask type: {type(self.mask)}")

        # Normalize height values for Channel 2 (Height)
        normalized_data[valid_mask] = (self.data[valid_mask] - min_limit) / (max_limit - min_limit)  # [0,1]
        # normalized_data[valid_mask] = 2 * (self.data[valid_mask] - min_limit) / (max_limit - min_limit) - 1  # [-1, 1]

        return RasterElement(data=normalized_data, mask=self.mask)

    def denormalize(self, normalization_dict, denormalize_minmax: bool) -> RasterElement:
        min_limit = normalization_dict["z_min"]
        max_limit = normalization_dict["z_max"]

        # Initialize an array to hold the denormalized height values, starting with np.nan
        denormalized_data = np.full(self.data.shape, np.nan, dtype=np.float32)

        if self.mask.dtype == bool:
            valid_mask = ~self.mask
        else:
            assert np.all((self.mask >= 0) & (self.mask <= 1)), "Predicted mask contains values outside the [0,1] range"
            valid_mask = self.mask == 0  # 0 is valid, 1 is invalid

        # Apply the inverse normalization formula only to valid (non-empty) pixels
        if denormalize_minmax:
            denormalized_data[valid_mask] = self.data[valid_mask] * (max_limit - min_limit) + min_limit
            # denormalized_data[valid_mask] = (
            # (self.data[valid_mask] + 1) / 2 * (max_limit - min_limit) + min_limit
            # )  # [-1, 1]
        else:
            denormalized_data[valid_mask] = self.data[valid_mask]

        return RasterElement(data=denormalized_data, mask=self.mask)


class RasterIndex:

    _GROUND = 0
    _TERRAIN = 1
    _SIDEWALK = 2
    _PARKING = 3
    _ROAD = 4

    _ID_TO_NAME = {
        0: "ground",
        1: "terrain",
        2: "sidewalk",
        3: "parking",
        4: "road",
    }

    _NAME_TO_ID = {
        "ground": 0,
        "terrain": 1,
        "sidewalk": 2,
        "parking": 3,
        "road": 4,
    }

    @classmethod
    def size(cls) -> int:
        return len(cls._NAME_TO_ID)

    @classmethod
    @property
    def GROUND(cls) -> int:
        return cls._GROUND

    @classmethod
    @property
    def TERRAIN(cls) -> int:
        return cls._TERRAIN

    @classmethod
    @property
    def SIDEWALK(cls) -> int:
        return cls._SIDEWALK

    @classmethod
    @property
    def PARKING(cls) -> int:
        return cls._PARKING

    @classmethod
    @property
    def ROAD(cls) -> int:
        return cls._ROAD

    @classmethod
    @property
    def PRIMITIVES(cls) -> List[str]:
        return ["ground", "terrain", "sidewalk", "parking", "road"]

    @classmethod
    def get_name(cls, id: int) -> str:
        return cls._ID_TO_NAME.get(id, "Unknown")

    @classmethod
    def get_id(cls, name: str) -> int:
        return cls._NAME_TO_ID.get(name, -1)


GROUND_PRIMITIVES = RasterIndex.PRIMITIVES
