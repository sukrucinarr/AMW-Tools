"""Frozen walker policy that keeps the legs standing while the striker plays a shot.

It rebuilds the walker's observation from the robot state, each env walking to its own station. The chain joints'
position and velocity columns are frozen at their start-state values, so the walker does not react to the stroke.
"""
import math

import torch
from torch import nn

from ..frames import to_yaw_frame, wrap, yaw_of
from ..robot import WALKER_JOINTS
from .task import planner

FRAME, HISTORY = 91, 5
JOINT_POS, JOINT_VEL = 18, 47


def load_actor(path, config, device):
    """The actor of a walker checkpoint (rsl_rl ActorCritic, no observation normalizer)."""
    p = config['ppo']['policy']
    dims = [FRAME * HISTORY, *p['actor_hidden_dims'], len(WALKER_JOINTS)]
    layers = []
    for i, (a, b) in enumerate(zip(dims[:-1], dims[1:])):
        layers.append(nn.Linear(a, b))
        if i < len(dims) - 2:
            layers.append(nn.ELU())
    actor = nn.Sequential(*layers)
    saved = torch.load(path, map_location='cpu', weights_only=False)
    actor.load_state_dict({k[len('actor.'):]: v for k, v in saved['model_state_dict'].items() if k.startswith('actor.')})
    return actor.to(device).eval().requires_grad_(False)


class WalkerPolicy:
    def __init__(self, config, actor, q_nom, ids, frozen_columns, n, device):
        self.config, self.actor, self.n, self.device = config, actor, n, device
        self.act_policy = list(WALKER_JOINTS)
        self.ids = list(ids)
        self.q_nom = q_nom.to(device)
        self.q_nom_act = self.q_nom[self.act_policy]
        self.scale, self.clip = float(config['action_scale_rad']), float(config['action_clip'])
        self.dt, self.period = float(config['control_dt_s']), float(config['rewards']['gait'][1])
        self.ob = config['obs']
        self.mask = torch.zeros(FRAME * HISTORY, dtype=torch.bool, device=device)
        for h in range(HISTORY):
            for i in frozen_columns:
                self.mask[h * FRAME + JOINT_POS + i] = True
                self.mask[h * FRAME + JOINT_VEL + i] = True
        z = lambda *s, **k: torch.zeros(n, *s, device=device, **k)
        self.station, self.station_yaw = z(2), z()
        self.history = z(FRAME * HISTORY)
        self.frozen = z(FRAME * HISTORY)
        self.action = z(len(self.act_policy))
        self.age = z(dtype=torch.long)

    def frame(self, data, origin, action, age):
        xy = data.root_pos_w[:, :2] - origin[:, :2]
        yaw = yaw_of(data.root_quat_w)
        heading = wrap(self.station_yaw - yaw)
        goal_b = to_yaw_frame(self.station - xy, yaw)
        command = planner(goal_b, heading, self.config['planner'])
        clip = self.ob['goal_clip_m']
        goal_obs = goal_b * (clip / goal_b.norm(dim=-1, keepdim=True).clamp_min(clip))
        phase = 2 * math.pi * ((age.float() * self.dt % self.period) / self.period)
        return torch.cat((data.root_lin_vel_b, self.ob['ang_vel_scale'] * data.root_ang_vel_b, data.projected_gravity_b,
                          goal_obs, torch.stack((heading.sin(), heading.cos()), -1), command,
                          torch.stack((phase.sin(), phase.cos()), -1), data.joint_pos[:, self.ids] - self.q_nom,
                          self.ob['joint_vel_scale'] * data.joint_vel[:, self.ids], action), -1)

    @torch.no_grad()
    def command(self):
        """Joint targets of the walker's joints for this control step."""
        observed = torch.where(self.mask, self.frozen, self.history)
        self.action.copy_(self.actor(observed).clamp(-self.clip, self.clip))
        return self.q_nom_act + self.scale * self.action

    @torch.no_grad()
    def advance(self, data, origin):
        """After the physics step: append the new observation frame."""
        self.age.add_(1)
        new = self.frame(data, origin, self.action, self.age)
        self.history.copy_(torch.cat((self.history[:, FRAME:], new), -1))

    def reset(self, ids, obs, action, age, station):
        """Restore a start state: the walker's observation history, last action, age and station (x, y, yaw)."""
        self.history[ids] = obs
        self.frozen[ids] = obs
        self.action[ids] = action
        self.age[ids] = age
        self.station[ids] = station[..., :2].to(self.station)
        self.station_yaw[ids] = station[..., 2].to(self.station_yaw)
