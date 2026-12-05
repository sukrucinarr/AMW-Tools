import torch

from pritti.autoencoder.modeling.autoencoder_torch_module_wrapper import (
    AutoencoderTorchModuleWrapper,
)
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.models.lvae.lvae_wrapper import (
    LVAEDecoderWrapper,
    LVAEEncoderWrapper,
)
from pritti.common.features.latent_feature import Latent
from pritti.common.features.utils.types import FeaturesType, TargetsType


class LVAEModel(AutoencoderTorchModuleWrapper):
    """Raster-Vector Autoencoder."""

    def __init__(self, config: LVAEConfig):
        """
        Initialize Layout Variational Autoencoder.
        :param config: configuration dataclass of LVAE.
        """

        super().__init__()

        self._config = config

        self._encoder = LVAEEncoderWrapper(config)
        self._decoder = LVAEDecoderWrapper(config)

    @staticmethod
    def _reparameterize(latent: Latent) -> torch.Tensor:
        """
        Reparameterization method for variational autoencoder's.
        :param latent: dataclass for mu, logvar tensors.
        :return: combined latent tensor.
        """
        mu, log_var = latent.mu, latent.log_var
        assert mu.shape == log_var.shape
        std = torch.exp(0.5 * log_var)
        eps = torch.randn_like(std)
        return mu + eps * std

    def forward(self, features: FeaturesType, encode_only: bool = False) -> TargetsType:
        """Inherited, see superclass."""
        predictions: TargetsType = {}

        latent_ground, latent_non_ground, latent = self._encoder(features["raster"], features["primitive_vector"])
        predictions["latent_ground"] = latent_ground
        predictions["latent_non_ground"] = latent_non_ground
        predictions["latent"] = latent
        latent_sampled = self._reparameterize(predictions["latent"])

        if encode_only:
            return predictions

        # decoding
        raster, primitive_vector = self._decoder(latent_sampled)
        predictions["raster"] = raster
        predictions["primitive_vector"] = primitive_vector

        return predictions

    def get_encoder(self) -> LVAEEncoderWrapper:
        """Inherited, see superclass."""
        return self._encoder

    def get_decoder(self) -> LVAEDecoderWrapper:
        """Inherited, see superclass."""
        return self._decoder

    @property
    def config(self):
        return self._config
