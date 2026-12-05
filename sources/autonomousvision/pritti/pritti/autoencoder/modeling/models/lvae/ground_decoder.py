# Copyright 2024 The HuggingFace Team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import torch
import torch.nn as nn

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.models.lvae.autoencoder_kl import Decoder
from pritti.common.features.raster_feature import Raster


class GroundDecoder(nn.Module):

    def __init__(
        self,
        config: LVAEConfig,
    ):
        super().__init__()

        self.config = config

        num_channels = config.latent_channels // 2 if config.split_latent else config.latent_channels

        # pass init params to Decoder
        self.decoder = Decoder(
            in_channels=num_channels,
            out_channels=config.out_channels,
            up_block_types=config.up_block_types,
            block_out_channels=config.block_out_channels,
            layers_per_block=config.layers_per_block,
            num_common_blocks=config.num_common_blocks,
            norm_num_groups=config.norm_num_groups,
            act_fn=config.act_fn,
            mid_block_add_attention=config.mid_block_add_attention,
        )

        self.post_quant_conv = nn.Conv2d(num_channels, num_channels, 1) if config.use_post_quant_conv else None

    def _decode(self, z: torch.Tensor) -> Raster:

        if self.post_quant_conv is not None:
            z = self.post_quant_conv(z)

        dec = self.decoder(z)

        assert len(dec) == len(self.config.out_channels)

        raster = Raster.from_feature_tensors(dec[0], dec[1])

        return raster

    def forward(
        self,
        latent: torch.FloatTensor,
    ) -> Raster:

        if self.config.split_latent:
            latent_ground, _ = torch.chunk(latent, 2, dim=1)  # (bs, 32, 32, 32)
        else:
            latent_ground = latent  # (bs, 64, 32, 32)
        raster = self._decode(latent_ground)
        return raster
