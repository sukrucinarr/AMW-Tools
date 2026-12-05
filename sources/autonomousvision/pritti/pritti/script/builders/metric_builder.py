import logging
from typing import List

from hydra.utils import instantiate
from omegaconf import DictConfig

from pritti.autoencoder.modeling.metrics.abstract_metric import AbstractMetric
from pritti.autoencoder.modeling.objectives.abstract_objective import AbstractObjective
from pritti.script.builders.utils.utils_type import validate_type

logger = logging.getLogger(__name__)


def build_metrics(cfg: DictConfig) -> List[AbstractMetric]:
    """
    Build objectives based on config
    :param cfg: config
    :return list of objectives.
    """
    instantiated_metrics = []

    for metric_name, metric_type in cfg.metrics.items():
        new_metric: AbstractMetric = instantiate(metric_type)
        validate_type(new_metric, AbstractMetric)
        instantiated_metrics.append(new_metric)
    return instantiated_metrics


def build_objectives(cfg: DictConfig) -> List[AbstractObjective]:
    """
    Build objectives based on config
    :param cfg: config
    :return list of objectives.
    """
    instantiated_objectives = []

    for objective_name, objective_type in cfg.objective.items():
        new_objective: AbstractObjective = instantiate(objective_type)
        validate_type(new_objective, AbstractObjective)
        instantiated_objectives.append(new_objective)
    return instantiated_objectives
