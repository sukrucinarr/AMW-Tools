"""FoundationPose++ RGB-D registration, Cutie image tracking and Kalman-assisted refinement."""

import logging
import os
import sys
import tempfile
import traceback
from multiprocessing.connection import Connection
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from scipy.spatial.transform import Rotation

# FoundationPose++ registration and tracking parameters used for policy evaluation.
MIN_DEPTH_PIXELS = 5
REGISTRATION_ITERATIONS = 5
TRACKING_ITERATIONS = 2
KALMAN_MEASUREMENT_NOISE_SCALE = 0.05


def object_mesh(path):
    """Assemble visible URDF geometry in the target frame, with movable joints at rest."""
    import trimesh

    xml = ElementTree.parse(path)
    links = {n.get("name"): n for n in xml.findall("link")}
    edges = {j.find("child").get("link"): j for j in xml.findall("joint")}

    def origin(node):
        tf = np.eye(4)
        tag = node.find("origin")
        if tag is not None:
            tf[:3, 3] = np.fromstring(tag.get("xyz", "0 0 0"), sep=" ")
            tf[:3, :3] = Rotation.from_euler(
                "xyz", np.fromstring(tag.get("rpy", "0 0 0"), sep=" ")
            ).as_matrix()
        return tf

    parts = []
    for name, link in links.items():
        tf = np.eye(4)
        while name in edges:
            joint = edges[name]
            tf = origin(joint) @ tf
            name = joint.find("parent").get("link")
        for visual in link.findall("visual"):
            spec = visual.find("geometry/mesh")
            if spec is not None:
                mesh = trimesh.load(path.parent / spec.get("filename"), force="mesh")
                color = visual.find("material/color")
                if color is not None:
                    mesh.visual.vertex_colors = (255 * np.fromstring(color.get("rgba"), sep=" ")).astype(
                        np.uint8
                    )
                mesh.apply_scale(np.fromstring(spec.get("scale", "1 1 1"), sep=" "))
                mesh.apply_transform(tf @ origin(visual))
                parts.append(mesh)
    return trimesh.util.concatenate(parts)


class Tracker:
    def __init__(self, models, intrinsics, device, scratch):
        root = Path(os.environ["DEMOHLM_FP_ROOT"]).resolve()
        sys.path[:0] = [str(root / p) for p in ("src", "FoundationPose", "Cutie", ".")]
        import torch
        from estimater import FoundationPose, PoseRefinePredictor, ScorePredictor, dr
        from VOT import Cutie

        logging.getLogger().setLevel(logging.WARNING)
        torch.cuda.set_device(device)
        self.K = intrinsics
        self.template = Cutie()
        scorer, refiner = ScorePredictor(), PoseRefinePredictor()
        context = dr.RasterizeCudaContext(device=device)
        self.estimators = {}
        for label, path in models.items():
            mesh = object_mesh(Path(path))
            self.estimators[label] = FoundationPose(
                model_pts=mesh.vertices,
                model_normals=mesh.vertex_normals,
                mesh=mesh,
                scorer=scorer,
                refiner=refiner,
                glctx=context,
                debug=0,
                debug_dir=scratch,
            )
            self.estimators[label].diameter = float(self.estimators[label].diameter)
        self.streams = {}

    def update(self, index, label, rgb, depth, mask, camera_pose):
        from copy import copy

        import torch
        from cutie.inference.inference_core import InferenceCore
        from obj_pose_track import (
            get_6d_pose_arr_from_mat,
            get_mat_from_6d_pose_arr,
            get_pose_xy_from_image_point,
        )
        from utils.kalman_filter_6d import KalmanFilter6D

        est = self.estimators[label]
        camera = np.eye(4)
        camera[:3, :3] = Rotation.from_quat(camera_pose[3:]).as_matrix()
        camera[:3, 3] = camera_pose[:3]
        current = self.streams.get(index)
        if current is None or current[0] != label:
            if np.count_nonzero(mask & (depth > 0)) < MIN_DEPTH_PIXELS:
                self.streams.pop(index, None)
                return None
            image_tracker = copy(self.template)
            image_tracker.cutie_processor = InferenceCore(self.template.cutie, cfg=self.template.cutie.cfg)
            image_tracker.cutie_processor.max_internal_size = -1
            image_tracker.initialize(rgb, {"mask": mask.astype(np.uint8)})
            est.pose_last = None
            pose = est.register(
                K=self.K, rgb=rgb, depth=depth, ob_mask=mask, iteration=REGISTRATION_ITERATIONS
            )
            if est.pose_last is None:
                return None
            kf = KalmanFilter6D(KALMAN_MEASUREMENT_NOISE_SCALE)
            world = camera @ est.pose_last.cpu().numpy().reshape(4, 4)
            state = kf.initiate(get_6d_pose_arr_from_mat(world))
        else:
            _, image_tracker, kf, state = current
            x, y, w, h = image_tracker.track(rgb)
            if w <= 0 or h <= 0 or not np.any(depth[max(0, y) : y + h, max(0, x) : x + w]):
                self.streams.pop(index)
                return None
            # Transport the prior through the measured head motion before the Cutie correction.
            world = get_mat_from_6d_pose_arr(state[0][:6])
            prior = np.linalg.solve(camera, world)
            prior[:2, 3] = get_pose_xy_from_image_point(
                torch.from_numpy(prior), self.K, x + w / 2, y + h / 2
            )
            est.pose_last = torch.as_tensor(prior, dtype=torch.float32, device=est.pts.device)[None]
            pose = est.track_one(rgb=rgb, depth=depth, K=self.K, iteration=TRACKING_ITERATIONS)
            world = camera @ est.pose_last.cpu().numpy().reshape(4, 4)
            state = kf.update(*state, get_6d_pose_arr_from_mat(world))
        self.streams[index] = (label, image_tracker, kf, kf.predict(*state))
        quat = Rotation.from_matrix(pose[:3, :3]).as_quat()
        return np.r_[pose[:3, 3], quat if quat[3] >= 0 else -quat]


def serve(channel, scratch):
    tracker = Tracker(*channel.recv(), scratch)
    channel.send(None)
    while True:
        try:
            batch = channel.recv()
        except EOFError:
            return
        if isinstance(batch, str):
            tracker.streams.clear()
            continue
        estimates = np.zeros((len(batch), 7), np.float32)
        estimates[:, 6] = 1
        valid = []
        for i, frame in enumerate(batch):
            pose = tracker.update(i, *frame)
            valid.append(pose is not None)
            if pose is not None:
                estimates[i] = pose
        channel.send((estimates, valid))


if __name__ == "__main__":
    with Connection(int(sys.argv[1])) as channel, tempfile.TemporaryDirectory() as scratch:
        try:
            serve(channel, scratch)
        except Exception:
            channel.send(traceback.format_exc())
