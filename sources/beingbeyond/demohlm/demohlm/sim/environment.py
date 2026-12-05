"""Vectorized headless Isaac Gym scenes. Physics, AMO and high-level rates: 500/50/10 Hz."""

import os
from math import pi, sqrt
from pathlib import Path

from isaacgym import gymapi, gymtorch

# isort: split
# Isaac Gym registers its native libraries before PyTorch loads CUDA.
import torch

from .. import RESOURCES
from ..geometry import compose, inverse, multiply, relative, rotate, rpy, yaw_rotation
from ..perception.camera import HeadCameras, head_mount
from ..perception.parameters import (
    CAMERA_LINK,
    CUP_LABEL,
    NECK_GAIN,
    NECK_RATE_LIMIT_RAD_S,
    OBJECT_LABEL,
    OPTICAL_FRAME,
    SEARCH_PITCH_AMPLITUDE,
    SEARCH_PITCH_FREQUENCY_RATIO,
)
from ..robot import FINGER_CLOSED_RAD, GRIP_CLOSE_THRESHOLD, SIM_FRAME_PARENTS, task_frame_offsets
from ..settings import (
    AMO_COMMAND_ORDER,
    AMO_HEIGHT,
    BASE_COMMAND_SIZE,
    CONTROLLER_DT,
    CONTROLLER_HZ,
    GRIPPER_COMMANDS,
    NOMINAL_PELVIS_HEIGHT_M,
    PHYSICS_DT,
    PHYSICS_HZ,
    POLICY_COMMAND_ORDER,
    POLICY_HZ,
    UPPER_COMMANDS,
    VELOCITY_COMMANDS,
    Command,
)
from .control import Controller
from .parameters import PHYSICS
from .scenes import (
    PALM_CENTERS_M,
    POUR_TARGET_SWITCH_Y_M,
    REGION_NEAR_X_M,
    REGIONS,
    TABLE_SIZE_M,
    TASKS,
    WIDE_TABLE_SIZE_M,
    Actor,
)


class Simulation:
    def __init__(self, name, count, device="cuda:0", region=None, pose_source="state"):
        self.name, self.task = name, TASKS[name]
        self.count, self.device, self.region = count, torch.device(device), region
        self.pose_source = pose_source
        self.gym = gymapi.acquire_gym()
        self._episode_started = False
        self._create_scene()

    def _create_scene(self):
        name, count, pose_source = self.name, self.count, self.pose_source
        params = gymapi.SimParams()
        params.dt = PHYSICS_DT
        params.substeps = PHYSICS.substeps
        params.up_axis = gymapi.UP_AXIS_Z
        params.gravity = gymapi.Vec3(0, 0, PHYSICS.gravity_m_s2)
        params.use_gpu_pipeline = True
        params.physx.use_gpu = True
        params.physx.num_threads = PHYSICS.threads
        params.physx.solver_type = PHYSICS.tgs_solver
        params.physx.num_position_iterations = PHYSICS.position_iterations
        params.physx.num_velocity_iterations = PHYSICS.velocity_iterations
        if count > PHYSICS.dense_scene_envs:
            # Fallen humanoids can create dense mesh contacts late in a rollout.
            params.physx.max_gpu_contact_pairs = max(
                PHYSICS.default_contact_pairs, PHYSICS.contact_pairs_per_env * count
            )
        params.physx.contact_offset = PHYSICS.contact_offset_m
        params.physx.rest_offset = PHYSICS.rest_offset_m
        params.physx.contact_collection = gymapi.ContactCollection.CC_NEVER
        params.physx.default_buffer_size_multiplier = PHYSICS.buffer_multiplier
        params.physx.max_depenetration_velocity = PHYSICS.max_depenetration_m_s
        params.physx.bounce_threshold_velocity = PHYSICS.bounce_threshold_m_s
        self.physics = dict(
            dt=float(params.dt), substeps=int(params.substeps), rest_offset=float(params.physx.rest_offset)
        )
        gpu = self.device.index or 0
        self.sim = self.gym.create_sim(
            gpu, gpu if pose_source == "foundationpose++" else -1, gymapi.SIM_PHYSX, params
        )
        mount = head_mount()
        self.cameras = (
            HeadCameras(self.gym, self.sim, self.device, mount)
            if pose_source == "foundationpose++"
            else None
        )
        plane = gymapi.PlaneParams()
        plane.normal = gymapi.Vec3(0, 0, 1)
        plane.static_friction = plane.dynamic_friction = plane.restitution = 0
        self.gym.add_ground(self.sim, plane)
        robot = "g1_gripper_d435.urdf" if self.task.gripper else "g1_29dof_w_new_head_wo_hand.urdf"
        actors = [Actor("robot", "g1/" + robot, (0, 0, PHYSICS.robot_spawn_height_m)), *self.task.actors]
        assets = [self._asset(actor) for actor in actors]
        self.columns = {actor.name: i for i, actor in enumerate(actors)}
        self.height_supports = tuple(
            name for name in ("table", "cup") if name in self.columns and self.name != "PressCube"
        )
        self.links = {}
        spacing = PHYSICS.spacing_m
        for i in range(count):
            env = self.gym.create_env(
                self.sim,
                gymapi.Vec3(-spacing, -spacing, 0),
                gymapi.Vec3(spacing, spacing, spacing),
                max(1, int(sqrt(count))),
            )
            for actor, asset in zip(actors, assets):
                pose = gymapi.Transform()
                pose.p = gymapi.Vec3(*actor.xyz)
                pose.r = gymapi.Quat.from_euler_zyx(*actor.rpy)
                handle = self.gym.create_actor(
                    env,
                    asset,
                    pose,
                    actor.name,
                    i,
                    int(actor.name == "object" and name != "PushCart"),
                    {"object": OBJECT_LABEL, "cup": CUP_LABEL}.get(actor.name, 0),
                )
                if self.cameras and actor.name == "robot":
                    self.cameras.attach(env, handle)
                if actor.name in ("table", "board"):
                    props = self.gym.get_actor_rigid_shape_properties(env, handle)
                    for shape in props:
                        shape.friction, shape.rolling_friction, shape.restitution = (
                            PHYSICS.support_friction,
                            PHYSICS.support_rolling_friction,
                            0,
                        )
                    self.gym.set_actor_rigid_shape_properties(env, handle, props)
                if i == 0:
                    for link in self.gym.get_asset_rigid_body_names(asset):
                        self.links[(actor.name, link)] = self.gym.find_actor_rigid_body_index(
                            env, handle, link, gymapi.DOMAIN_ENV
                        )
        self.gym.prepare_sim(self.sim)
        if self.cameras:
            models = {
                label: self.asset_path(actors[self.columns[name]].asset)
                for name, label in (("object", OBJECT_LABEL), ("cup", CUP_LABEL))
                if name in self.columns
            }
            try:
                self.cameras.start(models)
            except BaseException:
                self.close()
                raise

        def acquire(getter, width):
            return gymtorch.wrap_tensor(getter(self.sim)).view(count, -1, width)

        self.roots = acquire(self.gym.acquire_actor_root_state_tensor, 13)
        self.dofs = acquire(self.gym.acquire_dof_state_tensor, 2)
        self.torque = self.dofs.new_zeros(self.dofs.shape[:2])
        self.bodies = acquire(self.gym.acquire_rigid_body_state_tensor, 13)
        self.refresh()
        self.initial_roots = self.roots.clone()
        self.control = Controller(
            count, self.task.gripper, self.device, self.gym.get_asset_dof_names(assets[0])
        )
        self.frame_offsets = self.tensor(task_frame_offsets())
        self.target_offset = self.tensor(self.task.target_offset) if self.task.target_offset else None
        props = self.gym.get_asset_dof_properties(assets[0])
        self.lower, self.upper = (self.tensor(props[key].copy()) for key in ("lower", "upper"))
        self.q = self.dofs[:, : len(self.lower), 0]
        self.dq = self.dofs[:, : len(self.lower), 1]
        p, q = mount.p, mount.r
        self.camera_offset = self.tensor([p.x, p.y, p.z, q.x, q.y, q.z, q.w])
        optical = self.tensor(OPTICAL_FRAME)
        self.camera_offset = compose(self.camera_offset, optical)
        self.grip = self.q.new_zeros(count, 2 if self.task.gripper else 0)
        # PhysX registers fixed colliders on the first physics step. Finish that step
        # at the nominal poses before reset moves a fixed target or its support.
        if self.height_supports or self.task.actors[0].fixed:
            self.gym.simulate(self.sim)
            self.gym.fetch_results(self.sim, True)
            self.refresh()

    def tensor(self, data):
        return torch.as_tensor(data, device=self.device, dtype=torch.float32)

    def _asset(self, actor):
        opt = gymapi.AssetOptions()
        opt.fix_base_link = actor.fixed
        opt.disable_gravity = not actor.gravity
        opt.collapse_fixed_joints = True
        opt.thickness = PHYSICS.asset_thickness_m
        opt.angular_damping = PHYSICS.asset_angular_damping
        if actor.name == "robot":
            opt.default_dof_drive_mode = gymapi.DOF_MODE_EFFORT
            opt.replace_cylinder_with_capsule = True
            opt.density, opt.armature, opt.thickness = (
                PHYSICS.robot_density,
                PHYSICS.robot_armature,
                PHYSICS.robot_thickness_m,
            )
            opt.angular_damping = opt.linear_damping = 0
            opt.max_angular_velocity = opt.max_linear_velocity = PHYSICS.robot_velocity_limit
        if actor.asset in ("table", "wide_table"):
            size = TABLE_SIZE_M if actor.asset == "table" else WIDE_TABLE_SIZE_M
            return self.gym.create_box(self.sim, *size, opt)
        opt.vhacd_enabled = actor.asset.startswith(("cabinet", "cart/"))
        opt.vhacd_params.resolution = PHYSICS.vhacd_resolution
        path = self.asset_path(actor.asset)
        return self.gym.load_asset(self.sim, str(path.parent), path.name, opt)

    @staticmethod
    def asset_path(asset):
        path = RESOURCES / "assets" / asset
        if not path.is_file():
            path = Path(os.environ.get("DEMOHLM_SCENE_ASSETS", RESOURCES / "assets")) / asset
            path = path.resolve(strict=True)
        return path

    def refresh(self):
        self.gym.refresh_dof_state_tensor(self.sim)
        self.gym.refresh_actor_root_state_tensor(self.sim)
        self.gym.refresh_rigid_body_state_tensor(self.sim)

    def actor(self, name):
        return self.roots[:, self.columns[name], :7]

    def link(self, name, actor="robot"):
        return self.bodies[:, self.links[actor, name], :7]

    def object_pose(self):
        link = self.task.target_link
        pose = self.link(link, "object") if link else self.actor("object")
        return compose(pose, self.target_offset) if self.target_offset is not None else pose

    def frames(self):
        return compose(
            torch.stack([self.link(name) for name in SIM_FRAME_PARENTS], dim=1), self.frame_offsets
        )

    def hand_positions(self):
        if self.task.gripper:
            return tuple(
                (
                    self.link(side + "_gripper_left_finger_tip")[:, :3]
                    + self.link(side + "_gripper_right_finger_tip")[:, :3]
                )
                / 2
                for side in ("left", "right")
            )
        hands = self.frames()[:, 1:]
        centers = self.tensor(PALM_CENTERS_M)
        palms = hands[:, :, :3] + rotate(hands[:, :, 3:], centers)
        return palms[:, 0], palms[:, 1]

    def task_target(self):
        obj = self.object_pose()
        if self.name == "PourWater":
            obj = torch.where(self.pouring[:, None], self.actor("cup"), obj)
        return obj

    def camera_ground_truth(self):
        pose = relative(self.camera_frame(), self.task_target())
        pose[:, 3:] *= torch.where(pose[:, 6:] < 0, -1.0, 1.0)
        return pose

    def camera_frame(self):
        return compose(self.link(CAMERA_LINK), self.camera_offset)

    def camera_pose(self):
        if self.cameras is None:
            return self.camera_ground_truth()
        pose = self.cameras.poses
        if self.target_offset is not None:
            pose = torch.where(self.cameras.visible[:, None], compose(pose, self.target_offset), pose)
            pose[:, 3:] *= torch.where(pose[:, 6:] < 0, -1.0, 1.0)
        return pose

    def capture(self):
        camera = self.camera_frame()

        def track_target():
            labels = torch.where(self.pouring, CUP_LABEL, OBJECT_LABEL)
            self.cameras.capture(labels.tolist(), camera)

        track_target()
        if self.name == "PourWater":
            world = compose(camera, self.cameras.poses)
            switch = ~self.pouring & self.cameras.visible & (world[:, 1] > POUR_TARGET_SWITCH_Y_M)
            if switch.any():
                self.pouring |= switch
                track_target()

    def observe(self):
        """Equation (6). Both robot variants expose the same 31 body joints and camera pose."""
        body = self.control.body
        return torch.cat(
            (
                self.q[:, body],
                self.dq[:, body],
                rpy(self.actor("robot")[:, 3:])[:, :2],
                self.camera_pose(),
            ),
            -1,
        )

    def rest_action(self):
        c = self.control
        commands = self.q.new_zeros(self.count, BASE_COMMAND_SIZE)
        commands[:, Command.HEIGHT] = NOMINAL_PELVIS_HEIGHT_M
        return torch.cat((commands, c.rest[c.arm + c.wrist].expand(self.count, -1), self.grip), -1)

    def reset(self, nominal=False, generator=None):
        if self._episode_started:
            # Restoring the state tensors leaves native physics state from the previous rollout.
            self.close()
            self._create_scene()
        self._episode_started = True
        c, t = self.control, self.task
        self.roots.copy_(self.initial_roots)
        self.roots[:, :, 7:] = 0
        self.dofs.zero_()
        self.q[:] = c.rest
        c.reset()
        self.grip.zero_()
        self.previous_holder = torch.zeros(self.count, 2, device=self.device, dtype=torch.bool)
        self.pouring = torch.zeros_like(self.previous_holder[:, 0])
        if self.name == "EraseBoard":
            self.wipe_start_y = self.q.new_full((self.count,), torch.inf)

        def sample(bounds):
            return self.q.new_empty(self.count).uniform_(*bounds, generator=generator)

        if not nominal:
            rx, ry, yaw = t.robot_x, t.robot_y, t.robot_yaw
            oy, oz, rot = t.object_y, t.object_z, t.object_yaw
            if self.region:
                # Table III gives translation widths and angular half-ranges.
                dx, dy, yaw, lat, height, rot = REGIONS[self.region]
                rx, ry, oy, oz = (REGION_NEAR_X_M - dx, REGION_NEAR_X_M), dy / 2, (0, lat), (-height, 0)
            robot, obj = self.actor("robot"), self.actor("object")
            robot[:, 0], robot[:, 1] = sample(rx), sample((-ry, ry))
            robot[:, 3:] = yaw_rotation(sample((-yaw, yaw)))
            y, z = sample(oy), sample(oz)
            obj[:, 1] += y
            obj[:, 2] += z
            rotation = yaw_rotation(sample((-rot, rot)))
            if self.name == "PressCube":
                angles = self.q.new_empty(self.count, 2).uniform_(-pi, pi, generator=generator)
                roll = yaw_rotation(angles[:, 0])[:, [2, 0, 1, 3]]
                pitch = yaw_rotation(angles[:, 1])[:, [0, 2, 1, 3]]
                rotation = multiply(rotation, multiply(pitch, roll))
            obj[:, 3:] = multiply(obj[:, 3:], rotation)
            for support in self.height_supports:
                self.actor(support)[:, 2] += z
        self.gym.set_actor_root_state_tensor(self.sim, gymtorch.unwrap_tensor(self.roots))
        self.gym.set_dof_state_tensor(self.sim, gymtorch.unwrap_tensor(self.dofs))
        self.gym.set_dof_actuation_force_tensor(self.sim, gymtorch.unwrap_tensor(self.torque.zero_()))
        self.gym.simulate(self.sim)
        self.refresh()
        self.initial_object = self.object_pose().clone()
        if self.name == "PushCart":
            self.initial_cart_x = self.actor("object")[:, 0].clone()
        if self.cameras:
            self.cameras.reset()
            self.search_angle = self.q.new_zeros(self.count)
            self.action = self.rest_action()
            self.capture()
        return self.observe()

    @torch.no_grad()
    def step(self, action):
        c = self.control
        if self.cameras:
            hold = self.action.clone()
            hold[:, VELOCITY_COMMANDS] = 0
            action = torch.where(self.cameras.visible[:, None], action, hold)
        cmd = action[:, list(AMO_COMMAND_ORDER)]
        cmd[:, AMO_HEIGHT] -= NOMINAL_PELVIS_HEIGHT_M
        cmd = cmd.clamp(c.cmd_low, c.cmd_high)
        target = self.q.clone()
        upper = c.arm + c.wrist
        target[:, upper] = action[:, UPPER_COMMANDS].clamp(self.lower[upper], self.upper[upper])
        if self.task.gripper:
            self.grip = (action[:, GRIPPER_COMMANDS] > GRIP_CLOSE_THRESHOLD).float()
            target[:, c.finger] = self.grip.repeat_interleave(len(FINGER_CLOSED_RAD), dim=-1) * c.closed
        executed = cmd[:, list(POLICY_COMMAND_ORDER)]
        executed[:, Command.HEIGHT] += NOMINAL_PELVIS_HEIGHT_M
        self.action = torch.cat((executed, target[:, upper], self.grip), dim=-1)
        torque = self.torque
        for _ in range(CONTROLLER_HZ // POLICY_HZ):
            root = self.actor("robot")
            omega = rotate(inverse(root)[:, 3:], self.roots[:, 0, 10:])
            target[:, c.lower_body] = c.target(
                self.q, self.dq, rpy(root[:, 3:])[:, :2], omega, cmd, target[:, c.arm]
            )
            # Optical x points right and y down. Positive G1 yaw/pitch turn right/down.
            neck_delta = CONTROLLER_DT * (NECK_GAIN * self.camera_pose()[:, :2]).clamp(
                -NECK_RATE_LIMIT_RAD_S, NECK_RATE_LIMIT_RAD_S
            )
            if self.cameras:
                self.search_angle += CONTROLLER_DT
                scan = torch.stack(
                    (
                        self.search_angle.cos(),
                        (SEARCH_PITCH_FREQUENCY_RATIO * self.search_angle).sin() * SEARCH_PITCH_AMPLITUDE,
                    ),
                    -1,
                )
                neck_delta = torch.where(self.cameras.visible[:, None], neck_delta, CONTROLLER_DT * scan)
            target[:, c.neck] = (self.q[:, c.neck] + neck_delta).clamp(
                self.lower[c.neck], self.upper[c.neck]
            )
            for _ in range(PHYSICS_HZ // CONTROLLER_HZ):
                torque[:, : self.q.shape[1]] = ((target - self.q) * c.kp - self.dq * c.kd).clamp(
                    -c.limit, c.limit
                )
                self.gym.set_dof_actuation_force_tensor(self.sim, gymtorch.unwrap_tensor(torque))
                self.gym.simulate(self.sim)
                self.gym.refresh_dof_state_tensor(self.sim)
            self.refresh()
        if self.name == "PourWater" and self.cameras is None:
            self.pouring |= self.object_pose()[:, 1] > POUR_TARGET_SWITCH_Y_M
        if self.cameras:
            self.capture()
        return self.observe()

    def close(self):
        if self.sim is not None:
            if self.cameras:
                self.cameras.close()
            self.gym.destroy_sim(self.sim)
            self.sim = None
