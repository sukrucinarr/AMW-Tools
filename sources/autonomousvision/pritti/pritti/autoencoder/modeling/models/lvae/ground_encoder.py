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

from pritti.autoencoder.modeling.models.lvae.autoencoder_kl import Encoder
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.common.features.raster_feature import Raster


class GroundEncoder(nn.Module):

    def __init__(
        self,
        config: LVAEConfig,
    ):
        super().__init__()

        # pass init params to Encoder
        self.encoder = Encoder(
            in_channels=config.in_channels,
            out_channels=config.latent_channels,
            down_block_types=config.down_block_types,
            block_out_channels=config.block_out_channels,
            layers_per_block=config.layers_per_block,
            act_fn=config.act_fn,
            norm_num_groups=config.norm_num_groups,
            double_z=config.double_z,
        )

        if config.double_z:
            self.quant_conv = (
                nn.Conv2d(2 * config.latent_channels, 2 * config.latent_channels, 1) if config.use_quant_conv else None
            )
        else:
            self.quant_conv = (
                nn.Conv2d(config.latent_channels, config.latent_channels, 1) if config.use_quant_conv else None
            )

    def encode(self, x: torch.Tensor) -> torch.Tensor:

        h = self.encoder(x)  # (bs, latent_channels, 32, 32)

        if self.quant_conv is not None:
            moments = self.quant_conv(h)
        else:
            moments = h

        return moments

    def forward(
        self,
        raster: Raster,
    ) -> torch.Tensor:

        combined_raster = raster.combine_elements()
        combined_height_maps = combined_raster.data  # (bs, 5, 256, 256)
        combined_masks = combined_raster.mask.float()  # (bs, 5, 256, 256)
        enc_input = torch.cat([combined_height_maps, combined_masks], dim=1)
        latent = self.encode(enc_input)

        return latent
