from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.models.lvae.utils.lvae_position_encoding import (
    build_position_encoding,
)
from pritti.autoencoder.modeling.models.lvae.utils.lvae_transformer import Transformer
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveVectorElement,
    StatesIndex,
)


class ObjectDecoder(nn.Module):
    """Decoder module of LVAE."""

    def __init__(self, config: LVAEConfig):
        """
        Initialize decoder module.
        :param config: config dataclass of LVAE
        """

        super(ObjectDecoder, self).__init__()

        self._config = config
        self._num_queries_list = config.num_queries_list

        self._transformer = Transformer(
            d_model=config.d_model,
            nhead=config.num_heads,
            num_encoder_layers=config.enc_layers,
            num_decoder_layers=config.dec_layers,
            dim_feedforward=config.dim_feedforward,
            dropout=config.dropout,
            activation=config.activation,
            normalize_before=config.normalize_before,
            return_intermediate_dec=False,
        )
        self._vegetation_cuboid_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._vegetation_ellipsoid_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._vehicle_big_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._vehicle_small_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._two_wheelers_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._human_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._construction_big_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._construction_small_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._pole_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._traffic_control_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._object_head = BoundingBoxHead(
            d_input=config.d_model,
            d_ffn=config.head_d_ffn,
            num_layers=config.head_num_layers,
            enum=StatesIndex,
        )
        self._patch_projection = nn.Linear(config.d_patches, config.d_model)
        self._query_embedding = nn.Embedding(sum(self._num_queries_list), config.d_model)
        self._position_encoding = build_position_encoding(config)

        if config.split_latent:
            self._type_encoding = nn.Embedding(2, config.d_model)

    @property
    def config(self) -> LVAEConfig:
        return self._config

    def forward(self, latent: torch.Tensor) -> PrimitiveVector:
        """
        Forward pass of decoder module.
        :param latent: tensor of latent variable (after reparameterization)
        :return: primitive vector dataclass
        """
        b, device = latent.shape[0], latent.device

        if self._config.split_latent:
            latent_ground, latent_non_ground = torch.chunk(latent, 2, dim=1)

            patches_ground, patches_non_ground = (
                patchify(latent_ground, self._config),
                patchify(latent_non_ground, self._config),
            )

            num_patches = self._config.num_patches
            decoder_mask = create_mask(
                num_patches,
                num_patches,
                sum(self._num_queries_list),
                device,
            )

            type_embed = self._type_encoding.weight[None, ...].repeat(b, 1, 1)  # (b, 2, d_model)
            type_embed = type_embed.repeat_interleave(num_patches, 1)  # (b, 2*p*p, d_model)
            type_embed = type_embed.permute(1, 0, 2)  # (2*p*p, b, d_model)

            pos_embed = self._position_encoding(patches_ground)  # (b, d_model, p, p)
            pos_embed = pos_embed.flatten(-2).permute(2, 0, 1)  # (p*p, b, d_model)
            pos_embed = pos_embed.repeat(2, 1, 1)  # (2*p*p, b, d_model)
            pos_embed += type_embed

            patches_ground = patches_ground.flatten(-2).permute(2, 0, 1)  # (p*p, b, d_patches)
            patches_non_ground = patches_non_ground.flatten(-2).permute(2, 0, 1)  # (p*p, b, d_patches)
            patches = torch.cat([patches_ground, patches_non_ground], dim=0)  # (2*p*p, b, d_patches)
            projected_patches = self._patch_projection(patches)  # (2*p*p, b, d_model)
        else:
            decoder_mask = None
            patches = patchify(
                latent, self._config
            )  # (b, d_patches, p, p) where p = latent_width (or height) / patch_size
            pos_embed = self._position_encoding(patches)  # (b, d_model, p, p)
            pos_embed = pos_embed.flatten(-2).permute(2, 0, 1)  # (p*p, b, d_model)

            patches = patches.flatten(-2).permute(2, 0, 1)  # (p*p, b, d_patches)
            projected_patches = self._patch_projection(patches)  # (p*p, b, d_model)

        query_embed = self._query_embedding.weight[:, None].repeat(1, b, 1)

        hs = self._transformer(
            src=projected_patches,
            query_embed=query_embed,
            pos_embed=pos_embed,
            memory_mask=decoder_mask,
        )[0].permute(1, 0, 2)

        (
            hs_vegetation_cuboid,
            hs_vegetation_ellipsoid,
            hs_vehicle_big,
            hs_vehicle_small,
            hs_two_wheelers,
            hs_human,
            hs_construction_big,
            hs_construction_small,
            hs_pole,
            hs_traffic_control,
            hs_object,
        ) = hs.split(self._num_queries_list, dim=1)
        vegetation_cuboid_element = self._vegetation_cuboid_head(hs_vegetation_cuboid)
        vegetation_ellipsoid_element = self._vegetation_ellipsoid_head(hs_vegetation_ellipsoid)
        vehicle_big_element = self._vehicle_big_head(hs_vehicle_big)
        vehicle_small_element = self._vehicle_small_head(hs_vehicle_small)
        two_wheelers_element = self._two_wheelers_head(hs_two_wheelers)
        human_element = self._human_head(hs_human)
        construction_big_element = self._construction_big_head(hs_construction_big)
        construction_small_element = self._construction_small_head(hs_construction_small)
        pole_element = self._pole_head(hs_pole)
        traffic_control_element = self._traffic_control_head(hs_traffic_control)
        object_element = self._object_head(hs_object)
        return PrimitiveVector(
            vegetation_cuboid=vegetation_cuboid_element,
            vegetation_ellipsoid=vegetation_ellipsoid_element,
            vehicle_big=vehicle_big_element,
            vehicle_small=vehicle_small_element,
            two_wheelers=two_wheelers_element,
            human=human_element,
            construction_big=construction_big_element,
            construction_small=construction_small_element,
            pole=pole_element,
            traffic_control=traffic_control_element,
            object=object_element,
        )

    def decode(self, latent: torch.Tensor) -> PrimitiveVector:
        """Alias for .forward()"""
        return self.forward(latent)


class FFN(nn.Module):
    """Feed-forward network implementation."""

    def __init__(
        self,
        d_input: int,
        d_ffn: int,
        d_output: int,
        num_layers: int,
    ):
        """
        Initialize FNN.
        :param d_input: dimensionality of input
        :param d_ffn: dimensionality hidden layers
        :param d_output: dimensionality of output
        :param num_layers: number of hidden layers
        """
        super(FFN, self).__init__()

        self._num_layers = num_layers
        h = [d_ffn] * (num_layers - 1)
        self.layers = nn.ModuleList(nn.Linear(n, k) for n, k in zip([d_input] + h, h + [d_output]))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Forward pass of FNN."""
        for i, layer in enumerate(self.layers):
            x = F.relu(layer(x)) if i < self._num_layers - 1 else layer(x)
        return x


class BoundingBoxHead(nn.Module):
    """Decoder head for bounding boxes in LVAEDetrDecoder."""

    def __init__(
        self,
        d_input: int,
        d_ffn: int,
        num_layers: int,
        enum: StatesIndex,
    ):
        """
        Initialize bounding box head.
        :param d_input: dimensionality of input.
        :param d_ffn: dimensionality of ffn hidden layers.
        :param num_layers: number of hidden layers in fnn.
        :param frame: output frame of predicted patch in meter.
        :param enum: integer enum class of bounding box states.
        """
        super(BoundingBoxHead, self).__init__()

        self._ffn_states = FFN(d_input, d_ffn, enum.size(), num_layers)
        self._ffn_mask = nn.Linear(d_input, 1)

        self._enum = enum

    def forward(self, queries: torch.Tensor) -> PrimitiveVectorElement:
        """Forward pass of BoundingBoxHead."""

        states = self._ffn_states(queries).sigmoid()  # (bs, num_x_queries, 9)
        bs, num_queries, _ = states.size()

        mask = self._ffn_mask(queries).squeeze(dim=-1)  # (bs, num_x_queries)
        return PrimitiveVectorElement(states, mask)


def create_mask(
    num_ground_patches: int,
    num_non_ground_patches: int,
    num_queries: int,
    device: torch.device,
) -> torch.Tensor:

    num_patches = num_ground_patches + num_non_ground_patches

    mask = torch.full((num_queries, num_patches), float("-inf"), device=device)
    mask[:, num_ground_patches:] = 0

    return mask


def patchify(latent: torch.Tensor, config: LVAEConfig) -> torch.Tensor:
    """
    Create patches of latent tensor, similar to a vision transformer.
    :param latent: tensor of the latent variable.
    :param patch_size: size of patches.
    :return: patched latent tensor.
    """
    assert latent.ndim == 4, "Latent tensor should be 4-dimensional"
    batch, channels, height, width = latent.shape

    num_patches_height, num_patches_width = config.patches_frame
    patches = latent.unfold(dimension=2, size=config.patch_size, step=config.patch_size)
    patches = patches.unfold(dimension=3, size=config.patch_size, step=config.patch_size)
    patches = patches.permute(0, 1, 4, 5, 2, 3)
    patches = patches.reshape(batch, -1, num_patches_height, num_patches_width)

    return patches
