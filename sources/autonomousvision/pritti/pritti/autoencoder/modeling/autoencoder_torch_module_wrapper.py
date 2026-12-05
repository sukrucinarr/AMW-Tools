import abc

import torch.nn as nn

from pritti.common.features.utils.types import FeaturesType, TargetsType


class AutoencoderTorchModuleWrapper(nn.Module):

    def __init__(self):
        super().__init__()
        pass

    @abc.abstractmethod
    def forward(self, features: FeaturesType, encoder_only: bool) -> TargetsType:
        """
        The main inference call for the model.
        :param features: _description_
        :param encoder_only: whether to only encode input in autoencoder
        :return: The results of the inference as a TargetsType.
        """
        pass

    @abc.abstractmethod
    def encode(self, features: FeaturesType) -> FeaturesType:
        """
        TODO:
        """
        pass

    @abc.abstractmethod
    def decode(self, features: FeaturesType) -> TargetsType:
        """
        TODO:
        """
        pass

    @abc.abstractmethod
    def get_encoder(self, features: FeaturesType) -> nn.Module:
        """
        TODO:
        """
        pass

    @abc.abstractmethod
    def get_decoder(self, features: FeaturesType) -> nn.Module:
        """
        TODO:
        """
        pass
