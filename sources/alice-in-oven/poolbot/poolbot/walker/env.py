"""Walker environment: the G1 carries its cue to a station, as an rsl_rl VecEnv.

The scene is stepped directly through the simulation. The policy drives the legs and waist; arms and hands hold
the nominal pose. Without a `nav` config the station is the env origin; with one, every reset samples a station
round the table and a route to it, and the policy follows the route's carrot. Persistent buffers are only updated
in place, and every observation handed to rsl_rl is a copy.
"""
import math

import numpy as np
import torch
from rsl_rl.env import VecEnv

from .. import navigation as nav
from ..cue import attached_cue_state, cue_pose, fixture_errors
from ..frames import rotate, to_station_frame, to_yaw_frame, wrap, yaw_of, yaw_quat
from ..robot import ALLOWED_SUPPORT, DANGER, FEET, POLICY_JOINTS, WALKER_JOINTS
from ..table import table_boxes
from .task import (GOAL_GROUPS, ROUTE_GROUPS, ROUTES, ProbeRecorder, TableBoxes, planner, reward_terms, sample_routes,
                   sample_starts)

CUE_LENGTH, CUE_SAMPLES = 1.45, 30


class WalkerEnv(VecEnv):
    def __init__(self, env, config, nominal, device, seed):
        self.env, self.config, self.cfg, self.device = env, config, config, device
        self.robot, self.cue, self.sensor = env.scene['robot'], env.scene['cue'], env.scene['contact_forces']
        robot, sensor = self.robot, self.sensor
        n = self.num_envs = env.scene.num_envs
        self.T = self.max_episode_length = int(config['episode_steps'])
        self.dt = float(config['control_dt_s'])
        self.decimation = int(config['decimation'])
        self.sim_dt = self.dt / self.decimation
        self.ids = [robot.joint_names.index(j) for j in POLICY_JOINTS]
        self.act_policy = list(WALKER_JOINTS)
        self.act = [self.ids[i] for i in self.act_policy]
        self.num_actions = len(self.act)
        self.q_nom = torch.tensor(nominal['q_nom'], device=device)
        self.q_nom_act = self.q_nom[self.act_policy]
        self.q0 = robot.data.default_joint_pos.clone()
        self.q0[:, self.ids] = self.q_nom
        self.root_z = float(nominal['root_pos'][2])
        self.origin = env.scene.env_origins
        self.feet = [robot.body_names.index(b) for b in FEET]
        self.torso = robot.body_names.index('torso_link')
        self.elbow = robot.body_names.index('right_elbow_link')
        self.sensor_feet = [sensor.body_names.index(b) for b in FEET]
        self.danger = [sensor.body_names.index(b) for b in DANGER]
        self.nonfeet = [i for i, b in enumerate(sensor.body_names) if b not in ALLOWED_SUPPORT]
        self.soft = robot.data.soft_joint_pos_limits[0, self.act].clone()
        self.scale = float(config['action_scale_rad'])
        self.clip = float(config['action_clip'])
        self.rw, self.term, self.dr, self.ob = config['rewards'], config['termination'], config['dr'], config['obs']
        self.table = config['table']
        self.nav = config.get('nav')
        self.routes = self.nav is not None
        self.table_boxes = None
        if 'cue_table_margin' in self.rw:
            _, box_list = table_boxes(self.table)
            self.table_boxes = TableBoxes(box_list, self.table['center'], self.table['yaw'], device)
        self.H = int(self.ob['history'])
        z = lambda *s, **k: torch.zeros(*s, device=device, **k)
        self.episode_length_buf = z(n, dtype=torch.long)
        self.action, self.previous_action = z(n, self.num_actions), z(n, self.num_actions)
        self.qd_previous = z(n, self.num_actions)
        self.command = z(n, 3)
        self.group = z(n, dtype=torch.long)
        self.route_kind = z(n, dtype=torch.long)
        self.station_kind = z(n, dtype=torch.long)
        self.station = z(n, 3)
        self.goal_pose = z(n, 3)
        self.route_d = z(n)
        if self.routes:
            self.carrot = nav.Carrot(n, int(self.nav['k_max']), float(self.nav['ds_m']), float(self.nav['lookahead_m']),
                                     int(self.nav['window']), device)
        self.next_push = z(n, dtype=torch.long)
        self.push_force = z(n, 1, 3)
        self.zero_torque = z(n, 1, 3)
        self.train_generator = torch.Generator(device=device).manual_seed(seed)
        self.generator = self.train_generator
        self.probe = False
        self.recorder = None
        self.push_mass = robot.root_physx_view.get_masses().to(device).sum(-1) + float(nominal['cue_mass_kg'])
        # feet of the nominal stance at the env origin facing +x: the reference for foot placement at the station
        self.feet_nominal = z(2, 2)
        self._place(torch.arange(n, device=device), z(n, 2), z(n), noise=False)
        self.feet_nominal.copy_(robot.data.body_pos_w[0, self.feet, :2] - self.origin[0, :2])
        self.frame_dim = self._frame(noise=False)[0].shape[-1]
        self.history = z(n, self.H, self.frame_dim)
        self.critic_obs = z(n, self._frame(noise=False)[1].shape[-1])
        self.reset_all(desync=True)

    # resets
    def _place(self, ids, xy, yaw, noise):
        """Stand the robot still at xy, yaw (env frame) in the nominal pose and re-attach the cue to the elbow."""
        robot, env = self.robot, self.env
        env.scene.reset(ids)
        root = robot.data.default_root_state[ids].clone()
        root[:, :2] = self.origin[ids, :2] + xy
        root[:, 2] = self.origin[ids, 2] + self.root_z
        root[:, 3:7] = yaw_quat(yaw)
        root[:, 7:] = 0.
        joint = self.q0[ids].clone()
        if noise:
            r = torch.rand(len(ids), self.num_actions, generator=self.generator, device=self.device)
            joint[:, self.act] += self.config['starts']['joint_noise_rad'] * (2 * r - 1)
        robot.write_root_state_to_sim(root, env_ids=ids)
        robot.write_joint_state_to_sim(joint, torch.zeros_like(joint), env_ids=ids)
        robot.set_joint_position_target(joint, env_ids=ids)
        env.scene.write_data_to_sim()
        env.sim.forward()
        env.scene.update(0.)
        elbow = robot.data.body_link_state_w[ids, self.elbow].clone()
        elbow[:, 7:13] = 0.
        self.cue.write_root_link_state_to_sim(attached_cue_state(elbow), env_ids=ids)
        env.sim.forward()
        env.scene.update(0.)

    def _reset(self, ids):
        if not len(ids):
            return
        if self.routes:
            # numpy draws seeded from the env generator, so a probe repeats its episodes exactly
            seed = int(torch.randint(0, 2 ** 62, (1,), generator=self.generator, device=self.device))
            p = dict(self.nav, p_close=self.nav['probe_p_close']) if self.probe and 'probe_p_close' in self.nav else self.nav
            b = sample_routes(len(ids), np.random.default_rng(seed), self.table, p)
            t = lambda x, dtype=torch.float32: torch.as_tensor(x, dtype=dtype, device=self.device)
            start = t(b['start'])
            self.station[ids] = t(b['station'])
            self.group[ids] = t(b['group'], torch.long)
            self.route_kind[ids] = t(b['route'], torch.long)
            self.station_kind[ids] = t(b['station_kind'], torch.long)
            self.carrot.set(ids, t(b['samples']), t(b['rem']), t(b['last'], torch.long))
            self._place(ids, start[:, :2], start[:, 2], noise=True)
        else:
            xy, yaw, group = sample_starts(len(ids), self.generator, self.config['starts'], self.device)
            self._place(ids, xy, yaw, noise=True)
            self.group[ids] = group
        self.episode_length_buf[ids] = 0
        self.action[ids] = 0.
        self.previous_action[ids] = 0.
        self.qd_previous[ids] = 0.
        lo, hi = (round(s / self.dt) for s in self.dr['push_interval_s'])
        self.next_push[ids] = torch.randint(lo, hi + 1, (len(ids),), generator=self.generator, device=self.device)

    def reset_all(self, desync):
        ids = torch.arange(self.num_envs, device=self.device)
        self._reset(ids)
        if desync:
            # start the first episodes at random ages, so resets do not stay synchronized
            self.episode_length_buf.copy_(torch.randint(0, self.T, (self.num_envs,), generator=self.generator, device=self.device))
            self.next_push.add_(self.episode_length_buf)
        self._observe(ids)

    def set_probe(self, active, seed=None):
        """Deterministic probe: a fixed generator seed, no observation noise, no pushes, all envs start at age 0."""
        self.probe = active
        if active:
            self.generator = torch.Generator(device=self.device).manual_seed(seed)
            self.reset_all(desync=False)
            groups = dict(group=(ROUTE_GROUPS if self.routes else GOAL_GROUPS, self.group))
            if self.routes:
                groups.update(route=(ROUTES, self.route_kind), station=(nav.CATEGORIES, self.station_kind))
            self.recorder = ProbeRecorder(groups, self.T, round(1. / self.dt), self.device)
        else:
            self.generator = self.train_generator
            self.recorder = None
            self.reset_all(desync=True)

    # observations
    def _xy_yaw(self):
        d = self.robot.data
        return d.root_pos_w[:, :2] - self.origin[:, :2], yaw_of(d.root_quat_w)

    def _advance(self, ids=None):
        """Advance the route projection of every env (or of ids); cache the carrot and the remaining distance."""
        if not self.routes:
            return
        xy, _ = self._xy_yaw()
        mask = None
        if ids is not None:
            mask = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)
            mask[ids] = True
        self.goal_pose.copy_(self.carrot.update(xy, mask))
        self.route_d.copy_(self.carrot.distance(xy))

    def _goal(self):
        xy, yaw = self._xy_yaw()
        goal_w = self.goal_pose[:, :2] - xy
        heading_error = wrap(self.goal_pose[:, 2] - yaw)
        return xy, yaw, goal_w, to_yaw_frame(goal_w, yaw), heading_error

    def _cue(self):
        tip, axis = cue_pose(self.cue.data.root_pos_w, self.cue.data.root_quat_w)
        return tip - self.origin, axis

    def _feet(self):
        """Feet positions (env frame), mean planar error from the nominal stance in the station frame, contact."""
        d = self.robot.data
        pos = d.body_pos_w[:, self.feet] - self.origin[:, None, :]
        local = to_station_frame(pos[..., :2], self.station)
        error = (local - self.feet_nominal).norm(dim=-1).mean(-1)
        contact = self.sensor.data.net_forces_w[:, self.sensor_feet, 2] > 1.
        return pos, local, error, contact

    def _frame(self, noise):
        d, ob, nz = self.robot.data, self.ob, self.dr['obs_noise']
        xy, _, _, goal_b, heading_error = self._goal()
        u = (lambda x, s: x + s * (2 * torch.rand(x.shape, generator=self.generator, device=self.device) - 1)) if noise \
            else (lambda x, s: x)
        clip = ob['goal_clip_m']
        goal_obs = goal_b * (clip / goal_b.norm(dim=-1, keepdim=True).clamp_min(clip))
        phase = 2 * math.pi * ((self.episode_length_buf.float() * self.dt % self.rw['gait'][1]) / self.rw['gait'][1])
        frame = torch.cat((u(d.root_lin_vel_b, nz['lin_vel']), ob['ang_vel_scale'] * u(d.root_ang_vel_b, nz['ang_vel']),
                           u(d.projected_gravity_b, nz['gravity']), u(goal_obs, nz['goal']),
                           torch.stack((heading_error.sin(), heading_error.cos()), -1), self.command,
                           torch.stack((phase.sin(), phase.cos()), -1),
                           u(d.joint_pos[:, self.ids] - self.q_nom, nz['joint_pos']),
                           ob['joint_vel_scale'] * u(d.joint_vel[:, self.ids], nz['joint_vel']), self.action), -1)
        clean = frame if not noise else self._frame(noise=False)[0]
        pos, local, _, contact = self._feet()
        parts = [clean, (d.root_pos_w[:, 2:3] - self.origin[:, 2:3]) - self.root_z, contact.float(),
                 (local - self.feet_nominal).reshape(-1, 4), pos[..., 2], goal_b.norm(dim=-1, keepdim=True),
                 heading_error[:, None]]
        if self.routes:
            parts += [self.route_d.clamp_max(ob['critic_route_clip_m'])[:, None],
                      nav.clearance_torch(self.table, xy).clamp_max(ob['critic_clearance_clip_m'])[:, None]]
        return frame, torch.cat(parts, -1)

    def _observe(self, reset_ids, advance_all=True):
        # step() already advanced every env after the physics; here only the envs it just reset
        self._advance(None if advance_all else reset_ids)
        _, _, _, goal_b, heading_error = self._goal()
        self.command.copy_(planner(goal_b, heading_error, self.config['planner']))
        frame, critic = self._frame(noise=not self.probe)
        self.history.copy_(torch.roll(self.history, -1, dims=1))
        self.history[:, -1] = frame
        if len(reset_ids):
            self.history[reset_ids] = frame[reset_ids, None, :].expand(-1, self.H, -1)
        self.critic_obs.copy_(critic)

    def get_observations(self):
        # copies: PPO keeps a reference to the observation it acted on and stores it after env.step
        return self.history.reshape(self.num_envs, -1).clone(), dict(observations=dict(critic=self.critic_obs.clone()))

    def reset(self):
        self.reset_all(desync=True)
        return self.get_observations()

    # step
    def step(self, actions):
        robot, env, sensor, d = self.robot, self.env, self.sensor, self.robot.data
        command = self.command.clone()
        self.previous_action.copy_(self.action)
        self.action.copy_(actions.clamp(-self.clip, self.clip))
        target = self.q0.clone()
        target[:, self.act] = self.q_nom_act + self.scale * self.action
        robot.set_joint_position_target(target)
        # random pushes on the torso, as one control step of force
        due = (self.episode_length_buf >= self.next_push) & ~torch.tensor(self.probe, device=self.device)
        dv = self.dr['push_dv_mps'] * (2 * torch.rand(self.num_envs, 2, generator=self.generator, device=self.device) - 1)
        force_w = torch.cat((dv, torch.zeros_like(dv[:, :1])), -1) * (self.push_mass / self.dt)[:, None]
        force_w = torch.where(due[:, None], force_w, torch.zeros_like(force_w))
        q_torso = d.body_link_state_w[:, self.torso, 3:7]
        self.push_force[:, 0] = rotate(torch.cat((q_torso[:, :1], -q_torso[:, 1:]), -1), force_w)
        robot.set_external_force_and_torque(self.push_force, self.zero_torque, body_ids=[self.torso])
        lo, hi = (round(s / self.dt) for s in self.dr['push_interval_s'])
        gap = torch.randint(lo, hi + 1, (self.num_envs,), generator=self.generator, device=self.device)
        self.next_push.copy_(torch.where(due, self.episode_length_buf + gap, self.next_push))
        peak_body = torch.zeros(self.num_envs, len(self.nonfeet), device=self.device)
        peak_danger = torch.zeros(self.num_envs, device=self.device)
        for _ in range(self.decimation):
            env.scene.write_data_to_sim()
            env.sim.step(render=False)
            env.scene.update(self.sim_dt)
            force = sensor.data.net_forces_w.norm(dim=-1)
            peak_body = torch.maximum(peak_body, force[:, self.nonfeet])
            peak_danger = torch.maximum(peak_danger, force[:, self.danger].amax(-1))
        self.episode_length_buf.add_(1)
        age = self.episode_length_buf
        self._advance()
        xy, yaw, goal_w, goal_b, heading_error = self._goal()
        dist = self.route_d.clone() if self.routes else goal_w.norm(dim=-1)
        pos, local, feet_error, contact = self._feet()
        qd = d.joint_vel[:, self.act]
        qdd = (qd - self.qd_previous) / self.dt
        self.qd_previous.copy_(qd)
        anchor, _ = fixture_errors(d.body_link_state_w[:, self.elbow], self.cue.data.root_link_state_w)
        t = self.term
        terminated = ((d.root_pos_w[:, 2] - self.origin[:, 2] < t['min_root_height_m'])
                      | (-d.projected_gravity_b[:, 2] < t['min_upright'])
                      | (peak_danger > t['danger_force_n'])
                      | (anchor > t['fixture_m'])
                      | (peak_body.amax(-1) > t['nonfoot_support_n']))
        timeout = (age >= self.T) & ~terminated
        done = terminated | timeout
        speed = d.root_lin_vel_b[:, :2].norm(dim=-1)
        state = dict(d=dist, heading_error=heading_error, feet_error=feet_error, feet_contact=contact,
                     base_v_b=d.root_lin_vel_b, base_w_b=d.root_ang_vel_b, command=command,
                     q=d.joint_pos[:, self.act], q_nom=self.q_nom_act, qd=qd, qdd=qdd, action=self.action,
                     previous_action=self.previous_action, soft_limits=self.soft, torque=d.applied_torque[:, self.act],
                     gravity_b=d.projected_gravity_b, root_z=d.root_pos_w[:, 2] - self.origin[:, 2], feet_z=pos[..., 2],
                     feet_v_xy=d.body_lin_vel_w[:, self.feet, :2], age=age, terminated=terminated, speed=speed,
                     undesired_count=(sensor.data.net_forces_w[:, self.nonfeet].norm(dim=-1) > self.rw['undesired_contacts'][1]).sum(-1))
        if self.routes:
            state['clearance'] = nav.clearance_torch(self.table, xy)
        if self.table_boxes is not None:
            tip, axis = self._cue()
            state['cue_table_d'] = self.table_boxes.segment_distance(tip - CUE_LENGTH * axis, tip, CUE_SAMPLES)
        terms = reward_terms(self.rw, state, self.dt)
        reward = sum(terms.values())
        if not torch.isfinite(reward).all():
            raise RuntimeError('nonfinite reward')
        if self.recorder is not None:
            self.recorder.step(age, dist, heading_error, speed, d.root_ang_vel_b[:, 2], terminated)
        log = {'/walker/distance_m': dist.mean(), '/walker/heading_deg': torch.rad2deg(heading_error.abs()).mean(),
               '/walker/terminated': terminated.float().mean(), '/walker/speed_mps': speed.mean()}
        log.update({'/rew/' + k: v.mean() for k, v in terms.items()})
        reset_ids = done.nonzero().flatten()
        self._reset(reset_ids)
        self._observe(reset_ids, advance_all=False)
        obs, extras = self.get_observations()
        extras['time_outs'] = timeout
        extras['log'] = log
        return obs, reward, done.long(), extras
