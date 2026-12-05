# Code mainly from: https://github.com/facebookresearch/detr (Apache-2.0 license)
# TODO: Refactor & add docstring's


import torch

from torch import nn

from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.autoencoder.modeling.models.lvae.object_decoder import FFN
from pritti.common.features.primitive_vector_feature import (
    PrimitiveVector,
    PrimitiveIndex,
    StatesIndex,
)


class ObjectEncoder(nn.Module):

    def __init__(self, config: LVAEConfig):
        """
        Initialize encoder module.
        :param config: config of LVAE
        """
        super().__init__()

        self._config = config
        self._latent_frame = config.latent_frame
        self._latent_channels = 2 * config.latent_channels if config.double_z else config.latent_channels
        self._projection_in = FFN(20, None, config.encoder_dim, 1)
        self._projection_out = FFN(config.encoder_dim, None, self._latent_channels, 1)

        self._type_embedding = nn.Embedding(PrimitiveIndex.size(), 10)
        self._latent_embedding = nn.Embedding(self._latent_frame[0] * self._latent_frame[1], self._latent_channels)

        encoder_layer = nn.TransformerEncoderLayer(
            config.encoder_dim,
            config.n_heads,
            dim_feedforward=config.d_ffn,
            dropout=config.dropout_prob,
            batch_first=True,
        )
        self._encoder = nn.TransformerEncoder(
            encoder_layer,
            config.num_encoder_layers,
            norm=None,
            enable_nested_tensor=True,
            mask_check=True,
        )

    @torch.no_grad()
    def get_input_coordinates(self, imu_coords: torch.tensor) -> torch.tensor:

        # Check if coords are in the range [0, 1]
        tolerance = 1e-5
        if not (torch.all(imu_coords >= (0 - tolerance)) and torch.all(imu_coords <= (1 + tolerance))):
            min_val = torch.min(imu_coords)
            max_val = torch.max(imu_coords)
            raise AssertionError(
                f"world_coords must be in the range [0, 1], but found min={min_val.item()} and max={max_val.item()}"
            )

        latent_coords = imu_coords * (self._latent_frame[0] - 1)
        latent_coords[:, :, 0] = (self._latent_frame[0] - 1) - latent_coords[:, :, 0]

        return latent_coords.to(torch.int64)

    def forward(self, primitive_vector: PrimitiveVector) -> torch.Tensor:

        b = len(primitive_vector.vehicle_small.states)

        type_embedding = self._type_embedding.weight[None, ...].repeat(b, 1, 1)

        vegetation_cuboid = torch.cat(
            [
                primitive_vector.vegetation_cuboid.states,
                primitive_vector.vegetation_cuboid.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.VEGETATION_CUBOID][..., None, :].repeat(
                    1, primitive_vector.vegetation_cuboid.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        vegetation_ellipsoid = torch.cat(
            [
                primitive_vector.vegetation_ellipsoid.states,
                primitive_vector.vegetation_ellipsoid.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.VEGETATION_ELLIPSOID][..., None, :].repeat(
                    1, primitive_vector.vegetation_ellipsoid.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        vehicle_big = torch.cat(
            [
                primitive_vector.vehicle_big.states,
                primitive_vector.vehicle_big.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.VEHICLE_BIG][..., None, :].repeat(
                    1, primitive_vector.vehicle_big.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        vehicle_small = torch.cat(
            [
                primitive_vector.vehicle_small.states,
                primitive_vector.vehicle_small.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.VEHICLE_SMALL][..., None, :].repeat(
                    1, primitive_vector.vehicle_small.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        two_wheelers = torch.cat(
            [
                primitive_vector.two_wheelers.states,
                primitive_vector.two_wheelers.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.TWO_WHEELERS][..., None, :].repeat(
                    1, primitive_vector.two_wheelers.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        human = torch.cat(
            [
                primitive_vector.human.states,
                primitive_vector.human.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.HUMAN][..., None, :].repeat(
                    1, primitive_vector.human.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        construction_big = torch.cat(
            [
                primitive_vector.construction_big.states,
                primitive_vector.construction_big.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.CONSTRUCTION_BIG][..., None, :].repeat(
                    1, primitive_vector.construction_big.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        construction_small = torch.cat(
            [
                primitive_vector.construction_small.states,
                primitive_vector.construction_small.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.CONSTRUCTION_SMALL][..., None, :].repeat(
                    1, primitive_vector.construction_small.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        pole = torch.cat(
            [
                primitive_vector.pole.states,
                primitive_vector.pole.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.POLE][..., None, :].repeat(1, primitive_vector.pole.mask.shape[1], 1),
            ],
            dim=-1,
        )

        traffic_control = torch.cat(
            [
                primitive_vector.traffic_control.states,
                primitive_vector.traffic_control.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.TRAFFIC_CONTROL][..., None, :].repeat(
                    1, primitive_vector.traffic_control.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        object = torch.cat(
            [
                primitive_vector.object.states,
                primitive_vector.object.mask[..., None].float(),
                type_embedding[:, PrimitiveIndex.OBJECT][..., None, :].repeat(
                    1, primitive_vector.object.mask.shape[1], 1
                ),
            ],
            dim=-1,
        )

        input_features = torch.cat(
            [
                vegetation_cuboid,
                vegetation_ellipsoid,
                vehicle_big,
                vehicle_small,
                two_wheelers,
                human,
                construction_big,
                construction_small,
                pole,
                traffic_control,
                object,
            ],
            dim=-2,
        )
        input_features = input_features.to(torch.float32)
        feature_indices = self.get_input_coordinates(input_features[..., :2])
        features = self._projection_out(self._encoder(self._projection_in(input_features)))

        full_mask = input_features[..., StatesIndex.size()]  # (bs, total_queries)

        latent = (
            self._latent_embedding.weight.permute(1, 0)[None, ...]
            .repeat(b, 1, 1)
            .reshape(b, self._latent_channels, self._latent_frame[0], self._latent_frame[1])
        )

        latent = encoder_features(latent, features, feature_indices, full_mask)

        return latent


def encoder_features(
    latent: torch.tensor,
    features: torch.tensor,
    feature_indices: torch.tensor,
    mask: torch.tensor,
) -> torch.tensor:
    """
    Update latent tensor using features at given indices, applying a mask to ignore invalid entries.
    """
    batch_size, dim, n, _ = latent.shape
    _, num_features, _ = features.shape

    # Create a flat index for (x, y) positions
    # Convert 2D indices to 1D indices for scatter operation
    locations_flat = feature_indices[..., 0] * n + feature_indices[..., 1]  # (batch, num_features)

    # Reshape latent into (batch, dim, n*n) to make scatter_add work on a flat dimension
    latent_flat = latent.view(batch_size, dim, n * n)

    # Repeat the locations for each dimension to match the shape of the features
    locations_expanded = locations_flat.unsqueeze(1).expand(batch_size, dim, num_features)  # (batch, dim, num_features)

    # Transpose features to (batch, dim, num_features) so that it matches with locations
    features_transposed = features.permute(0, 2, 1)  # (batch, dim, num_features)

    # Apply the mask: We want to update latent only at positions where mask == 1
    # Create a mask for valid locations in the feature tensor
    valid_mask = mask.unsqueeze(1).expand(batch_size, dim, num_features)  # (batch, dim, num_features)

    # Scatter the features to the flat latent based on the computed indices, respecting the mask
    latent_flat.scatter_reduce_(
        2,
        locations_expanded,
        features_transposed * valid_mask,
        reduce="mean",
        include_self=False,
    )

    # Reshape latent back to the original shape (batch, dim, n, n)
    updated_latent = latent_flat.view(batch_size, dim, n, n)

    return updated_latent
