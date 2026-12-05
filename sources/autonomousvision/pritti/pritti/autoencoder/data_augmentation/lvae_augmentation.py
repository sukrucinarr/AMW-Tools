import numpy as np
from typing import Tuple, Optional

from pritti.autoencoder.data_augmentation.abstract_augmentation import (
    AbstractAugmentation,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.autoencoder.data_augmentation.augmentation_utils import (
    vector_dropout,
    vector_scaling,
    vector_rotation,
    vector_translation,
)
from pritti.preprocessing.raw_feature_processing import raw_feature_processing


class LVAEAugmenter(AbstractAugmentation):
    def __init__(
        self,
        config: LVAEConfig,
        p_dropout: Optional[float] = None,
        p_scaling: Optional[float] = None,
        p_rotation: Optional[float] = None,
        p_translation: Optional[float] = None,
    ) -> None:

        self._config = config
        self._p_dropout = p_dropout
        self._p_scaling = p_scaling
        self._p_rotation = p_rotation
        self._p_translation = p_translation

    def augment(self, features: FeaturesType, targets: TargetsType) -> Tuple[FeaturesType, TargetsType]:
        """Inherited, see superclass."""

        raster: Raster = features["ground_raster"]
        primitive_vector_raw: PrimitiveVector = features["objects_vector"]

        if self._p_scaling:
            scale_factor = np.random.uniform(0.9, 1.1)
            primitive_vector_raw = vector_scaling(primitive_vector_raw, self._p_scaling, scale_factor)

        if self._p_rotation:
            rotation_degrees = np.random.uniform(-10, 10)
            primitive_vector_raw = vector_rotation(primitive_vector_raw, self._p_rotation, rotation_degrees)

        if self._p_translation:
            # Define small random translations only for x and y, with z set to 0
            translation_vector = np.array(
                [
                    np.random.uniform(-0.5, 0.5),
                    np.random.uniform(-0.5, 0.5),
                    0,
                ]  # x translation  # y translation
            )
            primitive_vector_raw = vector_translation(primitive_vector_raw, self._p_translation, translation_vector)

        raster_norm, primitive_vector = raw_feature_processing(raster, primitive_vector_raw, self._config)

        del features["ground_raster"]
        del features["objects_vector"]

        features["raster"] = raster_norm
        targets["raster"] = raster_norm

        features["primitive_vector"] = primitive_vector
        targets["primitive_vector"] = primitive_vector

        return features, targets
