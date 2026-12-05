from __future__ import annotations

import os
import torch
import json
import numpy as np

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union, Optional

from pritti.common.features.abstract_feature import AbstractFeature, FeatureDataType
from pritti.script.builders.utils.utils_type import validate_type
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig

PRITTI_CACHE_ROOT = Path(os.getenv("PRITTI_CACHE_ROOT"))


def get_normalization_dict():
    json_path = PRITTI_CACHE_ROOT / "autoencoder_cache/min_max_values.json"
    if not json_path.exists():
        raise FileNotFoundError(f"{json_path} does not exist. Please generate it first.")
    with open(json_path, "r") as f:
        return json.load(f)


@dataclass
class PrimitiveVector(AbstractFeature):
    """Feature class of complete vector representation in sledge."""

    vegetation_cuboid: PrimitiveVectorElement
    vegetation_ellipsoid: PrimitiveVectorElement
    vehicle_big: PrimitiveVectorElement
    vehicle_small: PrimitiveVectorElement
    two_wheelers: PrimitiveVectorElement
    human: PrimitiveVectorElement
    construction_big: PrimitiveVectorElement
    construction_small: PrimitiveVectorElement
    pole: PrimitiveVectorElement
    traffic_control: PrimitiveVectorElement
    object: PrimitiveVectorElement

    def size(self):
        size_data = [
            self.vegetation_cuboid.size(),
            self.vegetation_ellipsoid.size(),
            self.vehicle_big.size(),
            self.vehicle_small.size(),
            self.two_wheelers.size(),
            self.human.size(),
            self.construction_big.size(),
            self.construction_small.size(),
            self.pole.size(),
            self.traffic_control.size(),
            self.object.size(),
        ]

        # Print the sizes of each element
        for i, size in enumerate(size_data):
            print(f"Element {[i]} size: {size}")

    def to_device(self, device: torch.device) -> PrimitiveVector:
        """Implemented. See interface."""
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.to_device(device=device),
            vegetation_ellipsoid=self.vegetation_ellipsoid.to_device(device=device),
            vehicle_big=self.vehicle_big.to_device(device=device),
            vehicle_small=self.vehicle_small.to_device(device=device),
            two_wheelers=self.two_wheelers.to_device(device=device),
            human=self.human.to_device(device=device),
            construction_big=self.construction_big.to_device(device=device),
            construction_small=self.construction_small.to_device(device=device),
            pole=self.pole.to_device(device=device),
            traffic_control=self.traffic_control.to_device(device=device),
            object=self.object.to_device(device=device),
        )

    def to_feature_tensor(self) -> PrimitiveVector:
        """Inherited, see superclass."""
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.to_feature_tensor(),
            vegetation_ellipsoid=self.vegetation_ellipsoid.to_feature_tensor(),
            vehicle_big=self.vehicle_big.to_feature_tensor(),
            vehicle_small=self.vehicle_small.to_feature_tensor(),
            two_wheelers=self.two_wheelers.to_feature_tensor(),
            human=self.human.to_feature_tensor(),
            construction_big=self.construction_big.to_feature_tensor(),
            construction_small=self.construction_small.to_feature_tensor(),
            pole=self.pole.to_feature_tensor(),
            traffic_control=self.traffic_control.to_feature_tensor(),
            object=self.object.to_feature_tensor(),
        )

    def add_dimension(self) -> PrimitiveVector:
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.add_dimension(),
            vegetation_ellipsoid=self.vegetation_ellipsoid.add_dimension(),
            vehicle_big=self.vehicle_big.add_dimension(),
            vehicle_small=self.vehicle_small.add_dimension(),
            two_wheelers=self.two_wheelers.add_dimension(),
            human=self.human.add_dimension(),
            construction_big=self.construction_big.add_dimension(),
            construction_small=self.construction_small.add_dimension(),
            pole=self.pole.add_dimension(),
            traffic_control=self.traffic_control.add_dimension(),
            object=self.object.add_dimension(),
        )

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> PrimitiveVector:
        """Implemented. See interface."""
        return PrimitiveVector(
            vegetation_cuboid=PrimitiveVectorElement.deserialize(data["vegetation_cuboid"]),
            vegetation_ellipsoid=PrimitiveVectorElement.deserialize(data["vegetation_ellipsoid"]),
            vehicle_big=PrimitiveVectorElement.deserialize(data["vehicle_big"]),
            vehicle_small=PrimitiveVectorElement.deserialize(data["vehicle_small"]),
            two_wheelers=PrimitiveVectorElement.deserialize(data["two_wheelers"]),
            human=PrimitiveVectorElement.deserialize(data["human"]),
            construction_big=PrimitiveVectorElement.deserialize(data["construction_big"]),
            construction_small=PrimitiveVectorElement.deserialize(data["construction_small"]),
            pole=PrimitiveVectorElement.deserialize(data["pole"]),
            traffic_control=PrimitiveVectorElement.deserialize(data["traffic_control"]),
            object=PrimitiveVectorElement.deserialize(data["object"]),
        )

    def unpack(self) -> List[PrimitiveVector]:
        """Implemented. See interface."""
        return [
            PrimitiveVector(
                vegetation_cuboid,
                vegetation_ellipsoid,
                vehicle_big,
                vehicle_small,
                two_wheelers,
                human,
                construction_big,
                construction_small,
                pole,
                traffic_control,
                object,
            )
            for vegetation_cuboid, vegetation_ellipsoid, vehicle_big, vehicle_small, two_wheelers, human, construction_big, construction_small, pole, traffic_control, object in zip(
                self.vegetation_cuboid.unpack(),
                self.vegetation_ellipsoid.unpack(),
                self.vehicle_big.unpack(),
                self.vehicle_small.unpack(),
                self.two_wheelers.unpack(),
                self.human.unpack(),
                self.construction_big.unpack(),
                self.construction_small.unpack(),
                self.pole.unpack(),
                self.traffic_control.unpack(),
                self.object.unpack(),
            )
        ]

    def clone(self) -> PrimitiveVector:
        """Clone the PrimitiveVector, making a deep copy of each element."""
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.clone(),
            vegetation_ellipsoid=self.vegetation_ellipsoid.clone(),
            vehicle_big=self.vehicle_big.clone(),
            vehicle_small=self.vehicle_small.clone(),
            two_wheelers=self.two_wheelers.clone(),
            human=self.human.clone(),
            construction_big=self.construction_big.clone(),
            construction_small=self.construction_small.clone(),
            pole=self.pole.clone(),
            traffic_control=self.traffic_control.clone(),
            object=self.object.clone(),
        )

    @classmethod
    def collate(cls, batch: List[PrimitiveVector]) -> PrimitiveVector:
        """
        Implemented. See interface.
        Collates a list of features that each have batch size of 1.
        """
        return PrimitiveVector(
            vegetation_cuboid=PrimitiveVectorElement.collate([item.vegetation_cuboid for item in batch]),
            vegetation_ellipsoid=PrimitiveVectorElement.collate([item.vegetation_ellipsoid for item in batch]),
            vehicle_big=PrimitiveVectorElement.collate([item.vehicle_big for item in batch]),
            vehicle_small=PrimitiveVectorElement.collate([item.vehicle_small for item in batch]),
            two_wheelers=PrimitiveVectorElement.collate([item.two_wheelers for item in batch]),
            human=PrimitiveVectorElement.collate([item.human for item in batch]),
            construction_big=PrimitiveVectorElement.collate([item.construction_big for item in batch]),
            construction_small=PrimitiveVectorElement.collate([item.construction_small for item in batch]),
            pole=PrimitiveVectorElement.collate([item.pole for item in batch]),
            traffic_control=PrimitiveVectorElement.collate([item.traffic_control for item in batch]),
            object=PrimitiveVectorElement.collate([item.object for item in batch]),
        )

    def torch_to_numpy(self, apply_sigmoid: bool = True) -> PrimitiveVector:
        """Helper method to convert feature from torch tensor to numpy array."""
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.torch_to_numpy(apply_sigmoid),
            vegetation_ellipsoid=self.vegetation_ellipsoid.torch_to_numpy(apply_sigmoid),
            vehicle_big=self.vehicle_big.torch_to_numpy(apply_sigmoid),
            vehicle_small=self.vehicle_small.torch_to_numpy(apply_sigmoid),
            two_wheelers=self.two_wheelers.torch_to_numpy(apply_sigmoid),
            human=self.human.torch_to_numpy(apply_sigmoid),
            construction_big=self.construction_big.torch_to_numpy(apply_sigmoid),
            construction_small=self.construction_small.torch_to_numpy(apply_sigmoid),
            pole=self.pole.torch_to_numpy(apply_sigmoid),
            traffic_control=self.traffic_control.torch_to_numpy(apply_sigmoid),
            object=self.object.torch_to_numpy(apply_sigmoid),
        )

    def normalize(self, config: LVAEConfig) -> PrimitiveVector:

        NORMALIZATION_DICT = get_normalization_dict()

        if config.normalize_by_all:
            return PrimitiveVector(
                vegetation_cuboid=self.vegetation_cuboid.normalize(NORMALIZATION_DICT["all"]),
                vegetation_ellipsoid=self.vegetation_ellipsoid.normalize(NORMALIZATION_DICT["all"]),
                vehicle_big=self.vehicle_big.normalize(NORMALIZATION_DICT["all"]),
                vehicle_small=self.vehicle_small.normalize(NORMALIZATION_DICT["all"]),
                two_wheelers=self.two_wheelers.normalize(NORMALIZATION_DICT["all"]),
                human=self.human.normalize(NORMALIZATION_DICT["all"]),
                construction_big=self.construction_big.normalize(NORMALIZATION_DICT["all"]),
                construction_small=self.construction_small.normalize(NORMALIZATION_DICT["all"]),
                pole=self.pole.normalize(NORMALIZATION_DICT["all"]),
                traffic_control=self.traffic_control.normalize(NORMALIZATION_DICT["all"]),
                object=self.object.normalize(NORMALIZATION_DICT["all"]),
            )

        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.normalize(NORMALIZATION_DICT["vegetation_cuboid"]),
            vegetation_ellipsoid=self.vegetation_ellipsoid.normalize(NORMALIZATION_DICT["vegetation_ellipsoid"]),
            vehicle_big=self.vehicle_big.normalize(NORMALIZATION_DICT["vehicle_big"]),
            vehicle_small=self.vehicle_small.normalize(NORMALIZATION_DICT["vehicle_small"]),
            two_wheelers=self.two_wheelers.normalize(NORMALIZATION_DICT["two_wheelers"]),
            human=self.human.normalize(NORMALIZATION_DICT["human"]),
            construction_big=self.construction_big.normalize(NORMALIZATION_DICT["construction_big"]),
            construction_small=self.construction_small.normalize(NORMALIZATION_DICT["construction_small"]),
            pole=self.pole.normalize(NORMALIZATION_DICT["pole"]),
            traffic_control=self.traffic_control.normalize(NORMALIZATION_DICT["traffic_control"]),
            object=self.object.normalize(NORMALIZATION_DICT["object"]),
        )

    def denormalize(self, config: LVAEConfig) -> PrimitiveVector:

        NORMALIZATION_DICT = get_normalization_dict()

        if config.normalize_by_all:
            return PrimitiveVector(
                vegetation_cuboid=self.vegetation_cuboid.denormalize(NORMALIZATION_DICT["all"]),
                vegetation_ellipsoid=self.vegetation_ellipsoid.denormalize(NORMALIZATION_DICT["all"]),
                vehicle_big=self.vehicle_big.denormalize(NORMALIZATION_DICT["all"]),
                vehicle_small=self.vehicle_small.denormalize(NORMALIZATION_DICT["all"]),
                two_wheelers=self.two_wheelers.denormalize(NORMALIZATION_DICT["all"]),
                human=self.human.denormalize(NORMALIZATION_DICT["all"]),
                construction_big=self.construction_big.denormalize(NORMALIZATION_DICT["all"]),
                construction_small=self.construction_small.denormalize(NORMALIZATION_DICT["all"]),
                pole=self.pole.denormalize(NORMALIZATION_DICT["all"]),
                traffic_control=self.traffic_control.denormalize(NORMALIZATION_DICT["all"]),
                object=self.object.denormalize(NORMALIZATION_DICT["all"]),
            )

        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.denormalize(NORMALIZATION_DICT["vegetation_cuboid"]),
            vegetation_ellipsoid=self.vegetation_ellipsoid.denormalize(NORMALIZATION_DICT["vegetation_ellipsoid"]),
            vehicle_big=self.vehicle_big.denormalize(NORMALIZATION_DICT["vehicle_big"]),
            vehicle_small=self.vehicle_small.denormalize(NORMALIZATION_DICT["vehicle_small"]),
            two_wheelers=self.two_wheelers.denormalize(NORMALIZATION_DICT["two_wheelers"]),
            human=self.human.denormalize(NORMALIZATION_DICT["human"]),
            construction_big=self.construction_big.denormalize(NORMALIZATION_DICT["construction_big"]),
            construction_small=self.construction_small.denormalize(NORMALIZATION_DICT["construction_small"]),
            pole=self.pole.denormalize(NORMALIZATION_DICT["pole"]),
            traffic_control=self.traffic_control.denormalize(NORMALIZATION_DICT["traffic_control"]),
            object=self.object.denormalize(NORMALIZATION_DICT["object"]),
        )

    def translate(self, translation_offset: np.ndarray) -> PrimitiveVector:
        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.translate(translation_offset),
            vegetation_ellipsoid=self.vegetation_ellipsoid.translate(translation_offset),
            vehicle_big=self.vehicle_big.translate(translation_offset),
            vehicle_small=self.vehicle_small.translate(translation_offset),
            two_wheelers=self.two_wheelers.translate(translation_offset),
            human=self.human.translate(translation_offset),
            construction_big=self.construction_big.translate(translation_offset),
            construction_small=self.construction_small.translate(translation_offset),
            pole=self.pole.translate(translation_offset),
            traffic_control=self.traffic_control.translate(translation_offset),
            object=self.object.translate(translation_offset),
        )

    def filter_primitives(
        self,
        x_min: Optional[float] = None,
        x_max: Optional[float] = None,
        y_min: Optional[float] = None,
        y_max: Optional[float] = None,
    ) -> PrimitiveVector:

        NORMALIZATION_DICT = get_normalization_dict()

        return PrimitiveVector(
            vegetation_cuboid=self.vegetation_cuboid.filter_primitives(
                NORMALIZATION_DICT["vegetation_cuboid"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            vegetation_ellipsoid=self.vegetation_ellipsoid.filter_primitives(
                NORMALIZATION_DICT["vegetation_ellipsoid"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            vehicle_big=self.vehicle_big.filter_primitives(
                NORMALIZATION_DICT["vehicle_big"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            vehicle_small=self.vehicle_small.filter_primitives(
                NORMALIZATION_DICT["vehicle_small"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            two_wheelers=self.two_wheelers.filter_primitives(
                NORMALIZATION_DICT["two_wheelers"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            human=self.human.filter_primitives(
                NORMALIZATION_DICT["human"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            construction_big=self.construction_big.filter_primitives(
                NORMALIZATION_DICT["construction_big"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            construction_small=self.construction_small.filter_primitives(
                NORMALIZATION_DICT["construction_small"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            pole=self.pole.filter_primitives(
                NORMALIZATION_DICT["pole"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            traffic_control=self.traffic_control.filter_primitives(
                NORMALIZATION_DICT["traffic_control"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
            object=self.object.filter_primitives(
                NORMALIZATION_DICT["object"],
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
            ),
        )


@dataclass
class PrimitiveVectorElement(AbstractFeature):
    """Feature class individual vector element, eg. line, vehicle, etc."""

    states: FeatureDataType
    mask: FeatureDataType

    def size(self) -> Tuple[int, ...]:
        """Return the size of the data."""
        return self.states.shape

    def to_device(self, device: Union[str, torch.device]) -> PrimitiveVectorElement:
        """Implemented. See interface."""
        validate_type(self.states, torch.Tensor)
        validate_type(self.mask, torch.Tensor)
        return PrimitiveVectorElement(
            states=self.states.to(device=device),
            mask=self.mask.to(device=device),
        )

    def to_feature_tensor(self) -> PrimitiveVectorElement:
        if not (type(self.states) == type(self.mask)):
            raise TypeError(
                f"Data, and mask must be of the same type, but got {type(self.states)}, and {type(self.mask)}"
            )

        if isinstance(self.states, torch.Tensor):
            tensor_states = self.states
            tensor_mask = self.mask
        elif isinstance(self.states, np.ndarray):
            tensor_states = torch.from_numpy(self.states)
            tensor_mask = torch.from_numpy(self.mask)
        else:
            raise ValueError(f"Unknown type: {type(self.states)}")

        return PrimitiveVectorElement(
            states=tensor_states,
            mask=tensor_mask,
        )

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> PrimitiveVectorElement:
        """Implemented. See interface."""
        return PrimitiveVectorElement(
            states=data["states"],
            mask=data["mask"],
        )

    def unpack(self) -> List[PrimitiveVectorElement]:
        """Implemented. See interface."""
        return [PrimitiveVectorElement(states[None], mask[None]) for states, mask in zip(self.states, self.mask)]

    def clone(self) -> PrimitiveVectorElement:
        """Clone the PrimitiveVector, making a deep copy of each element."""
        if isinstance(self.states, torch.Tensor):
            return PrimitiveVectorElement(
                states=self.states.clone(),
                mask=self.mask.clone(),
            )
        elif isinstance(self.states, np.ndarray):
            return PrimitiveVectorElement(
                states=self.states.copy(),
                mask=self.mask.copy(),
            )
        else:
            raise TypeError("Unsupported data type. Expected torch.Tensor or numpy.ndarray.")

    def torch_to_numpy(self, apply_sigmoid: bool = True) -> PrimitiveVectorElement:
        """Helper method to convert feature from torch tensor to numpy array."""
        _mask = self.mask.sigmoid() if apply_sigmoid else self.mask
        return PrimitiveVectorElement(
            states=self.states.squeeze(dim=0).detach().cpu().numpy(),
            mask=_mask.squeeze(dim=0).detach().cpu().numpy(),
        )

    def normalize(self, NORMALIZATION_DICT) -> PrimitiveVectorElement:

        min_limit = np.array(NORMALIZATION_DICT["states_min"], dtype=np.float32)
        max_limit = np.array(NORMALIZATION_DICT["states_max"], dtype=np.float32)

        assert len(min_limit) == StatesIndex.size()
        assert len(max_limit) == StatesIndex.size()

        for c_idx in [
            StatesIndex.X,
            StatesIndex.Y,
            StatesIndex.Z,
            StatesIndex.C1,
            StatesIndex.C2,
            StatesIndex.C3,
            StatesIndex.C4,
            StatesIndex.C5,
            StatesIndex.C6,
        ]:
            self.states[..., c_idx] = (self.states[..., c_idx] - min_limit[c_idx]) / (
                max_limit[c_idx] - min_limit[c_idx]
            )

        return PrimitiveVectorElement(
            states=self.states,
            mask=self.mask,
        )

    def add_dimension(self) -> PrimitiveVectorElement:
        validate_type(self.states, torch.Tensor)
        validate_type(self.mask, torch.Tensor)
        return PrimitiveVectorElement(states=self.states.unsqueeze(dim=0), mask=self.mask.unsqueeze(dim=0))

    def filter_primitives(
        self,
        normalization_dict,
        threshold: float = 0.3,
        x_min: Optional[float] = None,
        y_min: Optional[float] = None,
        x_max: Optional[float] = None,
        y_max: Optional[float] = None,
    ) -> PrimitiveVectorElement:

        min_limit = np.array(normalization_dict["states_min"], dtype=np.float32)
        max_limit = np.array(normalization_dict["states_max"], dtype=np.float32)

        x_min = x_min if x_min is not None else min_limit[StatesIndex.X]
        y_min = y_min if y_min is not None else min_limit[StatesIndex.Y]
        x_max = x_max if x_max is not None else max_limit[StatesIndex.X]
        y_max = y_max if y_max is not None else max_limit[StatesIndex.Y]

        x_coordinates = self.states[:, 0]
        y_coordinates = self.states[:, 1]

        # Create boolean mask for rows that violate the constraint
        invalid_position_mask = (
            (x_coordinates < x_min) | (x_coordinates > x_max) | (y_coordinates < y_min) | (y_coordinates > y_max)
        )

        padded_mask = self.mask < threshold

        invalid_mask = padded_mask | invalid_position_mask

        # Set entire rows to 0 where the invalid_mask is True
        self.mask[invalid_mask] = 0

        if all(
            v is not None for v in [x_min, x_max, y_min, y_max]
        ):  # execute only if all of x_min, x_max, y_min, and y_max are not None
            for c_idx in [
                StatesIndex.X,
                StatesIndex.Y,
                StatesIndex.Z,
                StatesIndex.C1,
                StatesIndex.C2,
                StatesIndex.C3,
                StatesIndex.C4,
                StatesIndex.C5,
                StatesIndex.C6,
            ]:
                self.states[invalid_mask, c_idx] = min_limit[c_idx]

        return PrimitiveVectorElement(states=self.states, mask=self.mask)

    def denormalize(self, normalization_dict) -> PrimitiveVectorElement:

        min_limit = np.array(normalization_dict["states_min"], dtype=np.float32)
        max_limit = np.array(normalization_dict["states_max"], dtype=np.float32)

        assert len(min_limit) == StatesIndex.size()
        assert len(max_limit) == StatesIndex.size()

        for c_idx in [
            StatesIndex.X,
            StatesIndex.Y,
            StatesIndex.Z,
            StatesIndex.C1,
            StatesIndex.C2,
            StatesIndex.C3,
            StatesIndex.C4,
            StatesIndex.C5,
            StatesIndex.C6,
        ]:
            self.states[..., c_idx] = self.states[..., c_idx] * (max_limit[c_idx] - min_limit[c_idx]) + min_limit[c_idx]

        return PrimitiveVectorElement(
            states=self.states,
            mask=self.mask,
        )

    def translate(self, translation_offset: np.ndarray) -> PrimitiveVectorElement:

        primitive_element_states = self.states
        if len(primitive_element_states) == 0:
            return PrimitiveVectorElement(
                states=primitive_element_states,
                mask=self.mask,
            )
        else:
            primitive_element_states[:, :3] += translation_offset[np.newaxis, :]
            return PrimitiveVectorElement(
                states=primitive_element_states,
                mask=self.mask,
            )


@dataclass
class PrimitiveIndex:
    _VEGETATION_CUBOID = 0
    _VEGETATION_ELLIPSOID = 1
    _VEHICLE_BIG = 2
    _VEHICLE_SMALL = 3
    _TWO_WHEELERS = 4
    _HUMAN = 5
    _CONSTRUCTION_BIG = 6
    _CONSTRUCTION_SMALL = 7
    _POLE = 8
    _TRAFFIC_CONTROL = 9
    _OBJECT = 10

    @classmethod
    def size(cls):
        valid_attributes = [
            attribute
            for attribute in dir(cls)
            if attribute.startswith("_") and not attribute.startswith("__") and not callable(getattr(cls, attribute))
        ]
        return len(valid_attributes)

    @classmethod
    @property
    def VEGETATION_CUBOID(cls) -> int:
        return cls._VEGETATION_CUBOID

    @classmethod
    @property
    def VEGETATION_ELLIPSOID(cls) -> int:
        return cls._VEGETATION_ELLIPSOID

    @classmethod
    @property
    def VEHICLE_BIG(cls) -> int:
        return cls._VEHICLE_BIG

    @classmethod
    @property
    def VEHICLE_SMALL(cls) -> int:
        return cls._VEHICLE_SMALL

    @classmethod
    @property
    def TWO_WHEELERS(cls) -> int:
        return cls._TWO_WHEELERS

    @classmethod
    @property
    def HUMAN(cls) -> int:
        return cls._HUMAN

    @classmethod
    @property
    def CONSTRUCTION_BIG(cls) -> int:
        return cls._CONSTRUCTION_BIG

    @classmethod
    @property
    def CONSTRUCTION_SMALL(cls) -> int:
        return cls._CONSTRUCTION_SMALL

    @classmethod
    @property
    def POLE(cls) -> int:
        return cls._POLE

    @classmethod
    @property
    def TRAFFIC_CONTROL(cls) -> int:
        return cls._TRAFFIC_CONTROL

    @classmethod
    @property
    def OBJECT(cls) -> int:
        return cls._OBJECT

    @classmethod
    @property
    def PRIMITIVES(cls) -> List[str]:
        return [
            "vegetation_cuboid",
            "vegetation_ellipsoid",
            "vehicle_big",
            "vehicle_small",
            "two_wheelers",
            "human",
            "construction_big",
            "construction_small",
            "pole",
            "traffic_control",
            "object",
        ]


@dataclass
class StatesIndex:
    _X = 0
    _Y = 1
    _Z = 2
    _C1 = 3
    _C2 = 4
    _C3 = 5
    _C4 = 6
    _C5 = 7
    _C6 = 8

    @classmethod
    def size(cls):
        valid_attributes = [
            attribute
            for attribute in dir(cls)
            if attribute.startswith("_") and not attribute.startswith("__") and not callable(getattr(cls, attribute))
        ]
        return len(valid_attributes)

    @classmethod
    @property
    def X(cls):
        return cls._X

    @classmethod
    @property
    def Y(cls):
        return cls._Y

    @classmethod
    @property
    def Z(cls):
        return cls._Z

    @classmethod
    @property
    def C1(cls):
        return cls._C1

    @classmethod
    @property
    def C2(cls):
        return cls._C2

    @classmethod
    @property
    def C3(cls):
        return cls._C3

    @classmethod
    @property
    def C4(cls):
        return cls._C4

    @classmethod
    @property
    def C5(cls):
        return cls._C5

    @classmethod
    @property
    def C6(cls):
        return cls._C6

    @classmethod
    @property
    def POINT(cls):
        # assumes X, Y, Z have subsequent indices
        return slice(cls._X, cls._Z + 1)

    @classmethod
    @property
    def C(cls):
        # assumes C1, ..., C6 have subsequent indices
        return slice(cls._C1, cls._C6 + 1)

    @classmethod
    @property
    def ALL(cls):
        # assumes X, Y, Z have subsequent indices
        return slice(cls._X, cls._C6 + 1)


NON_GROUND_PRIMITIVES = PrimitiveIndex.PRIMITIVES
