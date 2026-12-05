from __future__ import annotations

import dataclasses
import json
import numpy as np
import torch
import torch.nn as nn
import diffusers
from typing import Tuple, Dict, Any, Union
from pathlib import PosixPath
from omegaconf import ListConfig, DictConfig

from diffusers.models.modeling_utils import ModelMixin
from diffusers.configuration_utils import ConfigMixin, FrozenDict, register_to_config

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.models.lvae.ground_encoder import GroundEncoder
from pritti.autoencoder.modeling.models.lvae.ground_decoder import GroundDecoder
from pritti.autoencoder.modeling.models.lvae.object_encoder import ObjectEncoder
from pritti.autoencoder.modeling.models.lvae.object_decoder import ObjectDecoder
from pritti.common.features.latent_feature import Latent
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector


class LVAEEncoderWrapper(nn.Module):
    """LVAE Encoder."""

    def __init__(self, config: LVAEConfig):
        """
        Initialize LVAE Encoder.
        :param config: configuration dataclass of LVAE.
        """

        super().__init__()

        self._config = config

        self._ground_encoder = GroundEncoder(config)
        self._object_encoder = ObjectEncoder(config)

    def forward(self, raster: Raster, primitive_vector: PrimitiveVector) -> Tuple[Latent, Latent, Latent]:

        latent_ground = self._ground_encoder(raster)  # (bs, 2 * 32, 32, 32)
        mu_ground, log_var_ground = torch.chunk(latent_ground, 2, dim=1)  # (bs, 32, 32, 32) & (bs, 32, 32, 32)

        latent_non_ground = self._object_encoder(primitive_vector)  # (bs, 2 * 32, 32, 32)
        mu_non_ground, log_var_non_ground = torch.chunk(
            latent_non_ground, 2, dim=1
        )  # (bs, 32, 32, 32) & (bs, 32, 32, 32)

        mu = torch.cat((mu_ground, mu_non_ground), dim=1)  # (bs, 64, 32, 32)
        log_var = torch.cat((log_var_ground, log_var_non_ground), dim=1)  # (bs, 64, 32, 32)

        return (
            Latent(mu_ground, log_var_ground),
            Latent(mu_non_ground, log_var_non_ground),
            Latent(mu, log_var),
        )

    def encode(self, raster: Raster, primitive_vector: PrimitiveVector) -> Tuple[Latent, Latent, Latent]:
        return self.forward(raster, primitive_vector)


class LVAEDecoderWrapper(ModelMixin, ConfigMixin):
    """Decoder module of Raster-Vector-Autoencoder."""

    @register_to_config
    def __init__(self, config: LVAEConfig):
        """
        Initialize decoder module.
        :param config: config dataclass of LVAE
        """

        super(LVAEDecoderWrapper, self).__init__()

        self._config = config

        self._ground_decoder = GroundDecoder(config)
        self._object_decoder = ObjectDecoder(config)

    def to_json_string(self) -> str:
        """
        Create a JSON string representation of LVAEConfig.
        Overwrites to_json_string in ConfigMixin.
        :return: JSON string description of LVAEDetrDecoder configuration.
        """
        # NOTE: This function is necessary to save LVAEConfig as JSON in the diffusion pipeline.
        config_dict = dataclasses.asdict(self._config)
        config_dict["_class_name"] = self.__class__.__name__
        config_dict["_diffusers_version"] = diffusers.__version__

        def to_json_saveable(value):
            if isinstance(value, np.ndarray):
                value = value.tolist()
            elif isinstance(value, PosixPath):
                value = str(value)
            elif isinstance(value, ListConfig):  # Handle ListConfig
                value = list(value)
            elif isinstance(value, DictConfig):  # Handle DictConfig
                value = {k: to_json_saveable(v) for k, v in value.items()}
            elif isinstance(value, (list, dict)):  # Recursively handle lists and dicts
                if isinstance(value, list):
                    value = [to_json_saveable(v) for v in value]
                else:
                    value = {k: to_json_saveable(v) for k, v in value.items()}
            return value

        config_dict = {k: to_json_saveable(v) for k, v in config_dict.items()}
        return json.dumps(config_dict, indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_config(
        cls,
        config: Union[FrozenDict, Dict[str, Any]] = None,
        return_unused_kwarg: bool = False,
        **kwargs,
    ) -> LVAEDecoderWrapper:
        """
        :param config: LVAE config as dictionary from json, defaults to None
        :param return_unused_kwargs: ignored, defaults to False
        :return: LVAE decoder module from config dictionary
        """
        # NOTE: this function to load LVAEDetrDecoder from as json config in diffusion pipeline.
        filtered_config_dict = {k: v for k, v in config.items() if k in LVAEConfig.__annotations__}
        config_dataclass = LVAEConfig(**filtered_config_dict)
        return LVAEDecoderWrapper(config=config_dataclass)

    @property
    def config(self) -> LVAEConfig:
        return self._config

    def forward(self, latent: torch.Tensor) -> Tuple[Raster, PrimitiveVector]:

        raster = self._ground_decoder(latent)  # data: normalized between [0,1], mask: logits
        primitive_vector = self._object_decoder(latent)

        return raster, primitive_vector

    def decode(self, latent: torch.Tensor) -> Tuple[Raster, PrimitiveVector]:
        """Alias for .forward()"""
        return self.forward(latent)
