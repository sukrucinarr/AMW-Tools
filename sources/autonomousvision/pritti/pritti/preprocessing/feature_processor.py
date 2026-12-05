# from __future__ import annotations

import logging
import pathlib
import traceback
from typing import List, Optional, Type

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.common.features.utils.types import FeaturesType
from pritti.preprocessing.experiments.sample import Sample
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)

logger = logging.getLogger(__name__)


class FeaturePreprocessor:
    """
    Compute features and targets for a scenario. This class also manages cache. If a feature/target
    is not present in a cache, it is computed, otherwise it is loaded
    """

    def __init__(
        self,
        cache_path: Optional[str],
        force_feature_computation: bool,
        feature_builders: List[AbstractFeatureBuilder],
    ):
        """
        Initialize class.
        :param cache_path: Whether to cache features.
        :param force_feature_computation: If true, even if cache exists, it will be overwritten.
        :param feature_builders: List of feature builders.
        """
        self._cache_path = pathlib.Path(cache_path)
        self._force_feature_computation = force_feature_computation
        self._feature_builders = feature_builders
        self._storing_mechanism = FeatureCachePickle()

        assert len(feature_builders) != 0, "Number of feature builders has to be grater than 0!"

    @property
    def feature_builders(self) -> List[AbstractFeatureBuilder]:
        """
        :return: all feature builders
        """
        return self._feature_builders

    def get_list_of_feature_types(self) -> List[Type[AbstractFeature]]:
        """
        :return all features that are computed by the builders
        """
        return [builder.get_feature_type() for builder in self._feature_builders]

    def compute_features(self, sample: Sample) -> FeaturesType:

        sample_path = self._cache_path / sample.sequence_name / sample.split / str(sample.frame_id)

        try:
            all_features: FeaturesType = {}
            for feature_builder in self._feature_builders:
                feature_path = sample_path / feature_builder.get_feature_unique_name()

                if feature_path.with_suffix(".gz").exists():
                    logger.info(f"Feature: {feature_path} already exists...")
                    continue

                feature = feature_builder.get_features_from_sample(sample)
                if feature is None:
                    logger.info(f"Skipping feature: {feature_path} to a file...")
                    continue
                else:
                    logger.info(f"Saving feature: {feature_path} to a file...")
                    feature_path.parent.mkdir(parents=True, exist_ok=True)
                    self._storing_mechanism.store_computed_feature_to_folder(feature_path, feature)

            return all_features

        except Exception as error:
            msg = f"Failed to compute features for sample {sample_path}\n" f"Error: {error}"

            logger.error(msg)
            traceback.print_exc()
            raise RuntimeError(msg)
