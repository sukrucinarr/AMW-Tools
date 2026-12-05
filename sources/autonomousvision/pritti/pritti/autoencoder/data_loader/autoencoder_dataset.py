import logging
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
import torch.utils.data

from pritti.autoencoder.data_augmentation.abstract_augmentation import (
    AbstractAugmentation,
)
from pritti.common.features.indices_feature import Index
from pritti.common.features.utils.types import FeaturesType, TargetsType
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)
from pritti.preprocessing.feature_builders.raster_feature_builder import (
    RasterFeatureBuilder,
)
from pritti.preprocessing.feature_builders.vector_feature_builder import (
    VectorFeatureBuilder,
)

logger = logging.getLogger(__name__)


class AutoencoderDataset(torch.utils.data.Dataset):

    def __init__(
        self,
        sample_paths: List[Path],
        augmentations: Optional[List[AbstractAugmentation]] = None,
    ) -> None:

        super().__init__()

        if len(sample_paths) == 0:
            logger.warning("The dataset has no samples")

        self._sample_paths = sample_paths
        self._augmentations = augmentations

    @property
    def sample_paths(self) -> List[Path]:
        return self._sample_paths

    def __getitem__(self, idx: int) -> Tuple[FeaturesType, TargetsType]:

        sample_path = self._sample_paths[idx]

        # TODO: add feature builder as argument
        features: FeaturesType = {}
        targets: TargetsType = {}

        for feature_builder in [RasterFeatureBuilder(), VectorFeatureBuilder()]:
            feature_builder: AbstractFeatureBuilder
            feature_name = feature_builder.get_feature_unique_name()
            feature_path = sample_path / f"{feature_name}.gz"
            feature_type = feature_builder.get_feature_type()
            feature = FeatureCachePickle().load_computed_feature_from_folder(feature_path, feature_type)
            features[feature_name] = feature

        if self._augmentations is not None:
            for augmentation in self._augmentations:
                features, targets = augmentation.augment(features, targets)

        features = {key: value.to_feature_tensor() for key, value in features.items()}
        targets = {key: value.to_feature_tensor() for key, value in targets.items()}

        features["index"] = Index(np.array([idx]))
        targets["index"] = Index(np.array([idx]))

        return features, targets

    def __len__(self) -> int:
        return len(self._sample_paths)
