import logging
from typing import List

from hydra.utils import instantiate
from omegaconf import DictConfig

from pritti.autoencoder.data_augmentation.abstract_augmentation import (
    AbstractAugmentation,
)
from pritti.script.builders.utils.utils_type import validate_type

logger = logging.getLogger(__name__)


def build_augmentations(cfg: DictConfig) -> List[AbstractAugmentation]:
    """
    Build list of augmentations based on config.
    :param cfg: Dict config.
    :return List of augmentor objects.
    """
    logger.info("Building augmentations...")

    instantiated_augmentations = []
    for augmentation_type in cfg.values():
        augmentation: AbstractAugmentation = instantiate(augmentation_type)
        validate_type(augmentation, AbstractAugmentation)
        instantiated_augmentations.append(augmentation)

    logger.info("Building augmentations...DONE!")
    return instantiated_augmentations
