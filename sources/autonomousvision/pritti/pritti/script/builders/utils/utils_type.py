from typing import Any, Callable, Type, Union

from hydra._internal.utils import _locate
from omegaconf import DictConfig


def is_target_type(cfg: DictConfig, target_type: Union[Type[Any], Callable[..., Any]]) -> bool:
    """
    Check whether the config's resolved type matches the target type or callable.
    :param cfg: config
    :param target_type: Type or callable to check against.
    :return: Whether cfg._target_ matches the target_type.
    """
    return bool(_locate(cfg._target_) == target_type)


def validate_type(instantiated_class: Any, desired_type: Type[Any]) -> None:
    """
    Validate that constructed type is indeed the desired one
    :param instantiated_class: class that was created
    :param desired_type: type that the created class should have
    """
    assert isinstance(
        instantiated_class, desired_type
    ), f"Class to be of type {desired_type}, but is {type(instantiated_class)}!"


def are_the_same_type(lhs: Any, rhs: Any) -> None:
    """
    Validate that lhs and rhs are of the same type
    :param lhs: left argument
    :param rhs: right argument
    """
    lhs_type = type(lhs)
    rhs_type = type(rhs)
    assert lhs_type == rhs_type, f"Lhs and Rhs are not of the same type! {lhs_type} != {rhs_type}!"
