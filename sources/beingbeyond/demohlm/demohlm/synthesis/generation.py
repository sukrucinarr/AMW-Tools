"""Locomotion, interpolation, object-relative approach and root-relative manipulation."""

from dataclasses import dataclass
from hashlib import sha256

import numpy as np
import torch

from ..geometry import compose, ground_frame, interpolate, relative, rpy
from ..kinematics.solver import WholeBodyIK, command_joints
from ..robot import IK_URDF
from ..settings import FALL_HEIGHT_M, GRIPPER_COMMANDS, POLICY_DT, POSTURE_COMMANDS, VELOCITY_COMMANDS
from ..sim.metrics import success


@dataclass(frozen=True)
class Approach:
    """Walking feedback in the pelvis frame. Gain components correspond to x, y and yaw."""

    position_tolerance_m: float = 0.05
    heading_tolerance_rad: float = 0.05
    blend_ticks: int = 10
    velocity_kp: tuple = (0.8, 2.4, 0.8)
    velocity_kd: tuple = (0.08, 0.12, 0.05)


APPROACH = Approach()


class Replay:
    def __init__(self, env, reference, ik):
        self.env, self.ik = env, ik
        self.approach = env.tensor(reference["object_targets"])
        self.manipulate = env.tensor(reference["root_targets"])
        self.contact = int(reference["contact_tick"])
        self.grip = env.tensor(reference["grip"])
        self.start = env.tensor(reference["start_from_object"])
        self.use_object_y = str(reference["heading_axis"]) == "y"
        self.cup_contact = None
        if "cup_contact_tick" in reference:
            self.cup_contact = int(reference["cup_contact_tick"])
            self.cup_approach = env.tensor(reference["cup_targets"])
            self.cup_manipulate = env.tensor(reference["cup_root_targets"])
        self.last_tick = len(self.grip) - 1
        self.kp, self.kd = env.tensor(APPROACH.velocity_kp), env.tensor(APPROACH.velocity_kd)

    def reset(self):
        env = self.env
        self.ik.reset()
        self.tick = torch.full((env.count,), -1, device=env.device, dtype=torch.long)
        self.initial = env.frames().clone()
        self.anchor = env.actor("robot").clone()
        self.post_contact = torch.zeros_like(self.tick, dtype=torch.bool)
        self.cup_stage = torch.zeros_like(self.post_contact)
        self.previous_error = None
        self.destination = compose(ground_frame(env.object_pose(), self.use_object_y), self.start)

    def action(self, active):
        env = self.env
        root = env.actor("robot")
        offset = relative(ground_frame(root), self.destination)
        error = torch.cat((offset[:, :2], rpy(offset[:, 3:])[:, 2:3]), -1)
        velocity = torch.zeros_like(error)
        if self.previous_error is not None:
            change = error - self.previous_error
            change[:, 2] = torch.atan2(change[:, 2].sin(), change[:, 2].cos())
            velocity = change / POLICY_DT
        self.previous_error = error
        action = env.rest_action()
        action[:, VELOCITY_COMMANDS] = error * self.kp + velocity * self.kd
        arrived = (
            active
            & (self.tick < 0)
            & (error[:, :2].norm(dim=-1) < APPROACH.position_tolerance_m)
            & (error[:, 2].abs() < APPROACH.heading_tolerance_rad)
        )
        self.tick[arrived] = 0
        self.initial[arrived] = env.frames()[arrived]

        sample = (self.tick - APPROACH.blend_ticks).clamp(0, self.last_tick)
        post = (self.tick >= APPROACH.blend_ticks) & (sample > self.contact)
        target = compose(env.object_pose()[:, None], self.approach[sample])
        manipulation = self.manipulate[sample]
        if self.cup_contact is not None:
            use_cup = env.pouring & (self.tick >= APPROACH.blend_ticks)
            target = torch.where(
                use_cup[:, None, None],
                compose(env.actor("cup")[:, None], self.cup_approach[sample]),
                target,
            )
            manipulation = torch.where(use_cup[:, None, None], self.cup_manipulate[sample], manipulation)
            post = torch.where(use_cup, sample > self.cup_contact, post)
            self.post_contact &= self.cup_stage == use_cup
            self.cup_stage = use_cup
        at_contact = post & ~self.post_contact
        self.anchor[at_contact] = root[at_contact]
        self.post_contact = post
        fraction = ((self.tick + 1) / APPROACH.blend_ticks).clamp(0, 1)[:, None, None]
        target = interpolate(self.initial, target, fraction)
        target = torch.where(post[:, None, None], compose(self.anchor[:, None], manipulation), target)
        ids = ((self.tick >= 0) & active).nonzero().flatten()
        if len(ids):
            local = relative(ground_frame(root[ids])[:, None], target[ids])
            q = self.ik.solve(ids, local)
            action[ids, VELOCITY_COMMANDS] = 0
            action[ids, POSTURE_COMMANDS] = command_joints(q)
            action[ids, GRIPPER_COMMANDS] = self.grip[sample[ids]]
            self.tick[ids] += 1
        finished = (self.tick > APPROACH.blend_ticks) & (sample == self.last_tick)
        return action, finished


@torch.inference_mode()
def generate(
    env, demo, output, trials, horizon, seed, successes=None, workers=None, demo_sha256=None, iterations=1
):
    ik = WholeBodyIK(env.count, env.device, env.task.gripper, workers, iterations)
    try:
        return _rollouts(env, Replay(env, demo, ik), output, trials, horizon, seed, successes, demo_sha256)
    finally:
        ik.close()


def _rollouts(env, planner, output, trials, horizon, seed, successes, demo_sha256):
    torch.manual_seed(seed)
    output.mkdir(parents=True, exist_ok=False)
    ik_model_hash = sha256(IK_URDF.read_bytes()).hexdigest()
    total = 0
    for start in range(0, trials, env.count):
        obs = env.reset()
        planner.reset()
        n = min(env.count, trials - start)
        active = torch.arange(env.count, device=env.device) < n
        lengths = torch.zeros_like(active, dtype=torch.long)
        observations, actions = [], []
        for t in range(1, horizon + 1):
            action, finished = planner.action(active)
            observations.append(obs)
            obs = env.step(action)
            actions.append(env.action)
            ok = success(env) & active
            lengths[ok] = t
            active &= ~(ok | finished | (env.actor("robot")[:, 2] < FALL_HEIGHT_M))
            if not active.any():
                break
        lengths = lengths[:n].cpu().numpy()
        keep = np.flatnonzero(lengths)

        def pack(history):
            values = torch.stack(history, 1)
            if not len(keep):
                return np.empty((0, values.shape[-1]), np.float32)
            return torch.cat([values[i, : lengths[i]] for i in keep]).cpu().numpy()

        shard = output / f"batch-{start:06d}.npz"
        pending = shard.with_name("." + shard.name)
        np.savez_compressed(
            pending,
            obs=pack(observations),
            action=pack(actions),
            lengths=lengths[keep],
            trials=n,
            seed=seed,
            task=env.name,
            ik_model_sha256=ik_model_hash,
            ik_iterations=planner.ik.iterations,
            ik_rotation="unit_xyzw_float64",
            demo_sha256=demo_sha256 or "",
            horizon=horizon,
            region=env.region or "default",
            pose_source=env.pose_source,
            scene_initialization="fresh_simulation_per_batch",
            **env.physics,
        )
        pending.replace(shard)
        total += len(keep)
        print(f"{env.name}  {total}/{start + n} successful", flush=True)
        if successes is not None and total >= successes:
            break
    return total
