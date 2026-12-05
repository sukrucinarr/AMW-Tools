import torch

from typing import Dict, Union

from pritti.common.features.abstract_feature import AbstractFeature
from pritti.common.features.indices_feature import Index

FeaturesType = Dict[str, Union[AbstractFeature, Index, torch.Tensor]]
TargetsType = Dict[str, Union[AbstractFeature, Index, torch.Tensor]]
TensorFeaturesType = Dict[str, torch.Tensor]


def move_features_type_to_device(batch: FeaturesType, device: torch.device) -> FeaturesType:
    """
    Move all features to a device
    :param batch: batch of features
    :param device: new device
    :return: batch moved to new device
    """
    output = {}
    for key, value in batch.items():
        if isinstance(value, torch.Tensor):
            output[key] = value.to(device)
        elif isinstance(value, list):
            output[key] = [v.to(device) if isinstance(v, torch.Tensor) else v for v in value]
        else:
            output[key] = value.to_device(device)
    return output
