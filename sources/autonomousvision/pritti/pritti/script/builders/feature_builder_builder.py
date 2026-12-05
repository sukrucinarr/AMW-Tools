import logging
from typing import List

from hydra.utils import instantiate
from omegaconf import DictConfig

from pritti.preprocessing.feature_builders.abstract_feature_builder import (
    AbstractFeatureBuilder,
)
from pritti.script.builders.utils.utils_type import validate_type

logger = logging.getLogger(__name__)


def build_feature_builders(cfg: DictConfig) -> List[AbstractFeatureBuilder]:
    """
    Build callbacks based on config.
    :param cfg: Dict config.
    :return List of feature builders.
    """
    logger.info("Building feature builders...")

    instantiated_feature_builders = []

    for feature_builder_type in cfg.feature_builders.values():
        feature_builder: AbstractFeatureBuilder = instantiate(feature_builder_type)
        validate_type(feature_builder, AbstractFeatureBuilder)
        instantiated_feature_builders.append(feature_builder)

    logger.info("Building feature builders...DONE!")

    return instantiated_feature_builders
