import pandas as pd
import torch
import itertools
import numpy as np
import open3d as o3d

from typing import List, Union, Tuple
from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger
from pritti.common.features.latent_feature import Latent
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.script.builders.diffusion_builder import (
    build_pipeline_from_checkpoint,
    build_accelerator,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.autoencoder.modeling.models.lvae.lvae_config import LVAEConfig
from pritti.diffusion.experiments.samples_visualization import save_screenshot
from pritti.diffusion.experiments.layouts_caching import make_3D_scene
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_torch_module_wrapper,
)
from pritti.common.utils.line_mesh import LineMesh

logger = get_logger(__name__, log_level="INFO")


def generate_overlapping_block(i_start, j_start, block_size=32, overlap=16, direction="up"):

    if direction == "right":
        block = [(i_start, i_start + block_size, j_start + overlap, j_start + block_size)]
    elif direction == "left":
        block = [(i_start, i_start + block_size, j_start, j_start + overlap)]
    elif direction == "up":
        block = [(i_start, i_start + overlap, j_start, j_start + block_size)]
    elif direction == "down":
        block = [(i_start + overlap, i_start + block_size, j_start, j_start + block_size)]
    elif direction == "up_right":
        block = [
            (i_start, i_start + block_size, j_start + overlap, j_start + block_size),
            (i_start, i_start + overlap, j_start + overlap, j_start + block_size),
        ]
    elif direction == "up_left":
        block = [
            (i_start, i_start + block_size, j_start, j_start + overlap),
            (i_start, i_start + overlap, j_start, j_start + overlap),
        ]
    elif direction == "down_right":
        block = [
            (i_start, i_start + block_size, j_start + overlap, j_start + block_size),
            (
                i_start + overlap,
                i_start + block_size,
                j_start + overlap,
                j_start + block_size,
            ),
        ]
    elif direction == "down_left":
        block = [
            (i_start, i_start + block_size, j_start, j_start + overlap),
            (i_start + overlap, i_start + block_size, j_start, j_start + overlap),
        ]
    else:
        raise ValueError(f"direction {direction} not recognized")

    block_tensor = torch.tensor(block, dtype=torch.int)

    return block_tensor


def shift_coords(i_start, i_end, j_start, j_end, direction, overlap=16):
    if direction == "right":
        return i_start, i_end, j_start - overlap, j_end - overlap
    elif direction == "left":
        return i_start, i_end, j_start + overlap, j_end + overlap
    elif direction == "up":
        return i_start + overlap, i_end + overlap, j_start, j_end
    elif direction == "down":
        return i_start - overlap, i_end - overlap, j_start, j_end
    else:
        raise ValueError(f"Invalid direction: {direction}")


def find_translation_offset(direction, offset_multiplier: Union[int, Tuple[int, int]], offset=32.0):
    if direction == "right":
        translation_offset = np.array([0.0, offset_multiplier * offset, 0.0])
    elif direction == "left":
        translation_offset = np.array([0.0, -offset_multiplier * offset, 0.0])
    elif direction == "up":
        translation_offset = np.array([offset_multiplier * offset, 0.0, 0.0])
    elif direction == "down":
        translation_offset = np.array([-offset_multiplier * offset, 0.0, 0.0])
    elif direction == "up_right":
        translation_offset = np.array([offset_multiplier[0] * offset, offset_multiplier[1] * offset, 0.0])
    elif direction == "up_left":
        translation_offset = np.array([offset_multiplier[0] * offset, -offset_multiplier[1] * offset, 0.0])
    elif direction == "down_right":
        translation_offset = np.array([-offset_multiplier[0] * offset, offset_multiplier[1] * offset, 0.0])
    elif direction == "down_left":
        translation_offset = np.array([-offset_multiplier[0] * offset, -offset_multiplier[0] * offset, 0.0])
    else:
        raise ValueError(f"Invalid direction: {direction}")
    return translation_offset


def get_conditioning_latent(direction, raster_latent, vector_latent):
    assert raster_latent.ndim == 3 and vector_latent.ndim == 3

    half_c = raster_latent.shape[0]  # 32

    overlapping_block = generate_overlapping_block(i_start=0, j_start=0, direction=direction)  # torch.Size([1,4])

    i_start, i_end, j_start, j_end = overlapping_block[0]
    shifted_i_start, shifted_i_end, shifted_j_start, shifted_j_end = shift_coords(
        i_start, i_end, j_start, j_end, direction=direction
    )

    gt_latent = torch.zeros(
        (half_c * 2, *raster_latent.shape[1:]),
        dtype=raster_latent.dtype,
        device=raster_latent.device,
    )  # (64, 32, 32)
    gt_latent[:half_c, shifted_i_start:shifted_i_end, shifted_j_start:shifted_j_end] = raster_latent[
        :, i_start:i_end, j_start:j_end
    ]
    gt_latent[half_c:, shifted_i_start:shifted_i_end, shifted_j_start:shifted_j_end] = vector_latent[
        :, shifted_i_start:shifted_i_end, shifted_j_start:shifted_j_end
    ]

    gt_mask = torch.zeros_like(gt_latent)
    gt_mask[:, shifted_i_start:shifted_i_end, shifted_j_start:shifted_j_end] = 1  # 1: keep, 0: outpaint

    return gt_latent, gt_mask


def filtering_thresholds(direction):
    if direction == "right":
        x_min, x_max, y_min, y_max = None, None, 0.0, 32.0
    elif direction == "left":
        x_min, x_max, y_min, y_max = None, None, -32.0, 0.0
    elif direction == "up":
        x_min, x_max, y_min, y_max = 32.0, 64.0, None, None
    elif direction == "down":
        x_min, x_max, y_min, y_max = 0.0, 32.0, None, None
    elif direction == "up_right":
        x_min, x_max, y_min, y_max = 32.0, 64.0, 0.0, 32.0
    elif direction == "up_left":
        x_min, x_max, y_min, y_max = 32.0, 64.0, -32.0, 0.0
    elif direction == "down_right":
        x_min, x_max, y_min, y_max = 0.0, 32.0, 0.0, 32.0
    elif direction == "down_left":
        x_min, x_max, y_min, y_max = 0.0, 32.0, -32.0, 0.0
    else:
        raise ValueError(f"direction {direction} not recognized")
    return x_min, x_max, y_min, y_max


def shift_and_encode(
    latent: torch.Tensor,
    decoder,
    object_encoder,
    lvae_config: LVAEConfig,
    direction: str,
    offset_multiplier: int = 1,
):

    assert latent.ndim == 3

    # Decode and shift 3D non-ground primitives
    _, vectors_outpainted = decoder.decode(latent.unsqueeze(0))
    vectors_outpainted_unpacked = vectors_outpainted.unpack()
    vector_outpainted: PrimitiveVector = (
        vectors_outpainted_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(lvae_config)
    )
    translation_offset = find_translation_offset(direction, offset_multiplier=offset_multiplier)
    vector_outpainted_translated = vector_outpainted.clone().translate(-translation_offset).filter_primitives()

    # Re-encode shifted non-ground primitives
    vector_outpainted_translated_norm = (
        vector_outpainted_translated.clone()
        .normalize(lvae_config)
        .to_feature_tensor()
        .add_dimension()
        .to_device("cuda")
    )
    vector_latent_translated = object_encoder(vector_outpainted_translated_norm)
    vector_latent_translated, _ = torch.chunk(vector_latent_translated, 2, dim=1)  # (1, 32, 32, 32)
    vector_latent_translated = vector_latent_translated.squeeze(0)  # (32, 32, 32)
    return vector_latent_translated


def get_outpainted_scenes(
    latents_outpainted: List[torch.Tensor],
    rasters_outpainted: List[Raster],
    vectors_outpainted: List[PrimitiveVector],
    directions: List[str],
    lvae_config: LVAEConfig,
    offset_multiplier: Union[int, Tuple[int, int]],
    extrude: bool = False,
):

    outpainted_latents = {}
    outpainted_scenes = []
    outpainted_layouts = []

    for latent_outpainted, raster_outpainted, vector_outpainted, direction in zip(
        latents_outpainted, rasters_outpainted, vectors_outpainted, directions
    ):

        outpainted_latents[direction] = latent_outpainted

        raster_outpainted: Raster = raster_outpainted.torch_to_numpy(apply_sigmoid=True).denormalize(
            denormalize_minmax=True
        )
        vector_outpainted: PrimitiveVector = vector_outpainted.torch_to_numpy(apply_sigmoid=True).denormalize(
            lvae_config
        )

        translation_offset = find_translation_offset(direction, offset_multiplier)
        x_min, x_max, y_min, y_max = filtering_thresholds(direction)
        raster_outpainted_filtered = raster_outpainted.clone().filter_raster(
            x_min=x_min, x_max=x_max, y_min=y_min, y_max=y_max
        )
        vector_outpainted_filtered = vector_outpainted.clone().filter_primitives(
            x_min=x_min, x_max=x_max, y_min=y_min, y_max=y_max
        )

        if extrude:
            input_raster = raster_outpainted_filtered
        else:
            input_raster = raster_outpainted  # NOTE: Easy fix to blocky outpainted scenes (for visualizations)

        # Outpainted scene
        outpainted_meshes, layout = make_3D_scene(
            input_raster,
            vector_outpainted_filtered,
            translation_offset=translation_offset,
            extrude=extrude,
            lvae_config=lvae_config,
        )
        outpainted_scenes.append(outpainted_meshes["all_meshes"])
        outpainted_layouts.append(layout["objs"])

    return outpainted_latents, outpainted_scenes, outpainted_layouts


def get_original_region(square_size: int = 64):

    start_x, start_y, start_z = 0, -32, 0
    points = [
        [start_x, start_y, start_z],
        [start_x + square_size, start_y, start_z],
        [start_x + square_size, start_y + square_size, start_z],
        [start_x, start_y + square_size, start_z],
    ]

    # Define the square outline (connect corners)
    lines = [[0, 1], [1, 2], [2, 3], [3, 0]]

    # Create LineSet
    line_set = o3d.geometry.LineSet(
        points=o3d.utility.Vector3dVector(points),
        lines=o3d.utility.Vector2iVector(lines),
    )

    # Paint it red
    line_set.colors = o3d.utility.Vector3dVector([[1, 0, 0] for _ in lines])

    # Convert LineSet to LineMesh (with thickness)
    colors = [[1, 0, 0] for _ in lines]
    line_mesh = LineMesh(points, lines, colors=colors, radius=0.7)  # radius controls thickness

    return line_mesh


def run_outpainting(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert cfg.cache.latent_cache_path is not None, "cfg.cache.latent_cache_path is not specified for outpainting!"

    assert cfg.diffusion_checkpoint is not None, "cfg.diffusion_checkpoint is not specified for outpainting"

    num_outpainting_examples = cfg.outpainting.outpainting_examples
    outpainting_label = cfg.outpainting.label

    # Build accelerator
    accelerator = build_accelerator(cfg)

    # Determine device
    device = "cuda" if torch.cuda.is_available() else "cpu"

    # Build pre-trained diffusion pipeline
    logger.info("Building pipeline from checkpoint...")
    pipeline = build_pipeline_from_checkpoint(cfg)
    pipeline.to(device)
    logger.info("Building pipeline from checkpoint...DONE!")

    # Build pre-trained VAE
    logger.info("Building Autoencoder Module...")
    lvae_model = build_autoencoder_model(cfg)
    torch_module_wrapper = build_autoencoder_torch_module_wrapper(cfg, lvae_model)
    torch_module_wrapper = AutoencoderLightningModuleWrapper.load_from_checkpoint(
        cfg.autoencoder_checkpoint, model=torch_module_wrapper
    ).model
    torch_module_wrapper = torch_module_wrapper.to(device)
    encoder = torch_module_wrapper._encoder
    object_encoder = encoder._object_encoder
    logger.info("Building Autoencoder Module...DONE!")

    decoder = pipeline.decoder
    lvae_config = decoder.config

    scheduler_config = pipeline.scheduler.config

    latent_cache_path = Path(cfg.cache.latent_cache_path)

    target_name = "lvae_latent"
    target_paths = split_sample_paths(latent_cache_path, feature_names=[target_name])["val"]
    target_paths = [str(p) for p in target_paths]

    seed = 0
    np.random.seed(seed)
    np.random.shuffle(target_paths)
    target_paths_subset = np.random.choice(
        target_paths, min(len(target_paths), num_outpainting_examples), replace=False
    )

    # Save to CSV
    save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
    save_path.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(target_paths_subset, columns=["target_path"])
    df.to_csv(save_path / "target_paths_subset.csv", index=False)

    storing_mechanism = FeatureCachePickle()

    for scene_idx, target_path in enumerate(target_paths_subset):

        outpainted_scenes = []

        target_path = Path(target_path)

        target_path = target_path / target_name
        latent = storing_mechanism.load_computed_feature_from_folder(target_path, Latent)
        latent_tensor = torch.tensor(latent.mu, device="cuda")  # (64, 32, 32)

        # Decode the selected latent (original scene)
        rasters, vectors = decoder.decode(latent_tensor.unsqueeze(0))
        rasters_unpacked = rasters.unpack()
        vectors_unpacked = vectors.unpack()

        assert len(rasters_unpacked) == len(vectors_unpacked) == 1

        raster: Raster = rasters_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(denormalize_minmax=True)
        vector: PrimitiveVector = vectors_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(lvae_config)

        # Original scene
        original_meshes, _ = make_3D_scene(raster, vector, extrude=False, lvae_config=lvae_config)

        # R, L, U, D blocks
        directions = ["right", "left", "up", "down"]
        num_directions = len(directions)

        scene_gt_latents, scene_gt_masks = [], []
        for direction in directions:

            # Shifting of non-ground primitives in the 3D primitive space
            translation_offset = find_translation_offset(direction, offset_multiplier=1)
            vector_translated = vector.clone().translate(-translation_offset).filter_primitives()

            # Re-encode non-ground primitives
            vector_translated_norm = (
                vector_translated.clone().normalize(lvae_config).to_feature_tensor().add_dimension().to_device(device)
            )
            vector_latent_translated = object_encoder(vector_translated_norm)
            vector_latent_translated, _ = torch.chunk(vector_latent_translated, 2, dim=1)  # (1, 32, 32, 32)
            vector_latent_translated = vector_latent_translated.squeeze(0)  # (32, 32, 32)

            half_c = latent_tensor.shape[0] // 2
            raster_latent = latent_tensor[:half_c]  # (32, 32, 32)

            gt_latent, gt_mask = get_conditioning_latent(direction, raster_latent, vector_latent_translated)
            scene_gt_latents.append(gt_latent)
            scene_gt_masks.append(gt_mask)

        gt_latents = torch.stack(scene_gt_latents, dim=0)  # (num_directions, 64, 32, 32)
        gt_masks = torch.stack(scene_gt_masks, dim=0)  # (num_directions, 64, 32, 32)
        gt_labels = [outpainting_label] * len(gt_latents)  # (num_directions,)

        latents_outpainted, rasters_outpainted, vectors_outpainted = pipeline.inpaint(
            gt_latents=gt_latents,
            gt_masks=gt_masks,
            gt_labels=gt_labels,
            guidance_scale=cfg.guidance_scale,
            num_inference_timesteps=cfg.num_inference_timesteps,
            scheduler_config=scheduler_config,
        )

        assert len(latents_outpainted) == len(rasters_outpainted) == len(vectors_outpainted) == num_directions

        scene_outpainted_latents, scene_outpainted_scenes, _ = get_outpainted_scenes(
            latents_outpainted,
            rasters_outpainted,
            vectors_outpainted,
            directions,
            lvae_config,
            offset_multiplier=1,
        )

        assert len(scene_outpainted_latents) == len(scene_outpainted_scenes) == num_directions

        scene_outpainted_scenes = list(itertools.chain.from_iterable(scene_outpainted_scenes))
        outpainted_scenes.append(scene_outpainted_scenes)

        # Add UR, UL, DR, DL blocks
        directions = ["up_right", "up_left", "down_right", "down_left"]
        num_directions = len(directions)

        scene_gt_latents, scene_gt_masks = [], []
        for direction in directions:

            first_block, second_block = direction.split("_")

            overlapping_block = generate_overlapping_block(
                i_start=0, j_start=0, direction=direction
            )  # torch.Size([2,4])

            i_start_first, i_end_first, j_start_first, j_end_first = overlapping_block[0]
            i_start_second, i_end_second, j_start_second, j_end_second = overlapping_block[1]

            (
                shifted_i_start_first,
                shifted_i_end_first,
                shifted_j_start_first,
                shifted_j_end_first,
            ) = shift_coords(
                i_start_first,
                i_end_first,
                j_start_first,
                j_end_first,
                direction=second_block,
            )
            (
                shifted_i_start_second,
                shifted_i_end_second,
                shifted_j_start_second,
                shifted_j_end_second,
            ) = shift_coords(
                i_start_second,
                i_end_second,
                j_start_second,
                j_end_second,
                direction=first_block,
            )

            first_latent = scene_outpainted_latents[first_block]  # (64, 32, 32)
            first_latent_ground, _ = torch.chunk(first_latent, 2, dim=0)
            first_latent_non_ground = shift_and_encode(first_latent, decoder, object_encoder, lvae_config, second_block)

            second_latent = scene_outpainted_latents[second_block]  # (64, 32, 32)
            second_latent_ground, _ = torch.chunk(second_latent, 2, dim=0)
            second_latent_non_ground = shift_and_encode(
                second_latent, decoder, object_encoder, lvae_config, first_block
            )

            gt_latent = torch.zeros_like(first_latent)
            half_c = first_latent.shape[0] // 2
            gt_latent[
                :half_c,
                shifted_i_start_first:shifted_i_end_first,
                shifted_j_start_first:shifted_j_end_first,
            ] = first_latent_ground[:, i_start_first:i_end_first, j_start_first:j_end_first]
            gt_latent[
                half_c:,
                shifted_i_start_first:shifted_i_end_first,
                shifted_j_start_first:shifted_j_end_first,
            ] = first_latent_non_ground[
                :,
                shifted_i_start_first:shifted_i_end_first,
                shifted_j_start_first:shifted_j_end_first,
            ]
            gt_latent[
                :half_c,
                shifted_i_start_second:shifted_i_end_second,
                shifted_j_start_second:shifted_j_end_second,
            ] = second_latent_ground[:, i_start_second:i_end_second, j_start_second:j_end_second]
            gt_latent[
                half_c:,
                shifted_i_start_second:shifted_i_end_second,
                shifted_j_start_second:shifted_j_end_second,
            ] = second_latent_non_ground[
                :,
                shifted_i_start_second:shifted_i_end_second,
                shifted_j_start_second:shifted_j_end_second,
            ]
            scene_gt_latents.append(gt_latent)

            gt_mask = torch.zeros_like(first_latent)
            gt_mask[
                :,
                shifted_i_start_first:shifted_i_end_first,
                shifted_j_start_first:shifted_j_end_first,
            ] = 1
            gt_mask[
                :,
                shifted_i_start_second:shifted_i_end_second,
                shifted_j_start_second:shifted_j_end_second,
            ] = 1
            scene_gt_masks.append(gt_mask)

        gt_latents = torch.stack(scene_gt_latents, dim=0)  # (num_directions, 64, 32, 32)
        gt_masks = torch.stack(scene_gt_masks, dim=0)  # (num_directions, 64, 32, 32)

        latents_outpainted, rasters_outpainted, vectors_outpainted = pipeline.inpaint(
            gt_latents=gt_latents,
            gt_masks=gt_masks,
            gt_labels=gt_labels,
            guidance_scale=cfg.guidance_scale,
            num_inference_timesteps=cfg.num_inference_timesteps,
            scheduler_config=scheduler_config,
        )

        assert len(latents_outpainted) == len(rasters_outpainted) == len(vectors_outpainted) == num_directions

        _, scene_outpainted_scenes, _ = get_outpainted_scenes(
            latents_outpainted,
            rasters_outpainted,
            vectors_outpainted,
            directions,
            lvae_config,
            offset_multiplier=(1, 1),
        )

        assert len(scene_outpainted_scenes) == num_directions

        scene_outpainted_scenes = list(itertools.chain.from_iterable(scene_outpainted_scenes))
        outpainted_scenes.append(scene_outpainted_scenes)

        scene_original_meshes = original_meshes["all_meshes"]
        scene_outpainted_meshes = list(itertools.chain.from_iterable(outpainted_scenes))

        save_screenshot(
            scene_original_meshes,
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}.png",
        )

        original_region = get_original_region()
        save_screenshot(
            scene_original_meshes + scene_outpainted_meshes + [original_region],
            lookat_custom=np.array([32, 0, 0], dtype=float),
            eye_custom=np.array([-20, 0, -50], dtype=float),
            save_file=save_path / f"{scene_idx}_outpainted.png",
        )
