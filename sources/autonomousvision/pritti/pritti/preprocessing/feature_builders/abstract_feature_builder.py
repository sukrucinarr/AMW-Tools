from abc import ABC, abstractmethod
from typing import Optional, Type

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.preprocessing.experiments.sample import Sample


class AbstractFeatureBuilder(ABC):

    @classmethod
    @abstractmethod
    def get_feature_type(cls) -> Type[AbstractFeature]:
        """Type of the built feature."""
        pass

    @classmethod
    @abstractmethod
    def get_feature_unique_name(cls) -> str:
        """Unique string identifier of the built feature."""
        pass

    @abstractmethod
    def get_features_from_sample(self, sample: Sample) -> Optional[AbstractFeature]:
        """TODO: add docstring"""
        pass
