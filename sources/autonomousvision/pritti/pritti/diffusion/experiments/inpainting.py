import torch
import open3d as o3d
import pandas as pd
import numpy as np
from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger

from pritti.common.features.latent_feature import Latent
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.common.features.raster_feature import Raster
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.script.builders.diffusion_builder import (
    build_pipeline_from_checkpoint,
    build_accelerator,
)
from pritti.diffusion.experiments.samples_visualization import save_screenshot
from pritti.diffusion.experiments.layouts_caching import make_3D_scene
from pritti.common.utils.line_mesh import LineMesh

logger = get_logger(__name__, log_level="INFO")

INPAINTING_MODE_TO_STR = {
    0: "ground_non_ground",
    1: "upper_half",
    2: "lower_half",
    3: "left_half",
    4: "right_half",
}


def get_inpainting_region(inpainting_mode: int):
    # Parameters
    square_size = 64
    start_z = 0
    if inpainting_mode == 1:  # upper half
        start_x, start_y = 32, -32
        points = [
            [start_x, start_y, start_z],
            [start_x + square_size // 2, start_y, start_z],
            [start_x + square_size // 2, start_y + square_size, start_z],
            [start_x, start_y + square_size, start_z],
        ]
    elif inpainting_mode == 2:  # lower half
        start_x, start_y = 32, -32
        points = [
            [start_x, start_y, start_z],
            [start_x - square_size // 2, start_y, start_z],
            [start_x - square_size // 2, start_y + square_size, start_z],
            [start_x, start_y + square_size, start_z],
        ]
    elif inpainting_mode == 3:  # left half
        start_x, start_y = 0, 0
        points = [
            [start_x, start_y, start_z],
            [start_x + square_size, start_y, start_z],
            [start_x + square_size, start_y - square_size // 2, start_z],
            [start_x, start_y - square_size // 2, start_z],
        ]
    elif inpainting_mode == 4:  # right half
        start_x, start_y = 0, 0
        points = [
            [start_x, start_y, start_z],
            [start_x + square_size, start_y, start_z],
            [start_x + square_size, start_y + square_size // 2, start_z],
            [start_x, start_y + square_size // 2, start_z],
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
    line_mesh = LineMesh(points, lines, colors=colors, radius=0.4)  # radius controls thickness

    return line_mesh


def run_inpainting(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert cfg.cache.latent_cache_path is not None, "cfg.cache.latent_cache_path is not specified for inpainting!"

    assert cfg.diffusion_checkpoint is not None, "cfg.diffusion_checkpoint is not specified for inpainting"

    latent_cache_path = Path(cfg.cache.latent_cache_path)

    # Build accelerator
    accelerator = build_accelerator(cfg)

    logger.info("Building pipeline from checkpoint...")
    pipeline = build_pipeline_from_checkpoint(cfg)
    pipeline.to("cuda")
    logger.info("Building pipeline from checkpoint...DONE!")

    decoder = pipeline.decoder

    scheduler_config = pipeline.scheduler.config
    keys_to_keep = [
        "num_train_timesteps",
        "beta_start",
        "beta_end",
        "beta_schedule",
        "trained_betas",
        "clip_sample",
    ]
    repaint_scheduler_config = {k: scheduler_config[k] for k in keys_to_keep if k in scheduler_config}
    lvae_config = decoder.config

    target_name = "lvae_latent"
    target_paths = split_sample_paths(latent_cache_path, feature_names=[target_name])["val"]
    target_paths = [str(p) for p in target_paths]

    seed = 0
    np.random.seed(seed)
    np.random.shuffle(target_paths)
    num_inpainting_examples = cfg.inpainting.inpainting_examples
    target_paths_subset = np.random.choice(target_paths, min(len(target_paths), num_inpainting_examples), replace=False)

    # Save to CSV
    save_path = Path(cfg.output_dir) / "visualizations" / f"seed_{seed}"
    save_path.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(target_paths_subset, columns=["target_path"])
    df.to_csv(save_path / "target_paths_subset.csv", index=False)

    storing_mechanism = FeatureCachePickle()

    for scene_idx, target_path in enumerate(target_paths_subset):
        scene_masks = []

        target_path = Path(target_path)
        target_path = target_path / target_name
        latent = storing_mechanism.load_computed_feature_from_folder(target_path, Latent)
        latent_tensor = torch.tensor(latent.mu, device="cuda")

        half_c = latent_tensor.shape[-3] // 2
        half_h = latent_tensor.shape[-2] // 2
        half_w = latent_tensor.shape[-1] // 2

        # Ground -> non-ground
        mask = torch.ones_like(latent_tensor)
        mask[half_c:, :, :] = 0  # 0 means inpaint, 1 means keep GT
        scene_masks.append(mask)

        # Upper-half inpainting
        mask = torch.ones_like(latent_tensor)
        mask[:, :half_h, :] = 0
        scene_masks.append(mask)

        # Lower-half inpainting
        mask = torch.ones_like(latent_tensor)
        mask[:, half_h:, :] = 0
        scene_masks.append(mask)

        # Left-half inpainting
        mask = torch.ones_like(latent_tensor)
        mask[:, :, :half_w] = 0
        scene_masks.append(mask)

        # Right-half inpainting
        mask = torch.ones_like(latent_tensor)
        mask[:, :, half_w:] = 0
        scene_masks.append(mask)

        gt_masks = torch.stack(scene_masks, dim=0)  # (5, 64, 32, 32)
        gt_latents = latent_tensor.unsqueeze(0).expand(5, -1, -1, -1)  # (5, 64, 32, 32)
        gt_labels = [1] * len(gt_latents)

        scene_latents = gt_latents[0, :, :, :].unsqueeze(0)
        rasters, vectors = decoder.decode(scene_latents)
        rasters_unpacked = rasters.unpack()
        vectors_unpacked = vectors.unpack()

        assert len(rasters_unpacked) == len(vectors_unpacked) == 1

        scene_raster: Raster = (
            rasters_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(denormalize_minmax=True)
        )
        scene_vector: PrimitiveVector = vectors_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(lvae_config)

        # Original scene
        scene_meshes, _ = make_3D_scene(
            raster=scene_raster,
            primitive_vector=scene_vector,
            lvae_config=lvae_config,
        )

        _, rasters_inpainted, vectors_inpainted = pipeline.inpaint(
            gt_labels=gt_labels,
            gt_masks=gt_masks,
            gt_latents=gt_latents,
            guidance_scale=cfg.guidance_scale,
            num_inference_timesteps=cfg.num_inference_timesteps,
            scheduler_config=repaint_scheduler_config,
        )

        assert len(rasters_inpainted) == len(vectors_inpainted) == 5

        for inpainting_mode, (
            scene_raster_inpainted,
            scene_vector_inpainted,
        ) in enumerate(zip(rasters_inpainted, vectors_inpainted)):

            # Original scene
            if inpainting_mode == 0:
                save_screenshot(
                    scene_meshes["all_meshes"],
                    lookat_custom=np.array([32, 0, 0], dtype=float),
                    eye_custom=np.array([-20, 0, -50], dtype=float),
                    save_file=save_path / f"{scene_idx}.png",
                )

            scene_raster_inpainted: Raster = scene_raster_inpainted.torch_to_numpy(apply_sigmoid=True).denormalize(
                denormalize_minmax=True
            )

            scene_vector_inpainted: PrimitiveVector = scene_vector_inpainted.torch_to_numpy(
                apply_sigmoid=True
            ).denormalize(lvae_config)

            # Inpainted scene
            scene_inpainted_meshes, _ = make_3D_scene(
                raster=scene_raster_inpainted,
                primitive_vector=scene_vector_inpainted,
                lvae_config=lvae_config,
            )
            if inpainting_mode != 0:
                inpainting_region = get_inpainting_region(inpainting_mode)
                save_screenshot(
                    scene_inpainted_meshes["all_meshes"] + [inpainting_region],
                    lookat_custom=np.array([32, 0, 0], dtype=float),
                    eye_custom=np.array([-20, 0, -50], dtype=float),
                    save_file=save_path / f"{scene_idx}_{INPAINTING_MODE_TO_STR[inpainting_mode]}.png",
                )
            else:
                save_screenshot(
                    scene_inpainted_meshes["all_meshes"],
                    lookat_custom=np.array([32, 0, 0], dtype=float),
                    eye_custom=np.array([-20, 0, -50], dtype=float),
                    save_file=save_path / f"{scene_idx}_{INPAINTING_MODE_TO_STR[inpainting_mode]}.png",
                )

    return None
