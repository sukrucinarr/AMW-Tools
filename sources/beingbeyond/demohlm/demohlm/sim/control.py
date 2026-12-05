"""The frozen AMO policy's observation layout and G1 actuator mapping."""

import torch

from .. import RESOURCES
from ..robot import ARM_JOINTS, FINGER_CLOSED_RAD, FINGER_JOINTS, LOWER_JOINTS, NECK, WRIST_JOINTS, actuator
from ..settings import (
    AMO_HEIGHT,
    AMO_ORIENTATION,
    AMO_PLANAR_VELOCITY,
    AMO_TURN,
    CONTROLLER_DT,
    NOMINAL_PELVIS_HEIGHT_M,
)
from .parameters import AMO


class Controller:
    def __init__(self, num_envs, gripper, device, joint_names):
        def tensor(values):
            return torch.tensor(values, dtype=torch.float32, device=device)

        # Isaac Gym names identify the checkpoint joints on both G1 hand variants.
        names = [n[: -len("_joint")] if n.endswith("_joint") else n for n in joint_names]
        self.arm = [names.index(n) for n in ARM_JOINTS]
        self.wrist = [names.index(n) for n in WRIST_JOINTS]
        self.lower_body = [names.index(n) for n in LOWER_JOINTS]
        self.neck = [names.index(n) for n in NECK]
        self.finger = [names.index(n) for n in FINGER_JOINTS] if gripper else []
        self.body = [i for i, name in enumerate(names) if name not in FINGER_JOINTS]
        self.amo = self.lower_body + self.arm
        self.rest, self.kp, self.kd, self.limit = [
            tensor(values) for values in zip(*(actuator(n, gripper) for n in names))
        ]
        self.closed = tensor(FINGER_CLOSED_RAD * 2)
        self.cmd_low, self.cmd_high = tensor(AMO.command_low), tensor(AMO.command_high)
        weights = RESOURCES / "models"
        self.policy = torch.jit.load(str(weights / "amo_jit.pt"), map_location=device).eval()
        self.adapter = torch.jit.load(str(weights / "adapter_jit.pt"), map_location=device).eval()
        stats = torch.load(weights / "adapter_norm_stats.pt", map_location="cpu", weights_only=False)
        self.stats = {
            key: torch.as_tensor(value, device=device, dtype=torch.float32) for key, value in stats.items()
        }
        self.history = self.rest.new_zeros(num_envs, AMO.history_ticks, AMO.proprioception_size)
        self.last_action = self.rest.new_zeros(num_envs, len(self.amo))
        self.phase = self.rest.new_full((num_envs, 2), AMO.stance_phase)
        self.standing = torch.ones(num_envs, device=device, dtype=torch.bool)

    def reset(self):
        self.history.zero_()
        self.last_action.zero_()
        self.phase.fill_(AMO.stance_phase)
        self.standing.fill_(True)

    def target(self, q, dq, rp, angular_velocity, cmd, arms):
        # AMO checkpoint order: vx, yaw command, vy, height offset, yaw, pitch, roll.
        height = NOMINAL_PELVIS_HEIGHT_M + cmd[:, AMO_HEIGHT, None]
        adapter_input = torch.cat((height, cmd[:, AMO_ORIENTATION], arms), -1)
        normalized = (adapter_input - self.stats["input_mean"]) / (
            self.stats["input_std"] + AMO.normalization_epsilon
        )
        adapted = self.adapter(normalized) * self.stats["output_std"] + self.stats["output_mean"]
        dyaw = torch.where(self.standing, 0.0, -cmd[:, AMO_TURN])
        proprio = torch.cat(
            (
                angular_velocity * AMO.angular_velocity_scale,
                rp,
                dyaw.sin()[:, None],
                dyaw.cos()[:, None],
                q[:, self.amo] - self.rest[self.amo],
                dq[:, self.amo] * AMO.joint_velocity_scale,
                self.last_action,
                (self.phase * (2 * torch.pi)).sin(),
                adapted,
            ),
            -1,
        )
        zeros = torch.zeros_like(height)
        demo = torch.cat(
            (arms, cmd[:, AMO_PLANAR_VELOCITY], zeros, cmd[:, AMO_ORIENTATION], height.expand(-1, 3)), -1
        )
        obs = torch.cat(
            (proprio, demo, zeros.expand(-1, 3), self.history[:, -AMO.recent_history_ticks :].flatten(1)),
            -1,
        )
        self.history = torch.cat((self.history[:, 1:], proprio[:, None]), 1)
        lower = self.policy(obs, self.history.flatten(1)).clamp(-AMO.action_clip, AMO.action_clip)
        self.last_action = torch.cat((lower, (arms - self.rest[self.arm]) / AMO.action_scale), -1)
        self.standing = (cmd[:, AMO_PLANAR_VELOCITY].abs() < AMO.standing_speed_m_s).all(-1)
        self.phase = (self.phase + CONTROLLER_DT * AMO.gait_hz) % 1
        near = (self.phase - AMO.stance_phase).abs() < AMO.phase_tolerance
        self.phase[self.standing & near.any(-1)] = AMO.stance_phase
        self.phase[~self.standing & near.all(-1)] = self.phase.new_tensor(
            [AMO.stance_phase, AMO.swing_phase]
        )
        return self.rest[self.lower_body] + AMO.action_scale * lower
