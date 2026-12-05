from abc import ABC, abstractmethod
from typing import Tuple

from pritti.common.features.utils.types import FeaturesType, TargetsType


class AbstractAugmentation(ABC):

    @abstractmethod
    def augment(self, features: FeaturesType, targets: TargetsType) -> Tuple[FeaturesType, TargetsType]:
        """
        Run augmentation against the input feature and target tensors.
        :param features: Input feature tensors to be augmented.
        :param targets: Input target tensors to be augmented.
        :param scenario: The scenario where features and targets are generated from.
        :return: Augmented features and targets.
        """
        pass
