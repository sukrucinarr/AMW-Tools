"""Striker environment: a scripted stroke plus a learned residual, one shot per episode, as an rsl_rl VecEnv.

Each episode starts from a recorded walker arrival at a station beside the table and a precomputed feasible shot for
it (cue-ball position, azimuth relative to the pelvis yaw, ball speed). The policy adds a residual to the scripted
chain targets (waist and right arm) and to the frozen walker's leg targets. The chain also gets the script's velocity
target and a gravity and inertia feedforward. Persistent buffers are only updated in place, and every observation
handed to rsl_rl is a copy.
"""
import math

import torch
from rsl_rl.env import VecEnv

from ..cue import attached_cue_state, cue_pose, fixture_errors
from ..robot import ALLOWED_SUPPORT, DANGER, FEET, POLICY_JOINTS
from ..stroke import geometry as P
from ..stroke import kinematics as K
from ..stroke import script as S
from ..table import PARKED
from . import task as T

LEG_POLICY = [0, 1, 3, 4, 6, 7, 9, 10, 13, 14, 17, 18]
CHAIN_POLICY = [2, 5, 8, 12, 16, 20, 22]
WAIST_ACT = [2, 5, 8]
G = 9.81


def yaw_R(R):
    return torch.atan2(R[:, 1, 0], R[:, 0, 0])


def to_yaw(v, yaw):
    """Env-frame vectors (n, 3) in the pelvis-yaw frame."""
    c, s = yaw.cos(), yaw.sin()
    return torch.stack((c * v[:, 0] + s * v[:, 1], -s * v[:, 0] + c * v[:, 1], v[:, 2]), -1)


def chain_command(q_nom, walker, action):
    """The walker's chain targets (k, 7) for its actions (k, 15): its waist command, the arm at q_nom."""
    q_cmd = q_nom[CHAIN_POLICY].expand(len(action), 7).clone()
    q_cmd[:, :3] = q_nom[CHAIN_POLICY[:3]] + float(walker.scale) * action[:, WAIST_ACT].clamp(-walker.clip, walker.clip)
    return q_cmd


def home_target(q, q_cmd, kp_walker, kp_striker):
    """Chain target that holds posture q under the striker's stiffness, where the walker held it commanding q_cmd."""
    return q + (q_cmd - q) * (kp_walker / kp_striker)


def prepare_pool(b, legs, q_nom, chain_ids, kp_walker, kp_striker, device):
    """Usable start states (arrived) with the chain posture they were recorded in (q_start) and its home target under
    the striker's chain stiffness."""
    keep = b['arrived'].bool()
    idx = keep.nonzero().flatten()
    f = lambda key: b[key][idx].to(device).float()
    act = f('walker_action')
    q_start = f('joint_pos')[:, chain_ids]
    quat = f('root_quat')
    return dict(rows=idx.to(device), root_pos=f('root_pos'), root_quat=quat, joint_pos=f('joint_pos'),
                walker_obs=f('walker_obs'), walker_action=act, walker_age=b['walker_age'][idx].to(device).long(),
                station=f('station'), station_kind=b['station_kind'][idx].to(device).long(), q_start=q_start,
                q_home=home_target(q_start, chain_command(q_nom, legs, act), kp_walker, kp_striker),
                pelvis_R=K.quat_matrix(quat))


class StrikerEnv(VecEnv):
    def __init__(self, env, config, legs, pools, nominal, geom, device, seed):
        self.env, self.config, self.cfg, self.device = env, config, config, device
        self.robot, self.cue, self.ball_obj = env.scene['robot'], env.scene['cue'], env.scene['cue_ball']
        self.sensor, self.ball_sensor = env.scene['contact_forces'], env.scene['cue_ball_contact']
        robot, sensor = self.robot, self.sensor
        n = self.num_envs = env.scene.num_envs
        c = config
        self.dt = float(c['control_dt_s'])
        self.sim_dt = self.dt / int(c['decimation'])
        self.ids = [robot.joint_names.index(j) for j in POLICY_JOINTS]
        self.chain = K.Chain(device=device)
        self.chain_ids = [robot.joint_names.index(j) for j in self.chain.names]
        self.leg_ids = [self.ids[i] for i in LEG_POLICY]
        self.legs = legs
        self.leg_pos = [legs.act_policy.index(i) for i in LEG_POLICY]
        r = c['residual']
        self.with_legs = bool(r['legs'])
        self.num_actions = 19 if self.with_legs else 7
        self.chain_scale, self.leg_scale, self.clip = float(r['chain_scale_rad']), float(r['legs_scale_rad']), float(r['action_clip'])
        self.q_nom = torch.tensor(nominal['q_nom'], device=device)
        self.q0 = robot.data.default_joint_pos.clone()
        self.q0[:, self.ids] = self.q_nom
        self.root_z = float(nominal['root_pos'][2])
        self.origin = env.scene.env_origins
        self.pelvis = robot.body_names.index('pelvis')
        self.elbow = robot.body_names.index('right_elbow_link')
        self.feet = [robot.body_names.index(b) for b in FEET]
        self.sensor_feet = [sensor.body_names.index(b) for b in FEET]
        self.danger = [sensor.body_names.index(b) for b in DANGER]
        self.nonfeet = [i for i, b in enumerate(sensor.body_names) if b not in ALLOWED_SUPPORT]
        self.cue_k = [sensor.body_names[i] for i in self.nonfeet].index('Cue')
        self.limit = robot.data.joint_effort_limits[0, self.chain_ids].clone()
        self.leg_limit = robot.data.joint_effort_limits[0, self.leg_ids].clone()
        soft = robot.data.soft_joint_pos_limits[0]
        self.chain_lo, self.chain_hi = soft[self.chain_ids, 0].clone(), soft[self.chain_ids, 1].clone()
        self.leg_lo, self.leg_hi = soft[self.leg_ids, 0].clone(), soft[self.leg_ids, 1].clone()
        self.rw, self.term, self.ob, self.ff = c['rewards'], c['termination'], c['obs'], c['feedforward']
        self.geom = geom
        self.rail_top = float(geom.rail_top)
        # PhysX articulation gravity and mass terms; the cue is a separate rigid body and is added on top
        view = robot.root_physx_view
        self.view = view
        dofs = len(robot.joint_names)
        g = torch.as_tensor(view.get_gravity_compensation_forces()).reshape(n, -1)
        m = torch.as_tensor(view.get_generalized_mass_matrices())
        if m.dim() == 2:
            side = int(round(math.sqrt(m.shape[1])))
            m = m.reshape(n, side, side)
        self.g_cols = [g.shape[-1] - dofs + i for i in self.chain_ids]
        self.m_cols = [m.shape[-1] - dofs + i for i in self.chain_ids]
        cv = self.cue.root_physx_view
        self.cue_mass = torch.as_tensor(cv.get_masses()).reshape(n, -1)[:, 0].to(device).float()
        self.cue_inertia = torch.as_tensor(cv.get_inertias()).reshape(n, 3, 3).to(device).float()
        self.cue_com = torch.as_tensor(cv.get_coms()).reshape(n, -1)[:, :3].to(device).float()
        self.sigma, self.slope = float(self.ff['gravity_sigma']), float(self.ff['gravity_slope'])
        self.cap = float(self.ff['torque_fraction_max']) * self.limit
        self.use_inertia = bool(self.ff['inertia'])
        self.up = torch.tensor([0., 0., G], device=device).expand(n, 3)
        self.pools = pools
        self.levels = c['curriculum']['levels']
        self.script = S.StrokeScript(self.chain, c, n, device, self.q_nom[CHAIN_POLICY])
        self.monitor = T.LaunchMonitor(n, device, **c['launch_monitor'])
        self.train_gen = torch.Generator(device=device).manual_seed(seed)
        self.gen = self.train_gen
        self.curriculum = T.Curriculum(self.levels, c['curriculum'], device, torch.Generator(device=device).manual_seed(seed + 7))
        self.iteration = 0
        self.candidates = {}
        self.probe = False
        self.probe_rec = None
        self.probe_pool = None
        self.H = int(self.ob['history'])
        self.T = int(c['episode_steps_max'])
        self.max_episode_length = self.T
        z = lambda *s, **k: torch.zeros(n, *s, device=device, **k)
        self.episode_length_buf = z(dtype=torch.long)
        self.offset = z()
        self.action, self.previous_action = z(self.num_actions), z(self.num_actions)
        self.row, self.cand, self.level, self.kind = (z(dtype=torch.long) for _ in range(4))
        self.q_start, self.q_home = z(7), z(7)
        self.feet0, self.pelvis0 = z(2, 2), z(2)
        self.shot_v, self.shot_psi = z(), z()
        self.contact_point = z(3)
        self.tip_v_prev = z(3)
        self.t_contact, self.t_done = z(), z()
        self.missed, self.parked = z(dtype=torch.bool), z(dtype=torch.bool)
        self.launch_age = torch.full((n,), -1, dtype=torch.long, device=device)
        self.ep = dict(az=z(), sp=z(), rho=z(), clean=z(dtype=torch.bool), face=z(dtype=torch.bool), double=z(dtype=torch.bool),
                       cue_touch=z(dtype=torch.bool), tip_err_contact=z(), touch_phase=z(dtype=torch.long))
        # targets of the step about to run, computed once after the previous step's physics
        self.q_des, self.qd_des, self.qdd_des, self.w_ff = z(7), z(7), z(7), z()
        self.tip_target, self.u_line, self.v_line = z(3), z(3), z(3)
        self.phase = z(dtype=torch.long)
        self.legs_cmd = z(12)
        self.frame_dim = None
        self.history = self.critic_obs = None

    def build_candidates(self, gen, per_row, probe_pool, probe_level, chunk=4096):
        """Feasible shots for every curriculum level on the training pool and for probe_level on the probe pool."""
        for pool, levels in (('train', list(range(len(self.levels)))), (probe_pool, [probe_level])):
            b = self.pools[pool]
            rows = dict(q_chain=b['q_start'], pelvis_pos=b['root_pos'], pelvis_R=b['pelvis_R'], q_home=b['q_home'])
            for lv in levels:
                c = S.make_candidates(self.chain, rows, int(per_row[pool]), self.levels[lv], self.config, self.geom, gen, chunk)
                keep = c['feasible'].nonzero().flatten()
                if not len(keep):
                    raise RuntimeError('no feasible shot for %s level %d' % (pool, lv))
                self.candidates[(pool, lv)] = {k: v[keep] for k, v in c.items() if k not in ('reasons', 'record')}
        self.probe_pool = probe_pool

    def before_chunk(self, iteration):
        self.iteration = iteration

    def _write(self, ids, root, joint):
        robot, env = self.robot, self.env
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

    def _ball_state(self, ids, local):
        s = torch.zeros(len(ids), 13, device=self.device)
        s[:, :3] = self.origin[ids] + local
        s[:, 3] = 1.
        self.ball_obj.write_root_state_to_sim(s, env_ids=ids)

    def _reset(self, ids):
        if not len(ids):
            return
        k, dev = len(ids), self.device
        pool = self.probe_pool if self.probe else 'train'
        level = torch.full((k,), len(self.levels) - 1, dtype=torch.long, device=dev) if self.probe \
            else self.curriculum.sample(k)
        cand = torch.zeros(k, dtype=torch.long, device=dev)
        shot = {}
        for lv in level.unique().tolist():
            sel = (level == lv).nonzero().flatten()
            C = self.candidates[(pool, int(lv))]
            pick = torch.randint(0, len(C['row']), (len(sel),), generator=self.gen, device=dev)
            cand[sel] = pick
            for key in ('row', 'ball', 'psi', 'e', 'v', 'v_c', 'q_hover'):
                if key not in shot:
                    shot[key] = torch.zeros((k, *C[key].shape[1:]), dtype=C[key].dtype, device=dev)
                shot[key][sel] = C[key][pick]
        rows = shot['row']
        b = self.pools[pool]
        self.env.scene.reset(ids)
        self._ball_state(ids, shot['ball'])
        root = torch.cat((b['root_pos'][rows] + self.origin[ids], b['root_quat'][rows], torch.zeros(k, 6, device=dev)), -1)
        self._write(ids, root, b['joint_pos'][rows])
        legs = self.legs
        legs.reset(ids, b['walker_obs'][rows], b['walker_action'][rows], b['walker_age'][rows], b['station'][rows])
        act = b['walker_action'][rows][:, self.leg_pos].clamp(-legs.clip, legs.clip)
        self.legs_cmd[ids] = legs.q_nom_act[self.leg_pos] + legs.scale * act
        self.script.start(ids, shot['ball'], shot['psi'], shot['e'], shot['v'], shot['v_c'], shot['q_hover'], b['q_home'][rows])
        self.monitor.clear(ids, shot['ball'])
        self.row[ids], self.cand[ids], self.level[ids], self.kind[ids] = rows, cand, level, b['station_kind'][rows]
        self.q_start[ids], self.q_home[ids] = b['q_start'][rows], b['q_home'][rows]
        d = self.robot.data
        self.feet0[ids] = d.body_pos_w[ids][:, self.feet, :2] - self.origin[ids, None, :2]
        self.pelvis0[ids] = d.root_pos_w[ids, :2] - self.origin[ids, :2]
        self.shot_v[ids], self.shot_psi[ids] = shot['v'], shot['psi']
        self.contact_point[ids] = self.script.C[ids]
        self.tip_v_prev[ids] = 0.
        self.t_contact[ids], self.t_done[ids] = self.script.tl.t_contact[ids], self.script.tl.t_done[ids]
        self.episode_length_buf[ids] = 0
        self.offset[ids] = 0.
        self.action[ids] = 0.
        self.previous_action[ids] = 0.
        self.missed[ids], self.parked[ids] = False, False
        self.launch_age[ids] = -1
        for key, v in self.ep.items():
            v[ids] = float('nan') if v.dtype.is_floating_point else (-1 if v.dtype == torch.long else False)

    def reset_all(self, desync):
        ids = torch.arange(self.num_envs, device=self.device)
        self._reset(ids)
        if desync:
            # spread the envs over the shot timeline so that their resets do not stay synchronized
            u = torch.rand(self.num_envs, generator=self.gen, device=self.device)
            self.offset.copy_(-float(self.config['run']['desync_s']) * u)
        self._targets()
        self._observe(ids)

    def _tau(self):
        """Time on each env's shot timeline that the next control step targets."""
        return (self.episode_length_buf.float() + 1.) * self.dt + self.offset

    def _pelvis(self):
        s = self.robot.data.body_link_state_w[:, self.pelvis]
        return s[:, :3] - self.origin, K.quat_matrix(s[:, 3:7]), s[:, 7:10], s[:, 10:13]

    def _cue(self):
        root = self.cue.data.root_pos_w
        tip, axis = cue_pose(root, self.cue.data.root_quat_w)
        tip_v = self.cue.data.root_lin_vel_w + torch.cross(self.cue.data.root_ang_vel_w, tip - root, dim=-1)
        return tip - self.origin, axis, tip_v

    def _targets(self):
        """Scripted targets for the next control step. The script keeps an IK warm start, so it runs once per step."""
        pos, R, v, w = self._pelvis()
        q = self.robot.data.joint_pos[:, self.chain_ids]
        q_des, qd_des, qdd_des, w_ff, ph, tip_w, u, v_line = self.script.targets(self._tau(), pos, R, v, w, q)
        for buf, val in ((self.q_des, q_des), (self.qd_des, qd_des), (self.qdd_des, qdd_des), (self.w_ff, w_ff),
                         (self.tip_target, tip_w), (self.u_line, u), (self.v_line, v_line), (self.phase, ph)):
            buf.copy_(val)

    def _feedforward(self):
        """Chain torques: gravity of the arm and cue, plus M qdd_des, capped at torque_fraction_max of the limit."""
        q = self.robot.data.joint_pos[:, self.chain_ids]
        _, R, _, _ = self._pelvis()
        g_phys = torch.as_tensor(self.view.get_gravity_compensation_forces()).reshape(self.num_envs, -1)[:, self.g_cols].to(self.device).float()
        ch = self.chain
        R_el, p_el, axes, origins = ch.fk(q)
        com = p_el + (R_el @ (ch.cue_offset + self.cue_com)[..., None])[..., 0]
        J_c = torch.cross(axes, com[:, None] - origins, dim=-1).transpose(1, 2)
        J_w = axes.transpose(1, 2)
        up = P.rotate_to_pelvis(self.up, R)
        g_cue = (J_c.transpose(1, 2) @ (self.cue_mass[:, None] * up)[..., None])[..., 0]
        tau = self.slope * (g_cue + self.sigma * g_phys)
        if self.use_inertia:
            m = torch.as_tensor(self.view.get_generalized_mass_matrices()).to(self.device).float()
            if m.dim() == 2:
                m = m.reshape(self.num_envs, int(round(math.sqrt(m.shape[1]))), -1)
            M = m[:, self.m_cols][:, :, self.m_cols]
            I = R_el @ self.cue_inertia @ R_el.transpose(1, 2)
            M = M + self.cue_mass[:, None, None] * J_c.transpose(1, 2) @ J_c + J_w.transpose(1, 2) @ I @ J_w
            tau = tau + (M @ self.qdd_des[..., None])[..., 0]
        tau = self.w_ff[:, None] * tau
        return torch.maximum(torch.minimum(tau, self.cap), -self.cap)

    def _frame(self, noise):
        d, ob, nz = self.robot.data, self.ob, self.config['dr']['obs_noise']
        if noise:
            u = lambda x, s: x + s * (2 * torch.rand(x.shape, generator=self.gen, device=self.device) - 1)
        else:
            u = lambda x, s: x
        pos, R, v, w = self._pelvis()
        yaw = yaw_R(R)
        tip, axis, tip_v = self._cue()
        ball = self.ball_obj.data.root_pos_w - self.origin
        q, qd = d.joint_pos[:, self.chain_ids], d.joint_vel[:, self.chain_ids]
        ql, qdl = d.joint_pos[:, self.leg_ids], d.joint_vel[:, self.leg_ids]
        tau = self._tau()
        onehot = torch.nn.functional.one_hot(self.phase.clamp(0, len(S.PHASES) - 1), len(S.PHASES)).float()
        vs = ob['joint_vel_scale']
        parts = [u(d.root_lin_vel_b, nz['lin_vel']), ob['ang_vel_scale'] * u(d.root_ang_vel_b, nz['ang_vel']),
                 u(d.projected_gravity_b, nz['gravity']),
                 u(q - self.q_des, nz['joint_pos']), vs * u(qd, nz['joint_vel']), vs * self.qd_des, self.q_des - self.q_home,
                 u(ql - self.legs_cmd, nz['joint_pos']), vs * u(qdl, nz['joint_vel']),
                 (ob['tip_scale'] * u(to_yaw(self.tip_target - tip, yaw), nz['tip_m'])).clamp(-3, 3),
                 (ob['axis_scale'] * torch.cross(axis, self.u_line, dim=-1)).clamp(-3, 3),
                 to_yaw(self.v_line - tip_v, yaw).clamp(-3, 3),
                 (ob['ball_scale'] * u(to_yaw(ball - tip, yaw), nz['tip_m'])).clamp(-3, 3),
                 onehot, (self.t_contact - tau).clamp(-1., 3.)[:, None], ((self.t_done - tau) / 5.).clamp(0., 2.)[:, None],
                 2. * self.shot_v[:, None], to_yaw(self.u_line, yaw), self.action]
        frame = torch.cat(parts, -1)
        clean = self._frame(noise=False)[0] if noise else frame
        feet = d.body_pos_w[:, self.feet, :2] - self.origin[:, None, :2]
        contact = (self.sensor.data.net_forces_w[:, self.sensor_feet, 2] > 1.).float()
        critic = torch.cat((clean, to_yaw(self.ball_obj.data.root_lin_vel_w, yaw), self.monitor.launched.float()[:, None],
                            (self.monitor.first >= 0).float()[:, None], 10. * (feet - self.feet0).norm(dim=-1),
                            10. * (pos[:, :2] - self.pelvis0), pos[:, 2:3] - self.root_z, contact,
                            self.level.float()[:, None] / 2., 10. * (tip[:, 2:3] - self.rail_top)), -1)
        return frame, critic

    def _observe(self, reset_ids):
        frame, critic = self._frame(noise=not self.probe)
        if self.frame_dim is None:
            self.frame_dim = frame.shape[-1]
            self.history = torch.zeros(self.num_envs, self.H, self.frame_dim, device=self.device)
            self.critic_obs = torch.zeros(self.num_envs, critic.shape[-1], device=self.device)
        self.history.copy_(torch.roll(self.history, -1, dims=1))
        self.history[:, -1] = frame
        if len(reset_ids):
            self.history[reset_ids] = frame[reset_ids, None, :].expand(-1, self.H, -1)
        self.critic_obs.copy_(critic)

    def get_observations(self):
        return self.history.reshape(self.num_envs, -1).clone(), dict(observations=dict(critic=self.critic_obs.clone()))

    def reset(self):
        self.reset_all(desync=True)
        return self.get_observations()

    def set_probe(self, active, seed=None):
        """Probe mode: deterministic observations, top-level shots from the probe pool drawn with `seed`, and a record
        of each env's first episode."""
        self.probe = active
        if active:
            self.gen = torch.Generator(device=self.device).manual_seed(seed)
            n = self.num_envs
            z = lambda **k: torch.zeros(n, device=self.device, **k)
            self.probe_rec = dict(valid=z(dtype=torch.bool), face=z(dtype=torch.bool), az=z(), sp=z(), rho=z(),
                                  fell=z(dtype=torch.bool), exit=z(dtype=torch.bool), cue_contact=z(dtype=torch.bool),
                                  missed=z(dtype=torch.bool), double=z(dtype=torch.bool), v=z(), level=z(dtype=torch.long),
                                  kind=z(dtype=torch.long), done=z(dtype=torch.bool), tip_err_contact=z(),
                                  fail_phase=torch.full((n,), -1, dtype=torch.long, device=self.device),
                                  touch_phase=torch.full((n,), -1, dtype=torch.long, device=self.device),
                                  reasons=torch.zeros(len(T.FLAGS), device=self.device))
            self.reset_all(desync=False)
            self.probe_rec['v'].copy_(self.shot_v)
            self.probe_rec['level'].copy_(self.level)
            self.probe_rec['kind'].copy_(self.kind)
        else:
            self.gen = self.train_gen
            self.probe_rec = None
            self.reset_all(desync=True)

    def step(self, actions):
        robot, env, d = self.robot, self.env, self.robot.data
        n, dt, rw = self.num_envs, self.dt, self.rw
        self.previous_action.copy_(self.action)
        self.action.copy_(actions.clamp(-self.clip, self.clip))
        a = self.action
        legs_cmd = self.legs.command()[:, self.leg_pos]
        self.legs_cmd.copy_(legs_cmd)
        target = self.q0.clone()
        target[:, self.chain_ids] = torch.maximum(torch.minimum(self.q_des + self.chain_scale * a[:, :7], self.chain_hi), self.chain_lo)
        leg_target = legs_cmd + self.leg_scale * a[:, 7:] if self.with_legs else legs_cmd
        target[:, self.leg_ids] = torch.maximum(torch.minimum(leg_target, self.leg_hi), self.leg_lo)
        robot.set_joint_position_target(target)
        robot.set_joint_velocity_target(self.qd_des, joint_ids=self.chain_ids)
        robot.set_joint_effort_target(self._feedforward(), joint_ids=self.chain_ids)
        peak_body = torch.zeros(n, len(self.nonfeet), device=self.device)
        peak_danger = torch.zeros(n, device=self.device)
        for _ in range(int(self.config['decimation'])):
            env.scene.write_data_to_sim()
            env.sim.step(render=False)
            env.scene.update(self.sim_dt)
            net = self.sensor.data.net_forces_w[:, self.nonfeet]
            ball_f = self.ball_sensor.data.force_matrix_w[:, 0, 0]
            force = net.norm(dim=-1)
            # the cue's own support force excludes its contact with the cue ball
            force[:, self.cue_k] = (net[:, self.cue_k] - ball_f).norm(dim=-1)
            peak_body = torch.maximum(peak_body, force)
            peak_danger = torch.maximum(peak_danger, self.sensor.data.net_forces_w[:, self.danger].norm(dim=-1).amax(-1))
            self.monitor.substep(ball_f.norm(dim=-1))
        self.episode_length_buf.add_(1)
        age = self.episode_length_buf
        self.legs.advance(d, self.origin)
        tau_now = age.float() * dt + self.offset
        tip, axis, tip_v = self._cue()
        ball = self.ball_obj.data.root_pos_w - self.origin
        ev = self.monitor.observe(age, self.contact_point, tip, tip_v, axis, ball, self.ball_obj.data.root_lin_vel_w)
        # terminations
        anchor, _ = fixture_errors(d.body_link_state_w[:, self.elbow], self.cue.data.root_link_state_w)
        t = self.term
        cue_force = peak_body[:, self.cue_k]
        fails = (d.root_pos_w[:, 2] - self.origin[:, 2] < t['min_root_height_m'], -d.projected_gravity_b[:, 2] < t['min_upright'],
                 peak_danger > t['danger_force_n'], anchor > t['fixture_m'], peak_body.amax(-1) > t['nonfoot_support_n'])
        terminated = fails[0] | fails[1] | fails[2] | fails[3] | fails[4]
        finished = (tau_now >= self.t_done) & ~terminated
        timeout = (age >= self.T) & ~terminated & ~finished
        done = terminated | finished | timeout
        # rewards, for the phase this step's targets were computed in
        ph = self.phase
        cart = (ph >= S.LOWER) & (ph <= S.RETREAT)
        joint_phase = (ph == S.HOLD) | (ph == S.APPROACH) | (ph == S.RETURN) | (ph == S.STILL)
        q, qd = d.joint_pos[:, self.chain_ids], d.joint_vel[:, self.chain_ids]
        e_tip = (tip - self.tip_target).square().sum(-1)
        th = torch.deg2rad(K.angle_deg(axis, self.u_line)).square()
        terms = {}
        tt, ta, tj = rw['track_tip'], rw['track_axis'], rw['track_joint']
        terms['track_tip'] = cart * sum(wt * T.kernel(e_tip, s) for wt, s in zip(tt['weights'], tt['sigma_m'])) * dt
        terms['track_axis'] = cart * sum(wt * T.kernel(th, math.radians(s)) for wt, s in zip(ta['weights'], ta['sigma_deg'])) * dt
        terms['track_joint'] = joint_phase * tj['weight'] * T.kernel((q - self.q_des).square().sum(-1), tj['sigma_rad']) * dt
        lw = rw['launch']
        az, sp = T.launch_errors(self.monitor.launch, self.shot_psi, self.shot_v)
        rho, _ = T.contact_geometry(self.monitor.tip_rel, self.monitor.axis, self.script.u)
        clean = (self.monitor.onsets == 1) & ~self.monitor.pushed & ~self.monitor.disturbed
        pay = T.launch_terms(az, sp, rho, clean, lw)
        terms['launch'] = torch.where(ev['launch'], pay, torch.zeros_like(pay))
        terms['double'] = ev['double'].float() * lw['invalid']
        if 'sweep' in rw:
            sweep = T.sweep_deg(self.tip_v_prev, self.script.u)
            sw = rw['sweep']
            terms['sweep'] = ev['contact'].float() * sw['weight'] * T.kernel(torch.nan_to_num(sweep, nan=1e3).square(), sw['sigma_deg'])
        terms['disturbed'] = ev['disturbed'].float() * rw['disturbed']
        miss = (tau_now > self.t_contact + rw['miss_after_s']) & (self.monitor.first < 0) & ~self.missed
        self.missed |= miss
        terms['miss'] = miss.float() * rw['miss']
        touch = cue_force > rw['cue_contact']['force_n']
        terms['cue_contact'] = touch.float() * rw['cue_contact']['weight'] * dt
        feet = d.body_pos_w[:, self.feet, :2] - self.origin[:, None, :2]
        slip = (feet - self.feet0).norm(dim=-1).amax(-1)
        foot_v = d.body_lin_vel_w[:, self.feet, :2].norm(dim=-1)
        contact = self.sensor.data.net_forces_w[:, self.sensor_feet, 2] > 1.
        terms['feet_slip'] = rw['feet_slip'] * (foot_v / .02).clamp_max(5.).sum(-1) * dt
        terms['feet_air'] = rw['feet_air'] * (~contact).float().sum(-1) * dt
        pos = d.root_pos_w[:, :2] - self.origin[:, :2]
        drift = (pos - self.pelvis0).norm(dim=-1)
        terms['pelvis_drift'] = rw['pelvis_drift'] * (drift / .02).clamp_max(5.) * dt
        terms['pelvis_ang'] = rw['pelvis_ang'] * d.root_ang_vel_b.square().sum(-1) * dt
        still = ph == S.STILL
        sp_, sr = rw['still_posture'], rw['still_residual']
        terms['still_posture'] = still * sp_['weight'] * T.kernel((q - self.q_start).square().sum(-1), sp_['sigma_rad']) * dt
        terms['still_residual'] = still * sr * a[:, :7].square().sum(-1) * dt
        parts = T.exit_parts(q, self.q_start, qd, tip[:, 2], self.rail_top, slip, drift, d.root_lin_vel_b[:, :2].norm(dim=-1), rw['exit'])
        ok = parts[0] & parts[1] & parts[2] & parts[3] & parts[4] & parts[5]
        terms['exit'] = (finished & ok).float() * rw['exit']['weight']
        terms['action_rate'] = rw['action_rate'] * (a - self.previous_action).square().sum(-1) * dt
        terms['action_l2'] = rw['action_l2'] * a.square().sum(-1) * dt
        torque = torch.cat((d.applied_torque[:, self.chain_ids] / self.limit, d.applied_torque[:, self.leg_ids] / self.leg_limit), -1)
        terms['torque'] = rw['torque'] * (torque.abs() - rw['torque_free_fraction']).clamp_min(0.).sum(-1) * dt
        terms['termination'] = terminated.float() * rw['termination']
        reward = sum(terms.values())
        if not (torch.isfinite(reward).all() and torch.isfinite(d.root_pos_w).all() and torch.isfinite(d.joint_pos).all()):
            raise RuntimeError('nonfinite reward or state')
        # episode record
        e = self.ep
        launched = ev['launch']
        e['az'].copy_(torch.where(launched, az, e['az']))
        e['sp'].copy_(torch.where(launched, sp, e['sp']))
        e['rho'].copy_(torch.where(ev['contact'] | launched, rho, e['rho']))
        e['clean'] |= launched & clean
        e['face'] |= launched & (rho < lw['face_mm'])
        e['double'] |= ev['double']
        e['touch_phase'].copy_(torch.where(touch & ~e['cue_touch'], ph, e['touch_phase']))
        e['cue_touch'] |= touch
        near = (tau_now - self.t_contact).abs() <= dt / 2 + 1e-6
        e['tip_err_contact'].copy_(torch.where(near, e_tip.sqrt(), e['tip_err_contact']))
        self.launch_age.copy_(torch.where(launched, age, self.launch_age))
        valid = e['clean'] & ~e['double']
        success = valid & e['face'] & (e['az'].abs() <= 1.) & (e['sp'].abs() <= .05) & ~terminated
        if self.probe_rec is not None:
            r = self.probe_rec
            first = done & ~r['done']
            for key, val in (('valid', valid), ('face', e['face']), ('az', e['az']), ('sp', e['sp']), ('rho', e['rho']),
                             ('fell', terminated), ('exit', finished & ok), ('cue_contact', e['cue_touch']),
                             ('missed', self.missed), ('double', e['double']), ('tip_err_contact', e['tip_err_contact']),
                             ('touch_phase', e['touch_phase']), ('fail_phase', torch.where(terminated, ph, torch.full_like(ph, -1)))):
                r[key].copy_(torch.where(first, val, r[key]))
            r['reasons'] += torch.stack([(f & first).sum() for f in fails]).float()
            r['done'] |= done
        elif bool(done.any()):
            self.curriculum.record(self.level[done], success[done], self.iteration)
        # park the ball once its launch is measured, so that a rebound never reaches the robot
        park = (self.launch_age >= 0) & (age - self.launch_age >= round(float(rw['park_after_s']) / dt)) & ~self.parked & ~done
        if bool(park.any()):
            ids = park.nonzero().flatten()
            self._ball_state(ids, torch.tensor((*PARKED, K.RADIUS + .002), device=self.device).expand(len(ids), 3))
            self.parked |= park
        log = {'/striker/terminated': terminated.float().mean(),
               '/striker/tip_err_m': (e_tip.sqrt() * cart).sum() / cart.sum().clamp_min(1),
               '/striker/level': torch.tensor(float(self.curriculum.level), device=self.device)}
        log.update({'/rew/' + k: v.mean() for k, v in terms.items()})
        self.tip_v_prev.copy_(tip_v)
        reset_ids = done.nonzero().flatten()
        self._reset(reset_ids)
        self._targets()
        self._observe(reset_ids)
        obs, extras = self.get_observations()
        extras['time_outs'] = timeout
        extras['log'] = log
        return obs, reward, done.long(), extras
