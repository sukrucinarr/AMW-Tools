import torch
import itertools
import numpy as np
import open3d as o3d
import pandas as pd

from pathlib import Path
from omegaconf import DictConfig
from accelerate.logging import get_logger
from sklearn.neighbors import NearestNeighbors

from pritti.common.features.latent_feature import Latent
from pritti.common.features.raster_feature import Raster, RasterIndex, GROUND_PRIMITIVES
from pritti.common.features.primitive_vector_feature import PrimitiveVector
from pritti.diffusion.experiments.centerline import extract_centerlines
from pritti.preprocessing.feature_storing import FeatureCachePickle
from pritti.diffusion.dataset.lvae_latent_dataset import MAP_ID_TO_RANGE_STR
from pritti.script.builders.diffusion_builder import (
    build_pipeline_from_checkpoint,
    build_accelerator,
)
from pritti.autoencoder.data_loader.autoencoder_datamodule import split_sample_paths
from pritti.diffusion.experiments.outpainting import (
    get_outpainted_scenes,
    find_translation_offset,
    shift_and_encode,
    get_conditioning_latent,
    get_original_region,
)
from pritti.diffusion.experiments.samples_visualization import save_screenshot
from pritti.diffusion.experiments.layouts_caching import make_3D_scene
from pritti.autoencoder.modeling.autoencoder_lightning_module_wrapper import (
    AutoencoderLightningModuleWrapper,
)
from pritti.script.builders.autoencoder_builder import (
    build_autoencoder_model,
    build_autoencoder_torch_module_wrapper,
)

logger = get_logger(__name__, log_level="INFO")


def get_o3d_pcd(points, color=np.array([1, 0, 0])):
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(points)
    colors = np.tile(color, (points.shape[0], 1))
    pcd.colors = o3d.utility.Vector3dVector(colors)
    return pcd


def imu_to_pixel_coordinates(
    imu_coords,
    pixel_height: int = 256,
    pixel_width: int = 256,
    front_extent: float = 64.0,
    side_extent: float = 32.0,
):
    """
    Converts an array of pixel coordinates to IMU coordinates.

    Args:
        imu_coords (np.ndarray): Nx2 array of (imu_x, imu_y) coordinates.

    Returns:
        np.ndarray: Nx2 array of (pixel_y, pixel_y) coordinates.
    """
    pixel_size_front = front_extent / pixel_height
    pixel_size_side = (2 * side_extent) / pixel_width

    pixel_x = (imu_coords[:, 1] + side_extent) / pixel_size_side
    pixel_y = (front_extent - imu_coords[:, 0]) / pixel_size_front

    return np.column_stack((pixel_y, pixel_x))


def compute_orientations(sampled_pts, origin_pt=np.array([0, 0, 0])):
    # Compute 2D direction vectors from origin to each sampled point
    directions = sampled_pts[:, :2] - origin_pt[:2]  # shape (N, 2)

    # Compute yaw angles
    yaws = np.arctan2(directions[:, 1], directions[:, 0])  # shape (N,)

    # Stack x, y, z and yaw
    poses = np.column_stack((sampled_pts, yaws))  # shape (N, 4)

    return poses


def pose_to_matrix(x, y, z, yaw):
    cos_yaw = np.cos(yaw)
    sin_yaw = np.sin(yaw)

    R = np.array([[cos_yaw, -sin_yaw, 0], [sin_yaw, cos_yaw, 0], [0, 0, 1]])

    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = [x, y, z]
    return T


def split_ground_mesh_by_label(vertices, faces, colors, labels, label):
    # Find all vertices with the road label
    idx_mask = labels == label
    idx_indices = np.nonzero(idx_mask)[0]

    if len(idx_indices) == 0:
        return o3d.geometry.TriangleMesh()  # No road vertices found

    old_to_new = {old_idx: new_idx for new_idx, old_idx in enumerate(idx_indices)}

    v_sub = vertices[idx_indices]
    c_sub = colors[idx_indices]

    # Filter faces where all 3 vertices are in the road set
    valid_faces = []
    for face in faces:
        if all(idx in old_to_new for idx in face):
            new_face = [old_to_new[idx] for idx in face]
            valid_faces.append(new_face)

    if not valid_faces:
        return o3d.geometry.TriangleMesh()  # No valid faces for road

    data = {
        "vertices": v_sub,
        "colors": c_sub,
        "faces": np.array(valid_faces),
    }

    mesh = o3d.geometry.TriangleMesh()
    mesh.vertices = o3d.utility.Vector3dVector(data["vertices"])
    mesh.vertex_colors = o3d.utility.Vector3dVector(data["colors"])
    mesh.triangles = o3d.utility.Vector3iVector(data["faces"])
    mesh.compute_vertex_normals()

    return mesh


def forward_dense_sampling(points, num_points=1000, search_radius=5.0, angle_threshold_deg=80):
    points = points[np.argsort(points[:, 0])]
    tree = NearestNeighbors(radius=search_radius).fit(points)

    selected = [points[0]]
    used = set([0])
    forward_vec = np.array([1.0, 0.0, 0.0])  # forward in +X

    while len(selected) < num_points:
        current = selected[-1]
        idxs = tree.radius_neighbors([current], return_distance=False)[0]
        candidates = [i for i in idxs if i not in used]

        if not candidates:
            break

        best_score = float("inf")
        best_point = None
        best_idx = None

        for i in candidates:
            vec = points[i] - current
            norm = np.linalg.norm(vec)
            if norm == 0:
                continue
            angle = np.arccos(np.clip(np.dot(vec[:3], forward_vec) / norm, -1.0, 1.0))
            angle_deg = np.degrees(angle)

            if angle_deg <= angle_threshold_deg:
                if norm < best_score:
                    best_score = norm
                    best_point = points[i]
                    best_idx = i

        if best_point is None:
            break

        selected.append(best_point)
        used.add(best_idx)

    return np.array(selected)


def run_iterative_outpainting(cfg: DictConfig) -> None:
    """
    Applies the diffusion model generate and cache scenarios.
    :param cfg: DictConfig. Configuration that is used to run the experiment.
    """

    assert cfg.cache.latent_cache_path is not None, "cfg.cache.latent_cache_path is not specified for outpainting!"

    assert cfg.diffusion_checkpoint is not None, "cfg.diffusion_checkpoint is not specified for outpainting"

    save_layout = cfg.outpainting.progressive.save_layout
    direction = cfg.outpainting.progressive.direction
    outpainting_label = cfg.outpainting.label
    num_outpainting_examples = cfg.outpainting.outpainting_examples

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

        skip_scene = False

        num_outpainted_blocks = 0
        outpainted_meshes_all = []
        layout_dict = {"objs": [], "type": "generated"}

        target_path = Path(target_path)
        target_path = target_path / target_name
        latent = storing_mechanism.load_computed_feature_from_folder(target_path, Latent)
        latent_tensor = torch.tensor(latent.mu, device="cuda")  # (64, 32, 32)

        # Decode the selected latent (original scene)
        rasters, vectors = decoder.decode(latent_tensor.unsqueeze(dim=0))
        rasters_unpacked = rasters.unpack()
        vectors_unpacked = vectors.unpack()

        assert len(rasters_unpacked) == len(vectors_unpacked) == 1

        raster: Raster = rasters_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(denormalize_minmax=True)
        vector: PrimitiveVector = vectors_unpacked[0].torch_to_numpy(apply_sigmoid=True).denormalize(lvae_config)

        extrude_meshes = True if save_layout else False
        original_meshes, layout = make_3D_scene(
            raster,
            vector,
            extrude=extrude_meshes,
            lvae_config=lvae_config,
        )
        layout_dict["objs"] = layout["objs"]

        centerlines = extract_centerlines(
            raster.road.mask,
            raster.road.data,
            direction,
            offset_multiplier=0,
        )  # (N, 3)
        if centerlines is None:
            continue
        centerlines_list = [centerlines]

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
        gt_latent = gt_latent.unsqueeze(0)  # (1, 64, 32, 32)
        gt_mask = gt_mask.unsqueeze(0)  # (1, 64, 32, 32)
        gt_label = [outpainting_label] * len(gt_latent)

        while num_outpainted_blocks < cfg.outpainting.progressive.target_blocks:

            offset_multiplier = num_outpainted_blocks + 1

            latents_outpainted, rasters_outpainted, vectors_outpainted = pipeline.inpaint(
                gt_latents=gt_latent,
                gt_masks=gt_mask,
                gt_labels=gt_label,
                guidance_scale=cfg.guidance_scale,
                num_inference_timesteps=cfg.num_inference_timesteps,
                scheduler_config=scheduler_config,
            )

            assert len(latents_outpainted) == len(rasters_outpainted) == len(vectors_outpainted) == 1

            raster_outpainted = (
                rasters_outpainted[0].torch_to_numpy(apply_sigmoid=True).denormalize(denormalize_minmax=True)
            )

            centerlines = extract_centerlines(
                raster_outpainted.road.mask,
                raster_outpainted.road.data,
                direction,
                offset_multiplier,
            )  # (N, 3)
            if centerlines is None:
                skip_scene = True
                break
            centerlines_list.append(centerlines)

            outpainted_latents, outpainted_meshes, outpainted_layouts = get_outpainted_scenes(
                latents_outpainted,
                rasters_outpainted,
                vectors_outpainted,
                [direction],
                lvae_config,
                offset_multiplier=offset_multiplier,
                extrude=extrude_meshes,
            )

            assert len(outpainted_latents) == len(outpainted_meshes) == len(outpainted_layouts) == 1

            outpainted_meshes = outpainted_meshes[0]
            outpainted_meshes_all.append(outpainted_meshes)

            outpainted_layouts = outpainted_layouts[0]
            layout_dict["objs"].extend(outpainted_layouts)

            outpainted_latent = outpainted_latents[direction]
            raster_latent, _ = torch.chunk(outpainted_latent, 2, dim=0)
            vector_latent = shift_and_encode(outpainted_latent, decoder, object_encoder, lvae_config, direction)
            gt_latent, gt_mask = get_conditioning_latent(direction, raster_latent, vector_latent)
            gt_latent = gt_latent.unsqueeze(0)
            gt_mask = gt_mask.unsqueeze(0)

            num_outpainted_blocks += 1

        if skip_scene:
            print(f"Skipping scene {scene_idx} due to missing centerlines in an outpainted block.")
            # continue

        outpainted_meshes_all = list(itertools.chain.from_iterable(outpainted_meshes_all))

        centerline_points = np.vstack(centerlines_list)
        sampled_centerline_points = forward_dense_sampling(centerline_points)  # (N, 3)

        if len(sampled_centerline_points) < 500:  # disconnected outpainted blocks
            print(f"Skipping scene {scene_idx} due to too few sampled centerline points.")
            # continue

        poses = compute_orientations(sampled_centerline_points)  # (N, 4)
        pose_matrices = [
            pose_to_matrix(x, y, z, yaw) for x, y, z, yaw in poses
        ]  # list of len N with 4*4 sampled_pose_to_origin matrices

        # normal_frame = o3d.geometry.TriangleMesh.create_coordinate_frame(size=3.0)
        # sampled_centerline_pcd = get_o3d_pcd(sampled_centerline_points)
        # o3d.visualization.draw_geometries(
        # original_meshes["all_meshes"] + outpainted_meshes_all + [sampled_centerline_pcd, normal_frame],
        # window_name="Outpainted Scene"
        # )

        # Save layout in the form of UrbanArchitect (separate entires for all primitives + sampled poses)
        if save_layout:
            objs = layout_dict["objs"]

            # Remove the old "ground" object
            layout_dict["objs"] = [obj for obj in layout_dict["objs"] if obj["name"] != "ground"]

            # Iterate over ground primitives and split them by name
            new_ground_objs = []
            for primitive in GROUND_PRIMITIVES:
                primitive_label = RasterIndex.get_id(name=primitive)
                for obj in objs:
                    if obj["name"] != "ground":
                        continue
                    obj_vertices = obj["vertices"]
                    obj_faces = obj["faces"]
                    obj_vertex_colors = obj["vertex_colors"]
                    obj_vertex_labels = obj["vertex_labels"]
                    primitive_mesh = split_ground_mesh_by_label(
                        obj_vertices,
                        obj_faces,
                        obj_vertex_colors,
                        obj_vertex_labels,
                        label=primitive_label,
                    )

                    if len(primitive_mesh.vertices) == 0:
                        continue

                    new_ground_objs.append(
                        {
                            "vertices": np.asarray(primitive_mesh.vertices),
                            "faces": np.asarray(primitive_mesh.triangles),
                            "vertex_colors": np.asarray(primitive_mesh.vertex_colors),
                            "name": primitive,
                            "transform": np.eye(4),
                        }
                    )

            # Append new primitive objects to layout
            layout_dict["objs"].extend(new_ground_objs)
            layout_dict["sampled_poses"] = sampled_centerline_points
            layout_dict["poses"] = pose_matrices

            layout_save_path = Path(cfg.output_dir) / "layout_cache"
            layout_save_path.mkdir(parents=True, exist_ok=True)
            layout_save_path = layout_save_path / f"layout_{scene_idx}.npy"
            np.save(layout_save_path, layout_dict)

        else:
            # Original Scene
            # save_screenshot(
            # original_meshes["all_meshes"],
            # lookat_custom=np.array([32, 0, 0], dtype=float),
            # eye_custom=np.array([-20, 0, -50], dtype=float),
            # save_file=save_path / f"{scene_idx}.png",
            # )

            if direction == "up":
                lookat_forward = (num_outpainted_blocks * 32 + 64) / 2
                lookat_right = 0
                lookat_custom = np.array([lookat_forward, lookat_right, 0], dtype=float)
            elif direction == "right" and num_outpainted_blocks == 5:
                lookat_forward = 32
                lookat_right = 64
                lookat_custom = np.array([lookat_forward, lookat_right, 0], dtype=float)
            elif direction == "left" and num_outpainted_blocks == 5:
                lookat_forward = 32
                lookat_right = -64  # or -80?
                lookat_custom = np.array([lookat_forward, lookat_right, 0], dtype=float)
            elif direction == "down" and num_outpainted_blocks == 5:
                lookat_forward = -48
                lookat_right = 0
                lookat_custom = np.array([lookat_forward, lookat_right, 0], dtype=float)
            elif direction == "right" and num_outpainted_blocks == 4:
                lookat_forward = 32
                lookat_right = 64
                lookat_custom = np.array([lookat_forward, lookat_right, 0], dtype=float)
            else:
                raise NotImplementedError

            vegetation_range = MAP_ID_TO_RANGE_STR[outpainting_label] if outpainting_label != 3 else "null"
            original_region = get_original_region()

            if direction == "up":
                save_screenshot(
                    original_meshes["all_meshes"] + outpainted_meshes_all + [original_region],
                    lookat_custom=lookat_custom,
                    eye_custom=np.array([-20, 0, -300], dtype=float),
                    save_file=save_path / f"{scene_idx}_{direction}_{vegetation_range}.png",
                    render_bev=False,
                )

            save_screenshot(
                original_meshes["all_meshes"] + outpainted_meshes_all + [original_region],
                lookat_custom=lookat_custom,
                eye_custom=np.array([lookat_forward, lookat_right, -500]),
                save_file=save_path / f"{scene_idx}_{direction}_{vegetation_range}_bev.png",
                render_bev=True,
            )
