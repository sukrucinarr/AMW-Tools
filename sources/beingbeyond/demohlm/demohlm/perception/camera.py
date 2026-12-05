"""D435-style head cameras and a private connection to the vision Python environment."""

import os
import socket
import subprocess
import sys
from multiprocessing.connection import Connection
from pathlib import Path

import numpy as np
from isaacgym import gymapi

# isort: split
# Isaac Gym registers its native libraries before PyTorch loads CUDA.
import torch

from .parameters import (
    CAMERA_LINK,
    CAMERA_MOUNT_RPY_RAD,
    CAMERA_MOUNT_XYZ_M,
    DEPTH_RANGE_M,
    HORIZONTAL_FOV_DEG,
    IMAGE_SIZE_PX,
)


def head_mount():
    mount = gymapi.Transform()
    mount.p = gymapi.Vec3(*CAMERA_MOUNT_XYZ_M)
    mount.r = gymapi.Quat.from_euler_zyx(*CAMERA_MOUNT_RPY_RAD)
    return mount


class HeadCameras:
    def __init__(self, gym, sim, device, mount):
        self.gym, self.sim, self.device = gym, sim, device
        self.handles = []
        self.channel = self.worker = None
        self.props = gymapi.CameraProperties()
        self.props.width, self.props.height = IMAGE_SIZE_PX
        self.props.horizontal_fov = HORIZONTAL_FOV_DEG
        self.props.near_plane, self.props.far_plane = DEPTH_RANGE_M
        self.mount = mount

    def attach(self, env, robot):
        cam = self.gym.create_camera_sensor(env, self.props)
        head = self.gym.find_actor_rigid_body_handle(env, robot, CAMERA_LINK)
        self.gym.attach_camera_to_body(cam, env, head, self.mount, gymapi.FOLLOW_TRANSFORM)
        self.handles.append((env, cam))

    def start(self, models):
        env, cam = self.handles[0]
        proj = np.asarray(self.gym.get_camera_proj_matrix(self.sim, env, cam))
        w, h = self.props.width, self.props.height
        intrinsics = np.array(
            [[w * proj[0, 0] / 2, 0, w / 2], [0, h * proj[1, 1] / 2, h / 2], [0, 0, 1]], np.float32
        )
        parent, child = socket.socketpair()
        self.channel = Connection(parent.detach())
        python = os.environ.get("DEMOHLM_FP_PYTHON", sys.executable)
        environment = os.environ.copy()
        if "DEMOHLM_FP_PYTHON" in environment:
            environment.pop("PYTHONPATH", None)
        try:
            self.worker = subprocess.Popen(
                [python, str(Path(__file__).with_name("tracker.py")), str(child.fileno())],
                pass_fds=(child.fileno(),),
                env=environment,
            )
        finally:
            child.close()
        self.channel.send((models, intrinsics, self.device.index or 0))
        self.read()
        self.poses = torch.zeros(len(self.handles), 7, device=self.device)
        self.poses[:, 6] = 1
        self.visible = torch.zeros(len(self.handles), dtype=torch.bool, device=self.device)

    def read(self):
        result = self.channel.recv()
        if isinstance(result, str):
            raise RuntimeError(result)
        return result

    def reset(self):
        self.channel.send("reset")
        self.poses.zero_()
        self.poses[:, 6] = 1
        self.visible.zero_()

    def capture(self, labels, camera_world):
        self.gym.fetch_results(self.sim, True)
        self.gym.step_graphics(self.sim)
        self.gym.render_all_camera_sensors(self.sim)
        batch = []
        h, w = self.props.height, self.props.width
        for (env, camera), label, extrinsic in zip(self.handles, labels, camera_world.cpu().numpy()):

            def frame(kind):
                return self.gym.get_camera_image(self.sim, env, camera, kind)

            rgb = np.ascontiguousarray(frame(gymapi.IMAGE_COLOR).reshape(h, w, 4)[:, :, :3])
            depth = -frame(gymapi.IMAGE_DEPTH).reshape(h, w)
            depth[(~np.isfinite(depth)) | (depth <= 0) | (depth > self.props.far_plane)] = 0
            mask = frame(gymapi.IMAGE_SEGMENTATION).reshape(h, w) == label
            batch.append((label, rgb, depth, mask, extrinsic))
        self.channel.send(batch)
        estimates, valid = self.read()
        self.poses.copy_(torch.as_tensor(estimates, device=self.device))
        self.visible.copy_(torch.as_tensor(valid, device=self.device))

    def close(self):
        if self.channel is not None:
            self.channel.close()
        if self.worker is not None:
            self.worker.wait()
