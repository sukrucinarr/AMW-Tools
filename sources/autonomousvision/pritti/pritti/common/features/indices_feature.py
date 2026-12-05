from __future__ import annotations

from typing import Any, Dict, List
from dataclasses import dataclass
import torch
import numpy as np

from pritti.common.features.abstract_feature import (
    AbstractFeature,
    FeatureDataType,
    to_tensor,
)
from pritti.script.builders.utils.utils_type import validate_type


@dataclass
class Index(AbstractFeature):
    """Feature class of latent variable."""

    index: FeatureDataType

    def to_device(self, device: torch.device) -> Index:
        """Implemented. See interface."""
        validate_type(self.index, torch.Tensor)
        return Index(index=self.index.to(device=device))

    def to_feature_tensor(self) -> Index:
        """Inherited, see superclass."""
        return Index(index=to_tensor(self.index))

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> Index:
        """Implemented. See interface."""
        return Index(index=data["index"])

    def unpack(self) -> List[Index]:
        """Implemented. See interface."""
        return [Index(index) for index in self.index]

    def clone(self) -> Index:
        """Clone the PrimitiveVector, making a deep copy of each element."""
        if isinstance(self.index, torch.Tensor):
            return Index(index=self.index.clone())
        elif isinstance(self.index, np.ndarray):
            return Index(index=self.index.copy())
        else:
            raise TypeError("Unsupported data type. Expected torch.Tensor or numpy.ndarray.")
