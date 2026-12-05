from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List
import torch

from pritti.common.features.abstract_feature import (
    AbstractFeature,
    FeatureDataType,
    to_tensor,
)
from pritti.script.builders.utils.utils_type import validate_type


@dataclass
class LVAEMatchingFeature(AbstractFeature):
    """Feature class to score matched entities during LVAE training."""

    indices: FeatureDataType

    def to_device(self, device: torch.device) -> LVAEMatchingFeature:
        """Implemented. See interface."""
        validate_type(self.indices, torch.Tensor)
        return LVAEMatchingFeature(indices=self.indices.to(device=device))

    def to_feature_tensor(self) -> LVAEMatchingFeature:
        """Inherited, see superclass."""
        return LVAEMatchingFeature(indices=to_tensor(self.indices))

    @classmethod
    def deserialize(cls, data: Dict[str, Any]) -> LVAEMatchingFeature:
        """Implemented. See interface."""
        return LVAEMatchingFeature(indices=data["indices"])

    def unpack(self) -> List[LVAEMatchingFeature]:
        """Implemented. See interface."""
        return [LVAEMatchingFeature(indices) for indices in zip(self.indices)]
