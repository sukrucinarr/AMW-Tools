from __future__ import annotations

from typing import List, Tuple, Dict
from dataclasses import dataclass


@dataclass
class LVAEConfig:
    """Configuration dataclass for Raster-Vector-Autoencoder."""

    # Number of queries per category
    num_vegetation_cuboid_queries: int = 178
    num_vegetation_ellipsoid_queries: int = 159
    num_vehicle_big_queries: int = 2
    num_vehicle_small_queries: int = 18
    num_two_wheelers_queries: int = 6
    num_human_queries: int = 5
    num_construction_big_queries: int = 16
    num_construction_small_queries: int = 77
    num_pole_queries: int = 19
    num_traffic_control_queries: int = 17
    num_object_queries: int = 17

    # Ground primitives colors
    ground_color: Tuple[int, int, int] = (81, 0, 81)
    terrain_color: Tuple[int, int, int] = (152, 251, 152)
    sidewalk_color: Tuple[int, int, int] = (244, 35, 232)
    parking_color: Tuple[int, int, int] = (250, 170, 160)
    road_color: Tuple[int, int, int] = (128, 64, 128)
    vegetation_cuboid_color: Tuple[int, int, int] = (107, 142, 35)
    vegetation_ellipsoid_color: Tuple[int, int, int] = (107, 142, 35)
    vehicle_big_color: Tuple[int, int, int] = (0, 60, 100)
    vehicle_small_color: Tuple[int, int, int] = (0, 0, 142)
    two_wheelers_color: Tuple[int, int, int] = (119, 11, 32)
    human_color: Tuple[int, int, int] = (220, 20, 60)
    construction_big_color: Tuple[int, int, int] = (70, 70, 70)
    construction_small_color: Tuple[int, int, int] = (102, 102, 156)
    pole_color: Tuple[int, int, int] = (153, 153, 153)
    traffic_control_color: Tuple[int, int, int] = (250, 170, 30)
    object_color: Tuple[int, int, int] = (0, 128, 192)

    latent_channels: int = 64
    latent_frame: Tuple[int, int] = (32, 32)
    split_latent: bool = True

    pixel_frame: Tuple[int, int] = (256, 256)

    # Diffusers Encoder
    in_channels: int = 10
    down_block_types: Tuple[str, str, str, str] = (
        "DownEncoderBlock2D",
        "DownEncoderBlock2D",
        "DownEncoderBlock2D",
        "DownEncoderBlock2D",
    )
    block_out_channels: Tuple[int, int, int, int] = (64, 128, 256, 512)
    layers_per_block: int = 1
    act_fn: str = "silu"
    norm_num_groups: int = 32
    sample_size: int = 32
    use_quant_conv: bool = True
    double_z: bool = False

    # Diffusers Decoder
    out_channels: Tuple[int, int] = (5, 5)
    up_block_types: Tuple[str] = (
        "UpDecoderBlock2D",
        "UpDecoderBlock2D",
        "UpDecoderBlock2D",
        "UpDecoderBlock2D",
    )
    num_common_blocks: int = 4
    use_post_quant_conv: bool = True
    mid_block_add_attention: bool = True

    # Diffusers VAE Training
    lambda_kl: float = 1e-6
    lambda_mask: float = 1.0
    lambda_height: float = 9.0
    reconstruction_loss: str = "l1"  # NOTE: ['mse', 'l1'] options

    # Vector Projector
    n_heads: int = 8
    num_encoder_layers: int = 6
    encoder_dim: int = 512
    d_ffn: int = 1024
    dropout_prob: float = 0.0

    # DETR decoder
    patch_size: int = 1
    d_model: int = 512
    num_heads: int = 8
    enc_layers: int = 0
    dec_layers: int = 6
    dim_feedforward: int = 1024
    dropout: float = 0.0
    activation: str = "relu"
    normalize_before: bool = False
    position_embedding: str = "sine"
    head_d_ffn: int = 1024
    head_num_layers: int = 3

    # Objective
    apply_gt_mask: bool = True
    norm_by_count: bool = False
    norm_by_count_new: bool = True

    normalize_by_all: bool = False

    # Matching weights
    bce_weight_matching: float = 6.0
    l1_center_weight_matching: float = 3.0
    l1_cholesky_weight_matching: float = 3.0

    # Objective weights

    # Low queries count
    bce_weight_objective_low: float = 1.0
    l1_center_weight_objective_low: float = 3.0
    l1_cholesky_weight_objective_low: float = 2.0

    # Medium queries count
    bce_weight_objective_medium: float = 3.0
    l1_center_weight_objective_medium: float = 9.0
    l1_cholesky_weight_objective_medium: float = 7.0

    # High queries count
    bce_weight_objective_high: float = 5.0
    l1_center_weight_objective_high: float = 15.0
    l1_cholesky_weight_objective_high: float = 12.0

    # Output
    threshold: float = 0.3

    # Voxelization
    grid_shape: Tuple[int, int, int] = (256, 256, 32)
    voxel_size: int = 0.25
    voxel_z_offset: float = 0.5

    # Non-ground primitives evaluation
    dist_fcn: str = "center_distance"
    dist_ths: Tuple[float, float, float, float] = (0.5, 1.0, 2.0, 4.0)
    dist_th_tp: float = 2.0
    min_recall: float = 0.1
    min_precision: float = 0.1
    max_boxes_per_sample: int = 500
    mean_ap_weight: int = 5
    verbose: bool = False
    plot_examples: int = 0  # Number of sample_tokens to visualize as open3d meshes
    render_curves: bool = False

    # augmentation
    def __post_init__(self):
        assert self.position_embedding in ["learned", "sine"]
        assert self.activation in ["relu", "gelu", "glu"]
        assert 0 <= self.threshold <= 1, "Config threshold must be in [0,1]"

    @property
    def latents_frame(self) -> Tuple[int, int]:
        latent_height, latent_width = self.latent_frame[0], self.latent_frame[1]
        return latent_height, latent_width

    @property
    def patches_frame(self) -> Tuple[int, int]:
        latent_height, latent_width = self.latents_frame
        return int(latent_height / self.patch_size), int(latent_width / self.patch_size)

    @property
    def num_patches(self) -> int:
        patches_width, patches_height = self.patches_frame
        return patches_width * patches_height

    @property
    def d_patches(self) -> int:
        num_channels = self.latent_channels // 2 if self.split_latent else self.latent_channels
        return int(self.patch_size**2) * num_channels

    @property
    def num_queries_list(self) -> List[int]:
        return [
            self.num_vegetation_cuboid_queries,
            self.num_vegetation_ellipsoid_queries,
            self.num_vehicle_big_queries,
            self.num_vehicle_small_queries,
            self.num_two_wheelers_queries,
            self.num_human_queries,
            self.num_construction_big_queries,
            self.num_construction_small_queries,
            self.num_pole_queries,
            self.num_traffic_control_queries,
            self.num_object_queries,
        ]

    def get_weights(self) -> Dict[str, Dict[str, List[float]]]:
        return {
            "vegetation_cuboid": {
                "objective": [
                    self.bce_weight_objective_high,
                    self.l1_center_weight_objective_high,
                    self.l1_cholesky_weight_objective_high,
                ],
            },
            "vegetation_ellipsoid": {
                "objective": [
                    self.bce_weight_objective_high,
                    self.l1_center_weight_objective_high,
                    self.l1_cholesky_weight_objective_high,
                ],
            },
            "vehicle_big": {
                "objective": [
                    self.bce_weight_objective_low,
                    self.l1_center_weight_objective_low,
                    self.l1_cholesky_weight_objective_low,
                ],
            },
            "vehicle_small": {
                "objective": [
                    self.bce_weight_objective_medium,
                    self.l1_center_weight_objective_medium,
                    self.l1_cholesky_weight_objective_medium,
                ],
            },
            "two_wheelers": {
                "objective": [
                    self.bce_weight_objective_low,
                    self.l1_center_weight_objective_low,
                    self.l1_cholesky_weight_objective_low,
                ],
            },
            "human": {
                "objective": [
                    self.bce_weight_objective_low,
                    self.l1_center_weight_objective_low,
                    self.l1_cholesky_weight_objective_low,
                ],
            },
            "construction_big": {
                "objective": [
                    self.bce_weight_objective_medium,
                    self.l1_center_weight_objective_medium,
                    self.l1_cholesky_weight_objective_medium,
                ],
            },
            "construction_small": {
                "objective": [
                    self.bce_weight_objective_high,
                    self.l1_center_weight_objective_high,
                    self.l1_cholesky_weight_objective_high,
                ],
            },
            "pole": {
                "objective": [
                    self.bce_weight_objective_medium,
                    self.l1_center_weight_objective_medium,
                    self.l1_cholesky_weight_objective_medium,
                ],
            },
            "traffic_control": {
                "objective": [
                    self.bce_weight_objective_medium,
                    self.l1_center_weight_objective_medium,
                    self.l1_cholesky_weight_objective_medium,
                ],
            },
            "object": {
                "objective": [
                    self.bce_weight_objective_medium,
                    self.l1_center_weight_objective_medium,
                    self.l1_cholesky_weight_objective_medium,
                ],
            },
        }

    @property
    def colors_list(self) -> List[Tuple[int, int, int]]:
        return [
            self.ground_color,
            self.terrain_color,
            self.sidewalk_color,
            self.parking_color,
            self.road_color,
            self.vegetation_cuboid_color,
            self.vegetation_ellipsoid_color,
            self.vehicle_big_color,
            self.vehicle_small_color,
            self.two_wheelers_color,
            self.human_color,
            self.construction_big_color,
            self.construction_small_color,
            self.pole_color,
            self.traffic_control_color,
            self.object_color,
        ]

    @property
    def evaluation_params(self) -> Dict:
        """Extract evaluation parameters from RVAEConfig."""
        return {
            "dist_fcn": self.dist_fcn,
            "dist_ths": self.dist_ths,
            "dist_th_tp": self.dist_th_tp,
            "min_recall": self.min_recall,
            "min_precision": self.min_precision,
            "max_boxes_per_sample": self.max_boxes_per_sample,
            "mean_ap_weight": self.mean_ap_weight,
            "output_dir": self.output_dir,
            "verbose": self.verbose,
            "plot_examples": self.plot_examples,
            "render_curves": self.render_curves,
        }
