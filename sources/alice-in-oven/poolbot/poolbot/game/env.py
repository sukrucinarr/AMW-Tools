"""Full games: every env plays one game of pool on its own table, the walker and the striker taking turns.

Each env is in one mode:
  STAND   The walker holds its pose. Once every ball on the cloth rests (or after settle_max_s) the planner decides
          the next shot among those the striker can play from one of their stations.
  WALK    The walker follows the route to the station. After it holds the arrival rule for handover_dwell_s, the
          shot is measured again from where the robot stopped and handed to the striker if the striker was trained
          on it; otherwise the planner decides again with that shot banned until the balls next move.
  STRIKE  The striker plays the shot until its timeline ends, then the walker resumes from the striker's leg
          history, holding the station.
  OVER    The game has ended (ENDS).

After the start nothing is written to the simulation except the waist gains at each switch and the cloth's rolling
resistance on rolling balls, which PhysX does not model.
"""
import math

import numpy as np
import torch

from ..cue import fixture_errors
from ..frames import wrap, yaw_of
from ..stroke import geometry as P
from ..stroke import kinematics as K
from ..stroke import script as S
from ..striker import task as T
from ..striker.env import CHAIN_POLICY, chain_command, home_target, yaw_R
from ..table import PARKED
from . import world as gw

STAND, WALK, STRIKE, OVER = range(4)
MODES = ('stand', 'walk', 'strike', 'over')
ENDS = ('cleared', 'scratch', 'stuck', 'fell', 'lost_cue', 'shots', 'time', 'handover', 'route')
FAR = -1e6                  # striker timeline offset outside STRIKE: the script holds still at tau < 0


def ball_on_cloth(geom, xy, tol):
    """(B,) whether env-frame ball centres (B, 2) rest inside the cushion lines widened by tol and off every pocket
    cutout."""
    r = K.RADIUS
    x, y = xy[:, 0], xy[:, 1]
    ok = (x >= geom.x0 + r - tol) & (x <= geom.x1 - r + tol) & (y.abs() <= geom.y_half - r + tol)
    for x0, x1, y0, y1 in geom.cutouts.to(xy.device):
        ok &= ~((x > x0) & (x < x1) & (y > y0) & (y < y1))
    return ok


class BallSeen:
    """The cue ball as the striker observes it: the real ball until the striker's episode parks it, then at rest at
    PARKED, as in training."""

    def __init__(self, ball, striker):
        self.ball, self.striker, self.data = ball, striker, self
        self.parked_pos = torch.tensor((*PARKED, K.RADIUS + .002), device=striker.device) + striker.origin

    @property
    def root_pos_w(self):
        return torch.where(self.striker.parked[:, None], self.parked_pos, self.ball.data.root_pos_w)

    @property
    def root_lin_vel_w(self):
        v = self.ball.data.root_lin_vel_w
        return torch.where(self.striker.parked[:, None], torch.zeros_like(v), v)


class Game:
    def __init__(self, env, striker, walker, actor, planner, decide_cfg, config, layouts, starts, seed, device):
        self.env, self.striker, self.walker, self.actor = env, striker, walker, actor
        self.planner, self.decide_cfg, self.c, self.device = planner, decide_cfg, config, device
        self.robot, self.cue = striker.robot, striker.cue
        self.balls = [env.scene['cue_ball']] + [env.scene['ball_%d' % i] for i in range(1, 9)]
        striker.ball_obj = BallSeen(self.balls[0], striker)
        n = self.n = striker.num_envs
        self.layouts, self.starts, self.seed = np.asarray(layouts, float), np.asarray(starts, float), int(seed)
        self.origin = striker.origin
        self.dt = striker.dt
        self.walker_act = [walker.ids[i] for i in walker.act_policy]
        names = self.robot.joint_names
        self.waist_rp = [names.index('waist_roll_joint'), names.index('waist_pitch_joint')]
        f = lambda x: torch.tensor(x, device=device, dtype=torch.float32)
        g = config['waist_gains']
        self.gain = {k: (f(g[k]['stiffness']), f(g[k]['effort'])) for k in ('walker', 'striker')}
        cg = striker.config['chain_gains']
        self.kp_walker, self.kp_striker = f(cg['walker_stiffness']), f(cg['stiffness'])
        tab = planner.table
        self.center = f(tab['center'])
        self.surface_z = float(tab['surface_z'])
        self.cut = f(planner.cut)
        self.ball_z = float(P.BALL_Z)
        steps = lambda s: int(round(float(s) / self.dt))
        self.dwell, self.walk_max, self.strike_max = steps(config['handover_dwell_s']), steps(config['walk_max_s']), steps(config['strike_max_s'])
        self.rest_steps, self.settle_max, self.max_steps = steps(config['balls']['rest_s']), steps(config['settle_max_s']), steps(config['max_game_s'])
        self.park_steps = steps(striker.rw['park_after_s'])
        cb = config['balls']
        self.roll_decel, self.roll_slip = float(planner.P['decel']), float(cb['rolling_slip_frac'])
        self.roll_z_tol, self.ball_r = float(cb['rolling_z_tol_m']), float(tab['ball_radius'])
        z = lambda *s, **k: torch.zeros(n, *s, device=device, **k)
        self.mode = torch.full((n,), STAND, dtype=torch.long, device=device)
        self.end = torch.full((n,), -1, dtype=torch.long, device=device)
        self.need_plan = torch.ones(n, dtype=torch.bool, device=device)
        self.rest, self.wait, self.streak = z(dtype=torch.long), z(dtype=torch.long), z(dtype=torch.long)
        self.walk_steps, self.strike_steps = z(dtype=torch.long), z(dtype=torch.long)
        self.station = z(3)
        self.shot_psi, self.shot_v = z(), z()
        self.ball_state = z(9, dtype=torch.long)
        self.ball_pocket = torch.full((n, 9), -1, dtype=torch.long, device=device)
        self.step_count = 0
        self.carrot = None
        self.handover_ids = None
        self.rngs = [np.random.default_rng([self.seed, r, 1]) for r in range(n)]
        self.shots = [[] for _ in range(n)]
        self.current = [None] * n
        self.replans = [0] * n
        self.bans = [set() for _ in range(n)]
        self.deferrals = [0] * n
        self.potted_log = [[] for _ in range(n)]
        self.game_log = [dict(game=r, start=self.starts[r].tolist(), balls=self.layouts[r].tolist()) for r in range(n)]
        self.events = dict(decisions=0, handover_ok=0, handover_infeasible=0, handover_relaxed_ball=0, walk_timeout=0,
                           walk_late_handover=0, route_failed=0, replans=0, plan_wait_timeouts=0)
        self.infeasible_reasons = {}
        rec = config['record']
        self.record_envs = [int(i) for i in rec['envs'] if int(i) < n]
        self.record_every = int(rec['every_steps'])
        self.traj = []

    # helpers
    def _ids(self, rows):
        return torch.as_tensor(list(rows), dtype=torch.long, device=self.device)

    def _xy_yaw(self):
        d = self.robot.data
        return d.root_pos_w[:, :2] - self.origin[:, :2], yaw_of(d.root_quat_w)

    def _ball_pos(self):
        return torch.stack([b.data.root_pos_w for b in self.balls], 1) - self.origin[:, None, :]

    def _ball_vel(self):
        return torch.stack([b.data.root_lin_vel_w for b in self.balls], 1)

    def _set_gains(self, ids, which):
        if not len(ids):
            return
        k, e = self.gain[which]
        self.robot.write_joint_stiffness_to_sim(k.expand(len(ids), 2).clone(), joint_ids=self.waist_rp, env_ids=ids)
        self.robot.write_joint_effort_limit_to_sim(e.expand(len(ids), 2).clone(), joint_ids=self.waist_rp, env_ids=ids)

    def classify(self, pos):
        """Ball states (n, 9) ON / POTTED / OFF and pockets (n, 9) from env-frame centres (world.classify on the device)."""
        c = self.c['balls']
        xy = pos[..., :2] - self.center
        below = pos[..., 2] < self.surface_z - float(c['drop_m'])
        m, cut = float(c['tray_margin_m']), self.cut
        inside = ((xy[..., None, 0] >= cut[:, 0] - m) & (xy[..., None, 0] <= cut[:, 1] + m)
                  & (xy[..., None, 1] >= cut[:, 2] - m) & (xy[..., None, 1] <= cut[:, 3] + m))
        pocket = torch.where(inside.any(-1), inside.long().argmax(-1), torch.full_like(below, -1, dtype=torch.long))
        on, potted, off = (torch.full_like(pocket, v) for v in (gw.ON, gw.POTTED, gw.OFF))
        state = torch.where(~below, on, torch.where(pocket >= 0, potted, off))
        return state, torch.where(state == gw.POTTED, pocket, torch.full_like(pocket, -1))

    def _set_route(self, ids, samples, rem, last):
        t = lambda x, dt=torch.float32: torch.as_tensor(np.asarray(x), dtype=dt, device=self.device)
        self.carrot.set(ids, t(samples), t(rem), t(last, torch.long))

    def _hold(self, ids, poses):
        """Point the carrot of each env of ids at its pose (k, 3)."""
        k_max = self.carrot.path.shape[1]
        self.carrot.set(ids, poses[:, None, :].expand(len(ids), k_max, 3), torch.zeros(len(ids), k_max, device=self.device),
                        torch.zeros(len(ids), dtype=torch.long, device=self.device))

    def _goal_to_walker(self, ids):
        xy, _ = self._xy_yaw()
        mask = torch.zeros(self.n, dtype=torch.bool, device=self.device)
        mask[ids] = True
        goal = self.carrot.update(xy, mask)
        w = self.walker
        w.station[ids] = goal[ids, :2]
        w.station_yaw[ids] = goal[ids, 2]

    def _walker_init(self, ids):
        """A walker episode start: last action 0, age 0, every history frame the current one."""
        w = self.walker
        w.action[ids] = 0.
        w.age[ids] = 0
        self._goal_to_walker(ids)
        frame = w.frame(self.robot.data, self.origin, w.action, w.age)[ids]
        w.history[ids] = frame.repeat(1, w.history.shape[1] // frame.shape[1])

    def _close(self, ids, taken):
        for r in ids.tolist():
            cur = self.current[r]
            if cur is None:
                continue
            cur['taken'] = bool(taken)
            cur['closed_step'] = self.step_count
            self.shots[r].append(cur)
            self.current[r] = None

    def _over(self, ids, reason):
        if not len(ids):
            return
        fresh = ids[self.end[ids] < 0]
        if not len(fresh):
            return
        self.end[fresh] = ENDS.index(reason)
        modes = self.mode[fresh].tolist()
        for r, m in zip(fresh.tolist(), modes):
            self.game_log[r].update(end=reason, end_step=self.step_count, end_mode=MODES[m])
            cur = self.current[r]
            if cur is not None:
                cur['ended'] = reason
                self._close(self._ids([r]), taken='strike_start_step' in cur)
        strike = fresh[self.mode[fresh] == STRIKE]
        if len(strike):
            self._resume_walker(strike)
        self.mode[fresh] = OVER
        self.need_plan[fresh] = False

    # start
    def start(self, carrot):
        """Every robot at its start pose with the cue on its fixture, the 9 balls at rest on their spots, the walker's
        gains, every env waiting for its first decision."""
        self.carrot = carrot
        st, n, dev = self.striker, self.n, self.device
        ids = torch.arange(n, device=dev)
        self.env.scene.reset(ids)
        start = torch.as_tensor(self.starts, dtype=torch.float32, device=dev)
        root = self.robot.data.default_root_state.clone()
        root[:, :2] = self.origin[:, :2] + start[:, :2]
        root[:, 2] = self.origin[:, 2] + st.root_z
        zero = torch.zeros(n, device=dev)
        root[:, 3:7] = torch.stack(((start[:, 2] / 2).cos(), zero, zero, (start[:, 2] / 2).sin()), -1)
        root[:, 7:] = 0.
        st._write(ids, root, st.q0.clone())
        spots = torch.as_tensor(self.layouts, dtype=torch.float32, device=dev) + self.center
        for i, b in enumerate(self.balls):
            s = torch.zeros(n, 13, device=dev)
            s[:, :2] = self.origin[:, :2] + spots[:, i]
            s[:, 2] = self.origin[:, 2] + self.ball_z
            s[:, 3] = 1.
            b.write_root_state_to_sim(s, env_ids=ids)
        self.env.sim.forward()
        self.env.scene.update(0.)
        self._set_gains(ids, 'walker')
        # the striker idles off its timeline on a valid dummy shot, since its IK runs every step for every env
        ball = torch.stack((self.center[0].expand(n), self.center[1].expand(n), torch.full((n,), self.ball_z, device=dev)), -1)
        q_chain = st.q_nom[CHAIN_POLICY].expand(n, 7).clone()
        e, v = torch.full((n,), .1, device=dev), torch.full((n,), .4, device=dev)
        st.script.start(ids, ball, zero, e, v, S.tip_speed(v, e, float(st.config['launch_over_tip'])), q_chain, q_chain)
        st.monitor.clear(ids, ball)
        st.offset.fill_(FAR)
        st.episode_length_buf.zero_()
        st.action.zero_()
        st.previous_action.zero_()
        st.probe = True
        st._targets()
        st._observe(ids)
        self._hold(ids, start)
        self._walker_init(ids)
        self.station.copy_(start)
        self.mode.fill_(STAND)
        self.need_plan.fill_(True)
        state, pocket = self.classify(self._ball_pos())
        self.ball_state.copy_(state)
        self.ball_pocket.copy_(pocket)

    # step
    @torch.no_grad()
    def step(self):
        """One control step for every env. Returns True once every game has ended."""
        st, robot, n, d = self.striker, self.robot, self.n, self.robot.data
        strike = self.mode == STRIKE
        walker_targets = self.walker.command()
        a = self.actor(st.history.reshape(n, -1)).clamp(-st.clip, st.clip)
        a = torch.where(strike[:, None], a, torch.zeros_like(a))
        st.previous_action.copy_(st.action)
        st.action.copy_(a)
        legs_cmd = st.legs.command()[:, st.leg_pos]
        st.legs_cmd.copy_(legs_cmd)
        t1 = st.q0.clone()
        t1[:, self.walker_act] = walker_targets
        t2 = st.q0.clone()
        t2[:, st.chain_ids] = torch.maximum(torch.minimum(st.q_des + st.chain_scale * a[:, :7], st.chain_hi), st.chain_lo)
        leg_t = legs_cmd + st.leg_scale * a[:, 7:] if st.with_legs else legs_cmd
        t2[:, st.leg_ids] = torch.maximum(torch.minimum(leg_t, st.leg_hi), st.leg_lo)
        robot.set_joint_position_target(torch.where(strike[:, None], t2, t1))
        zero = torch.zeros_like(st.qd_des)
        robot.set_joint_velocity_target(torch.where(strike[:, None], st.qd_des, zero), joint_ids=st.chain_ids)
        robot.set_joint_effort_target(torch.where(strike[:, None], st._feedforward(), zero), joint_ids=st.chain_ids)
        peak_cue = torch.zeros(n, device=self.device)
        for _ in range(int(st.config['decimation'])):
            self.env.scene.write_data_to_sim()
            self.env.sim.step(render=False)
            self.env.scene.update(st.sim_dt)
            ball_f = st.ball_sensor.data.force_matrix_w[:, 0, 0]
            # the cue's support force, without its contact with the cue ball
            cue_f = (st.sensor.data.net_forces_w[:, st.nonfeet[st.cue_k]] - ball_f).norm(dim=-1)
            peak_cue = torch.maximum(peak_cue, cue_f)
            st.monitor.substep(ball_f.norm(dim=-1))
        self.step_count += 1
        xy, yaw = self._xy_yaw()
        goal = self.carrot.update(xy)
        w = self.walker
        w.station.copy_(goal[:, :2])
        w.station_yaw.copy_(goal[:, 2])
        w.advance(d, self.origin)
        st.episode_length_buf.add_(1)
        st.legs.advance(d, self.origin)
        age = st.episode_length_buf
        tau_now = age.float() * self.dt + st.offset
        tip, axis, tip_v = st._cue()
        pos, vel = self._ball_pos(), self._ball_vel()
        ev = st.monitor.observe(age, st.contact_point, tip, tip_v, axis, pos[:, 0], vel[:, 0])
        # a fall or a lost cue ends the game
        anchor, _ = fixture_errors(d.body_link_state_w[:, st.elbow], self.cue.data.root_link_state_w)
        t = st.term
        fell = (d.root_pos_w[:, 2] - self.origin[:, 2] < t['min_root_height_m']) | (-d.projected_gravity_b[:, 2] < t['min_upright'])
        playing = self.end < 0
        if bool((playing & fell).any()):
            self._over((playing & fell).nonzero().flatten(), 'fell')
        lost = playing & ~fell & (anchor > float(self.c['lost_cue_m']))
        if bool(lost.any()):
            self._over(lost.nonzero().flatten(), 'lost_cue')
        # balls
        state, pocket = self.classify(pos)
        newly = (self.ball_state == gw.ON) & (state != gw.ON)
        if bool(newly.any()):
            for r, b in newly.nonzero().tolist():
                self.potted_log[r].append(dict(step=self.step_count, ball=b, state=int(state[r, b]), pocket=int(pocket[r, b]),
                                               shot=len(self.shots[r])))
            self.ball_state.copy_(torch.where(newly, state, self.ball_state))
            self.ball_pocket.copy_(torch.where(newly, pocket, self.ball_pocket))
        self._roll_resist(pos)
        on = self.ball_state == gw.ON
        cb = self.c['balls']
        dropping = on & (pos[..., 2] < self.surface_z + .02)
        still = ((vel.norm(dim=-1) < float(cb['rest_mps'])) | ~on).all(-1) & ~dropping.any(-1)
        self.rest.copy_(torch.where(still, self.rest + 1, torch.zeros_like(self.rest)))
        self._strike_update(strike & (self.end < 0), ev, tau_now, tip, peak_cue)
        self._walk_update()
        self._plan_update()
        if self.step_count >= self.max_steps:
            self._over((self.end < 0).nonzero().flatten(), 'time')
        st._targets()
        ids = self.handover_ids if self.handover_ids is not None else torch.zeros(0, dtype=torch.long, device=self.device)
        st._observe(ids)
        self.handover_ids = None
        if self.record_envs and self.step_count % self.record_every == 0:
            self._record(pos)
        return bool((self.end >= 0).all())

    def _roll_resist(self, pos):
        """Rolling resistance of the cloth: a ball rolling on it (slip below roll_slip of its speed) loses
        roll_decel * dt of its speed per control step, velocity and spin scaled together. Sliding balls are left to
        the cloth friction."""
        dv = self.roll_decel * self.dt
        on = (self.ball_state == gw.ON) & ((pos[..., 2] - self.ball_z).abs() < self.roll_z_tol)
        for i, b in enumerate(self.balls):
            lin, ang = b.data.root_lin_vel_w, b.data.root_ang_vel_w
            u = lin[:, :2]
            s = u.norm(dim=-1)
            slip = (u - self.ball_r * torch.stack((ang[:, 1], -ang[:, 0]), -1)).norm(dim=-1)
            rolling = on[:, i] & (s > 0) & (slip <= self.roll_slip * s)
            if not bool(rolling.any()):
                continue
            ids = rolling.nonzero().flatten()
            f = (1. - dv / s[ids]).clamp_min(0.)[:, None]
            b.write_root_velocity_to_sim(torch.cat((lin[ids, :2] * f, lin[ids, 2:], ang[ids] * f), -1), env_ids=ids)

    # STRIKE
    def _strike_update(self, active, ev, tau_now, tip, peak_cue):
        st, d = self.striker, self.robot.data
        self.strike_steps.add_(active.long())
        lw, rw = st.rw['launch'], st.rw
        az, sp = T.launch_errors(st.monitor.launch, st.shot_psi, st.shot_v)
        rho, _ = T.contact_geometry(st.monitor.tip_rel, st.monitor.axis, st.script.u)
        clean = (st.monitor.onsets == 1) & ~st.monitor.pushed & ~st.monitor.disturbed
        e = st.ep
        launched = ev['launch'] & active
        age = st.episode_length_buf
        st.launch_age.copy_(torch.where(launched, age, st.launch_age))
        st.parked |= active & (st.launch_age >= 0) & (age - st.launch_age >= self.park_steps)
        e['az'].copy_(torch.where(launched, az, e['az']))
        e['sp'].copy_(torch.where(launched, sp, e['sp']))
        e['rho'].copy_(torch.where((ev['contact'] | ev['launch']) & active, rho, e['rho']))
        e['clean'] |= launched & clean
        e['face'] |= launched & (rho < lw['face_mm'])
        e['double'] |= ev['double'] & active
        touch = (peak_cue > rw['cue_contact']['force_n']) & active
        e['touch_phase'].copy_(torch.where(touch & ~e['cue_touch'], st.phase, e['touch_phase']))
        e['cue_touch'] |= touch
        near = active & ((tau_now - st.t_contact).abs() <= self.dt / 2 + 1e-6)
        e['tip_err_contact'].copy_(torch.where(near, (tip - st.tip_target).norm(dim=-1), e['tip_err_contact']))
        st.missed |= active & (tau_now > st.t_contact + rw['miss_after_s']) & (st.monitor.first < 0)
        finished = active & ((tau_now >= st.t_done) | (self.strike_steps >= self.strike_max))
        if not bool(finished.any()):
            return
        ids = finished.nonzero().flatten()
        q, qd = d.joint_pos[:, st.chain_ids], d.joint_vel[:, st.chain_ids]
        feet = d.body_pos_w[:, st.feet, :2] - self.origin[:, None, :2]
        slip = (feet - st.feet0).norm(dim=-1).amax(-1)
        drift = (d.root_pos_w[:, :2] - self.origin[:, :2] - st.pelvis0).norm(dim=-1)
        parts = T.exit_parts(q, st.q_start, qd, tip[:, 2], st.rail_top, slip, drift, d.root_lin_vel_b[:, :2].norm(dim=-1),
                             rw['exit'])
        cpu = lambda x: x[ids].detach().cpu().tolist()
        rec = dict(az=cpu(e['az']), sp=cpu(e['sp']), rho=cpu(e['rho']), clean=cpu(e['clean']), face=cpu(e['face']),
                   double=cpu(e['double']), cue_touch=cpu(e['cue_touch']), touch_phase=cpu(e['touch_phase']),
                   tip_err_contact=cpu(e['tip_err_contact']), missed=cpu(st.missed), launched=cpu(st.monitor.launched),
                   timed_out=cpu(tau_now < st.t_done), exit_ok=cpu(parts[0] & parts[1] & parts[2] & parts[3] & parts[4] & parts[5]),
                   slip=cpu(slip), drift=cpu(drift), steps=cpu(self.strike_steps))
        rec['exit_parts'] = {k: cpu(p) for k, p in zip(T.EXIT_PARTS, parts)}
        for j, r in enumerate(ids.tolist()):
            out = {k: (v[j] if not isinstance(v, dict) else {kk: vv[j] for kk, vv in v.items()}) for k, v in rec.items()}
            self.current[r]['strike'] = out
            self.current[r]['strike_end_step'] = self.step_count
        self._resume_walker(ids)
        self.mode[ids] = STAND
        self.need_plan[ids] = True
        self.wait[ids] = 0

    def _resume_walker(self, ids):
        """Striker to walker: the walker's gains, the walker carrying the striker's leg history, last action and age,
        holding its station; the striker back off its timeline."""
        st, w = self.striker, self.walker
        self._set_gains(ids, 'walker')
        w.history[ids] = st.legs.history[ids]
        w.action[ids] = st.legs.action[ids]
        w.age[ids] = st.legs.age[ids]
        self._hold(ids, self.station[ids])
        self._goal_to_walker(ids)
        st.offset[ids] = FAR
        st.episode_length_buf[ids] = 0
        st.action[ids] = 0.
        st.previous_action[ids] = 0.

    # WALK
    def _walk_update(self):
        c, d = self.c, self.robot.data
        xy, yaw = self._xy_yaw()
        walking = (self.mode == WALK) & (self.end < 0)
        self.walk_steps.add_(walking.long())
        dist = self.carrot.distance(xy)
        goal = self.carrot.update(xy, torch.zeros(self.n, dtype=torch.bool, device=self.device))
        heading = wrap(goal[:, 2] - yaw)
        a = c['arrival']
        still = (d.root_lin_vel_b[:, :2].norm(dim=-1) <= a['speed_mps']) & (d.root_ang_vel_b[:, 2].abs() <= a['yaw_rate_rad_s'])
        arrived = still & (dist <= a['d_m']) & (heading.abs() <= math.radians(a['heading_deg']))
        loose = still & (dist <= a['loose_d_m']) & (heading.abs() <= math.radians(a['loose_heading_deg']))
        self.streak.copy_(torch.where(walking & arrived, self.streak + 1, torch.zeros_like(self.streak)))
        due = walking & (self.streak >= self.dwell)
        timeout = walking & ~due & (self.walk_steps >= self.walk_max)
        late = timeout & loose
        if bool((timeout & ~loose).any()):
            ids = (timeout & ~loose).nonzero().flatten()
            self.events['walk_timeout'] += len(ids)
            self._walk_record(ids, dist, heading, timeout=True)
            self._replan(ids, 'walk_timeout')
        if bool(late.any()):
            self.events['walk_late_handover'] += int(late.sum())
        if bool((due | late).any()):
            ids = (due | late).nonzero().flatten()
            self._walk_record(ids, dist, heading, timeout=late[ids])
            self._handover(ids)

    def _walk_record(self, ids, dist, heading, timeout):
        """timeout: a bool, or (k,) bool per env of ids."""
        moved = (self._ball_pos()[ids, :, :2] - self.center).cpu().numpy()
        timeout = timeout.tolist() if torch.is_tensor(timeout) else [bool(timeout)] * len(ids)
        for j, r in enumerate(ids.tolist()):
            cur = self.current[r]
            before = np.asarray(cur['decision']['balls'], float)
            alive = np.concatenate(([True], np.asarray(cur['decision']['alive'], bool)))
            shift = np.linalg.norm(moved[j] - before, axis=-1)[alive]
            cur.setdefault('walks', []).append(dict(
                steps=int(self.walk_steps[r]), timeout=bool(timeout[j]), d=float(dist[r]),
                heading_deg=math.degrees(float(heading[r])), balls_moved_max_m=float(shift.max())))

    def _replan(self, ids, why):
        """Back to STAND at the current pose for a new decision now. A game ends after max_replans in a row."""
        for r in ids.tolist():
            self.replans[r] += 1
            self.events['replans'] += 1
            cur = self.current[r]
            cur.setdefault('replans', []).append(why)
            o = cur['decision']
            b = o.get('ban')
            self.bans[r].add(gw.ban_key(*b) if b else gw.ban_key(o['kind'], o.get('obj', -1), o.get('pocket', -1)))
        over = self._ids([self.replans[r] > int(self.c['max_replans']) for r in ids.tolist()]).bool()
        self._over(ids[over], 'handover')
        keep = ids[~over]
        if not len(keep):
            return
        xy, yaw = self._xy_yaw()
        pose = torch.cat((xy[keep], yaw[keep, None]), -1)
        self.station[keep] = pose
        self._hold(keep, pose)
        self._goal_to_walker(keep)
        self.mode[keep] = STAND
        self.need_plan[keep] = True
        self.wait[keep] = 0
        self._close(keep, taken=False)

    def _handover(self, ids):
        """Walker to striker for the arrived envs ids whose shot, measured from where the robot stands, the striker was
        trained on; the others replan."""
        st, w, d = self.striker, self.walker, self.robot.data
        pos, R, _, _ = st._pelvis()
        pos, R = pos[ids], R[ids]
        yaw = yaw_R(R)
        ball = self._ball_pos()[ids, 0]
        rel = ball - pos
        bx = yaw.cos() * rel[:, 0] + yaw.sin() * rel[:, 1]
        by = -yaw.sin() * rel[:, 0] + yaw.cos() * rel[:, 1]
        psi_rel = wrap(self.shot_psi[ids] - yaw)
        v = self.shot_v[ids]
        q_start = d.joint_pos[ids][:, st.chain_ids]
        q_home = home_target(q_start, chain_command(st.q_nom, w, w.action[ids]), self.kp_walker, self.kp_striker)
        c = S.check_candidates(st.chain, q_start, pos, R, bx, by, psi_rel, v, st.config, st.geom, q_home)
        feasible, why, relaxed = self._feasible(c)
        box = S.in_level(dict(bx=bx, by=by, psi_rel=psi_rel, v=v), st.levels[-1])
        ok = feasible & box
        for j, r in enumerate(ids.tolist()):
            reasons = [name for name, bad in why.items() if bool(bad[j])] + ([] if bool(box[j]) else ['outside_top_level'])
            self.current[r].setdefault('handovers', []).append(dict(
                step=self.step_count, bx=float(bx[j]), by=float(by[j]), psi_rel_deg=math.degrees(float(psi_rel[j])),
                v=float(v[j]), e_deg=math.degrees(float(c['e'][j])), ok=bool(ok[j]), reasons=reasons,
                ball_relaxed=bool(relaxed[j])))
            for name in reasons:
                self.infeasible_reasons[name] = self.infeasible_reasons.get(name, 0) + 1
        if bool((~ok).any()):
            bad = ids[~ok]
            self.events['handover_infeasible'] += len(bad)
            self._replan(bad, 'handover_infeasible')
        sel = ok.nonzero().flatten()
        if not len(sel):
            return
        good = ids[sel]
        self.events['handover_ok'] += len(good)
        self.events['handover_relaxed_ball'] += int(relaxed[sel].sum())
        legs = st.legs
        legs.reset(good, w.history[good], w.action[good], w.age[good], self.station[good])
        st.legs_cmd[good] = legs.q_nom_act[st.leg_pos] + legs.scale * w.action[good][:, st.leg_pos].clamp(-legs.clip, legs.clip)
        st.script.start(good, c['ball'][sel], c['psi'][sel], c['e'][sel], c['v'][sel], c['v_c'][sel], c['q_hover'][sel],
                        q_home[sel])
        st.monitor.clear(good, ball[sel])
        st.level[good] = len(st.levels) - 1
        st.kind[good] = 0
        st.q_start[good], st.q_home[good] = q_start[sel], q_home[sel]
        st.feet0[good] = d.body_pos_w[good][:, st.feet, :2] - self.origin[good, None, :2]
        st.pelvis0[good] = d.root_pos_w[good, :2] - self.origin[good, :2]
        st.shot_v[good], st.shot_psi[good] = c['v'][sel], c['psi'][sel]
        st.contact_point[good] = st.script.C[good]
        st.t_contact[good], st.t_done[good] = st.script.tl.t_contact[good], st.script.tl.t_done[good]
        st.episode_length_buf[good] = 0
        st.offset[good] = 0.
        st.action[good] = 0.
        st.previous_action[good] = 0.
        st.missed[good], st.parked[good] = False, False
        st.launch_age[good] = -1
        for val in st.ep.values():
            val[good] = float('nan') if val.dtype.is_floating_point else (-1 if val.dtype == torch.long else False)
        self._set_gains(good, 'striker')
        self.strike_steps[good] = 0
        self.mode[good] = STRIKE
        for r in good.tolist():
            self.current[r]['strike_start_step'] = self.step_count
            self.replans[r] = 0
        self.handover_ids = good

    def _feasible(self, c):
        """check_candidates' verdict and reasons with the cue-ball spot judged by ball_on_cloth, which also admits a
        ball frozen on a cushion or resting by a pocket; and the shots only that relaxed rule admits."""
        legal = ball_on_cloth(self.striker.geom, c['ball'][:, :2], float(self.c['striker_ball_tol_m']))
        reasons = dict(c['reasons'], illegal_ball=~legal)
        return ~torch.stack(list(reasons.values())).any(0), reasons, legal & c['reasons']['illegal_ball']

    def _check(self, envs, cands_list):
        """For each env of envs and its candidate shots: whether the striker can play each at each planner speed,
        (k, len(speeds_mps)) bool. The shot is checked at the station's planned pose, with the env's current pelvis
        height, tilt and chain posture, and must lie in the top curriculum level."""
        st, w, d, dev = self.striker, self.walker, self.robot.data, self.device
        V = np.asarray(self.planner.P['speeds_mps'], float)
        nv = len(V)
        counts = [len(c['obj']) for c in cands_list]
        if sum(counts) == 0:
            return [np.zeros((0, nv), bool) for _ in cands_list]
        t = lambda x: torch.as_tensor(np.asarray(x, float), dtype=torch.float32, device=dev)
        env = torch.as_tensor(np.repeat(np.repeat(np.asarray(envs), counts), nv), dtype=torch.long, device=dev)
        pose = t(np.concatenate([np.repeat(np.asarray(c['pose'], float).reshape(-1, 3), nv, 0) for c in cands_list]))
        bb = t(np.concatenate([np.repeat(np.asarray(c['ball_b'], float).reshape(-1, 2), nv, 0) for c in cands_list]))
        rel = t(np.concatenate([np.repeat(np.asarray(c['rel'], float), nv) for c in cands_list]))
        v = t(np.concatenate([np.tile(V, k) for k in counts]))
        pos, R, _, _ = st._pelvis()
        q = d.joint_pos[:, st.chain_ids]
        q_home = home_target(q, chain_command(st.q_nom, w, w.action), self.kp_walker, self.kp_striker)
        R_p = S.yaw_R(pose[:, 2] - yaw_R(R)[env]) @ R[env]
        p_p = torch.stack((pose[:, 0], pose[:, 1], pos[env, 2]), -1)
        ok = torch.zeros(len(env), dtype=torch.bool, device=dev)
        chunk, top = int(self.c['striker_check_chunk']), st.levels[-1]
        for i in range(0, len(env), chunk):
            j = slice(i, i + chunk)
            e = env[j]
            c = S.check_candidates(st.chain, q[e], p_p[j], R_p[j], bb[j, 0], bb[j, 1], rel[j], v[j], st.config, st.geom,
                                   q_home[e])
            feasible, _, _ = self._feasible(c)
            ok[j] = feasible & S.in_level(dict(bx=bb[j, 0], by=bb[j, 1], psi_rel=rel[j], v=v[j]), top)
        ok = ok.cpu().numpy()
        out, at = [], 0
        for k in counts:
            out.append(ok[at:at + k * nv].reshape(k, nv))
            at += k * nv
        return out

    # PLAN
    def _plan_update(self):
        c = self.c
        due = (self.mode == STAND) & self.need_plan & (self.end < 0)
        self.wait.add_(due.long())
        ready = due & ((self.rest >= self.rest_steps) | (self.wait >= self.settle_max))
        if not bool(ready.any()):
            return
        ids = ready.nonzero().flatten()
        self.events['plan_wait_timeouts'] += int((self.rest[ids] < self.rest_steps).sum())
        state = self.ball_state[ids].cpu().numpy()
        pos = self._ball_pos()[ids].cpu().numpy()
        center = np.asarray(self.planner.table['center'], float)
        for j, r in enumerate(ids.tolist()):
            cur = self.current[r]
            if cur is not None and 'strike' in cur:
                cur['pots'] = [p for p in self.potted_log[r] if p['shot'] == len(self.shots[r])]
                cur['balls_after'] = (pos[j, :, :2] - center).tolist()
                cur['state_after'] = state[j].tolist()
                cur['settled'] = bool(self.rest[r] >= self.rest_steps)
                self._close(self._ids([r]), taken=True)
                self.bans[r].clear()
        ends, jobs, rows = dict(scratch=[], cleared=[], shots=[]), [], []
        for j, r in enumerate(ids.tolist()):
            if state[j, 0] != gw.ON:
                ends['scratch'].append(r)
            elif not (state[j, 1:] == gw.ON).any():
                ends['cleared'].append(r)
            elif sum(1 for s in self.shots[r] if s.get('taken')) >= int(c['max_shots']):
                ends['shots'].append(r)
            else:
                xy = pos[j, :, :2] - center
                jobs.append(dict(cue=xy[0], objs=xy[1:], alive=state[j, 1:] == gw.ON, ban=set(self.bans[r]),
                                 deferrals=self.deferrals[r]))
                rows.append(r)
        for why, lst in ends.items():
            self._over(self._ids(lst), why)
        self.need_plan[ids] = False
        if not rows:
            return
        out = gw.decide(self.planner, self.decide_cfg, jobs, [self.rngs[r] for r in rows],
                        check=lambda cands: self._check(rows, cands))
        self.events['decisions'] += len(rows)
        xy, _ = self._xy_yaw()
        start_xy = xy.cpu().numpy()
        walk, stuck, failed = [], [], []
        for r, o, job in zip(rows, out, jobs):
            o = {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in o.items()}
            o['balls'] = np.concatenate((job['cue'][None], job['objs'])).tolist()
            o['alive'] = job['alive'].tolist()
            o['bans'] = sorted(list(b) for b in job['ban'])
            o['decision_step'] = self.step_count
            self.deferrals[r] = self.deferrals[r] + 1 if 'deferred' in o else 0
            self.current[r] = dict(decision=o)
            if o['kind'] == 'stuck':
                stuck.append(r)
                continue
            try:
                samples, rem, last, rec = gw.route(self.planner, start_xy[r], np.asarray(o['station'], float))
            except (ValueError, RuntimeError) as error:
                self.current[r]['route_error'] = repr(error)
                failed.append(r)
                continue
            self.current[r]['route'] = rec
            walk.append((r, samples, rem, last, o))
        self._over(self._ids(stuck), 'stuck')
        if failed:
            self.events['route_failed'] += len(failed)
            self._over(self._ids(failed), 'route')
        if not walk:
            return
        ids = self._ids([x[0] for x in walk])
        self._set_route(ids, np.stack([x[1] for x in walk]), np.stack([x[2] for x in walk]), np.array([x[3] for x in walk]))
        f = lambda key: torch.tensor(np.array([x[4][key] for x in walk], float), dtype=torch.float32, device=self.device)
        self.station[ids] = f('station')
        self.shot_psi[ids] = f('psi')
        self.shot_v[ids] = f('speed')
        self._goal_to_walker(ids)
        self.mode[ids] = WALK
        self.walk_steps[ids] = 0
        self.streak[ids] = 0

    # records
    def _record(self, pos):
        d, ids = self.robot.data, self.record_envs
        o = self.origin[ids]
        cue = self.cue.data.root_state_w[ids, :7].clone()
        cue[:, :3] -= o
        self.traj.append(dict(step=self.step_count, root_pos=(d.root_pos_w[ids] - o).cpu(), root_quat=d.root_quat_w[ids].cpu(),
                              joint_pos=d.joint_pos[ids].cpu(), cue=cue.cpu(), balls=pos[ids].cpu(), mode=self.mode[ids].cpu()))

    def trajectory(self):
        """Recorded states of the record envs (env frame), stacked over the recorded steps."""
        if not self.traj:
            return {}
        out = {k: torch.stack([f[k] for f in self.traj]).numpy() for k in self.traj[0] if k != 'step'}
        out['step'] = np.array([f['step'] for f in self.traj])
        out['envs'] = np.array(self.record_envs)
        out['dt'] = np.array(self.dt)
        out['joint_names'] = np.array(self.robot.joint_names)
        return out

    def records(self):
        """Every decision record of every game, closed or still open."""
        return [dict(game=r, shots=self.shots[r], open=self.current[r], potted=self.potted_log[r], log=self.game_log[r])
                for r in range(self.n)]

    def summary(self):
        """Per-game outcome and the run's totals."""
        end = self.end.cpu().tolist()
        state = self.ball_state.cpu().numpy()
        games = []
        for r in range(self.n):
            taken = [s for s in self.shots[r] if s.get('taken')]
            games.append(dict(game=r, end=ENDS[end[r]] if end[r] >= 0 else 'playing', potted=int((state[r, 1:] == gw.POTTED).sum()),
                              objects_off=int((state[r, 1:] == gw.OFF).sum()), cue_state=int(state[r, 0]), shots=len(taken),
                              kinds={k: sum(1 for s in taken if s['decision']['kind'] == k) for k in gw.KINDS},
                              decisions=len(self.shots[r]), end_step=self.game_log[r].get('end_step'),
                              end_mode=self.game_log[r].get('end_mode')))
        strikes = [s['strike'] for r in range(self.n) for s in self.shots[r] if 'strike' in s]
        pots = [s for r in range(self.n) for s in self.shots[r] if 'strike' in s and s['decision']['kind'] == 'pot']
        good = [x for x in strikes if x['clean'] and x['face'] and not x['double'] and x['az'] is not None and math.isfinite(x['az'])]
        az, sp = np.array([x['az'] for x in good]), np.array([x['sp'] for x in good])
        hit = lambda s, pocket: any(p['ball'] == s['decision']['obj'] + 1 and p['state'] == gw.POTTED
                                    and (not pocket or p['pocket'] == s['decision']['pocket']) for p in s.get('pots', []))
        q = lambda x, p: float(np.quantile(x, p)) if len(x) else None
        walks = [w for r in range(self.n) for s in self.shots[r] for w in s.get('walks', [])]
        cleared = sum(1 for x in games if x['end'] == 'cleared')
        return dict(
            games=self.n, cleared=cleared, clear_rate=cleared / self.n,
            ends={k: sum(1 for x in games if x['end'] == k) for k in ENDS + ('playing',)},
            potted_mean=float(np.mean([x['potted'] for x in games])),
            potted_hist=np.bincount([x['potted'] for x in games], minlength=9).tolist(),
            shots_mean=float(np.mean([x['shots'] for x in games])), steps=self.step_count, sim_s=self.step_count * self.dt,
            events=dict(self.events), handover_infeasible_reasons=dict(self.infeasible_reasons),
            decisions_by_kind={k: sum(1 for r in range(self.n) for s in self.shots[r] if s['decision']['kind'] == k)
                               for k in gw.KINDS + ('stuck',)},
            falls_by_mode={m: sum(1 for x in games if x['end'] == 'fell' and x['end_mode'] == m) for m in MODES},
            walks=len(walks), walk_timeouts=sum(1 for w in walks if w['timeout']),
            strikes=len(strikes), strikes_valid_face=len(good), strike_launched=sum(1 for x in strikes if x['launched']),
            strike_missed=sum(1 for x in strikes if x['missed']), strike_double=sum(1 for x in strikes if x['double']),
            strike_exit_ok=sum(1 for x in strikes if x['exit_ok']),
            az_abs_q=[q(np.abs(az), p) for p in (.5, .9)], sp_err_q=[q(sp, p) for p in (.1, .5, .9)],
            pot_attempts=len(pots), called_ball_potted=sum(1 for s in pots if hit(s, False)),
            called_pocket_potted=sum(1 for s in pots if hit(s, True)),
            per_game=games)
