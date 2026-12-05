from __future__ import annotations

from typing import Any, Dict, List
from dataclasses import dataclass
import torch

from pritti.common.features.abstract_feature import (
    AbstractFeature,
    FeatureDataType,
    to_tensor,
)
from pritti.script.builders.utils.utils_type import validate_type


@dataclass
class Image(AbstractFeature):
    """Feature class of latent variable."""

    data: FeatureDataType

    def to_device(self, device: torch.device) -> Image:
        """Implemented. See interface."""
        validate_type(self.data, torch.Tensor)
        return Image(data=self.data.to(device=device))

    def to_feature_tensor(self) -> Image:
        """Inherited, see superclass."""
        return Image(data=to_tensor(self.data))

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> Image:
        """Implemented. See interface."""
        return Image(data=data["data"])

    def unpack(self) -> List[Image]:
        """Implemented. See interface."""
        return [Image(data) for data in self.data]
