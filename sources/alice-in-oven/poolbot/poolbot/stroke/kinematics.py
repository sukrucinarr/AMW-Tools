"""Kinematics of the cue mounted on G1's right elbow link.

The cue is rigid on right_elbow_link, so its pose depends on seven joints: waist yaw/roll/pitch and the right
shoulder pitch/roll/yaw and elbow. A stroke along the cue axis with the axis held fixed is five constraints
(tip position and axis direction); the solver uses a weighted damped pseudo-inverse with a null-space pull.
"""
import json
import math
from pathlib import Path

import torch

CHAIN_FILE = Path(__file__).resolve().parent.parent / 'data' / 'g1_cue_chain.json'
RADIUS = .028575
DT = .02


def rpy_matrix(r, p, y):
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return torch.tensor([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                         [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                         [-sp, cp * sr, cp * cr]], dtype=torch.float64)


def axis_rotation(axis, q):
    """(..., 3, 3) rotations about a unit axis (3,) by angles q (...)."""
    a = axis / axis.norm()
    k = torch.zeros(3, 3, dtype=q.dtype, device=q.device)
    k[0, 1], k[0, 2], k[1, 0], k[1, 2], k[2, 0], k[2, 1] = -a[2], a[1], a[2], -a[0], -a[1], a[0]
    s, c = q.sin()[..., None, None], q.cos()[..., None, None]
    return torch.eye(3, dtype=q.dtype, device=q.device) + s * k + (1 - c) * (k @ k)


def quat_matrix(qwxyz):
    """(..., 4) quaternions (w, x, y, z) -> (..., 3, 3) rotation matrices."""
    w, x, y, z = qwxyz.unbind(-1)
    return torch.stack((1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                        2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                        2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)), -1).reshape(*qwxyz.shape[:-1], 3, 3)


class Chain:
    """Forward kinematics and Jacobians of the pelvis -> right_elbow_link chain and the cue on it (pelvis frame)."""

    JOINTS = ('waist_yaw_joint', 'waist_roll_joint', 'waist_pitch_joint', 'right_shoulder_pitch_joint',
              'right_shoulder_roll_joint', 'right_shoulder_yaw_joint', 'right_elbow_joint')

    def __init__(self, spec=None, device='cpu', dtype=torch.float32):
        spec = json.loads(CHAIN_FILE.read_text()) if spec is None else spec
        if spec['base'] != 'pelvis' or spec['tip'] != 'right_elbow_link':
            raise ValueError('not the pelvis -> right_elbow_link chain')
        self.spec, self.device, self.dtype = spec, device, dtype
        self.joints = []
        for j in spec['joints']:
            self.joints.append(dict(name=j['name'], child=j['child'], revolute=j['type'] == 'revolute',
                                    xyz=torch.tensor(j['xyz'], dtype=dtype, device=device),
                                    R=rpy_matrix(*j['rpy']).to(device, dtype),
                                    axis=None if j['axis'] is None else torch.tensor(j['axis'], dtype=dtype, device=device)))
        rev = [j for j in spec['joints'] if j['type'] == 'revolute']
        self.names = [j['name'] for j in rev]
        if tuple(self.names) != self.JOINTS:
            raise ValueError('unexpected chain joints %s' % self.names)
        self.lower = torch.tensor([j['lower'] for j in rev], dtype=dtype, device=device)
        self.upper = torch.tensor([j['upper'] for j in rev], dtype=dtype, device=device)
        cue = spec['cue']
        self.cue_offset = torch.tensor(cue['offset_in_elbow_link_m'], dtype=dtype, device=device)
        self.tip_length = float(cue['tip_along_x_m'])
        self.shaft_radius = float(cue['shaft_radius_m'])

    def fk(self, q):
        """q (B, 7) -> elbow-link rotation (B, 3, 3), position (B, 3), joint axes (B, 7, 3) and origins (B, 7, 3)."""
        B = q.shape[0]
        R = torch.eye(3, dtype=q.dtype, device=q.device).expand(B, 3, 3)
        p = torch.zeros(B, 3, dtype=q.dtype, device=q.device)
        axes, origins, k = [], [], 0
        for j in self.joints:
            p = p + R @ j['xyz']
            R = R @ j['R']
            if j['revolute']:
                axes.append(R @ j['axis'])
                origins.append(p)
                R = R @ axis_rotation(j['axis'], q[:, k])
                k += 1
        return R, p, torch.stack(axes, 1), torch.stack(origins, 1)

    def links(self, q):
        """q (B, 7) -> {child link name: (rotation (B, 3, 3), origin (B, 3))} for every link of the chain."""
        B = q.shape[0]
        R = torch.eye(3, dtype=q.dtype, device=q.device).expand(B, 3, 3)
        p = torch.zeros(B, 3, dtype=q.dtype, device=q.device)
        out, k = {}, 0
        for j in self.joints:
            p = p + R @ j['xyz']
            R = R @ j['R']
            if j['revolute']:
                R = R @ axis_rotation(j['axis'], q[:, k])
                k += 1
            out[j['child']] = (R, p)
        return out

    def cue(self, q):
        """Cue state at q (B, 7): tip, axis x, centre of mass, elbow rotation, and the Jacobians (B, 3, 7) of the tip,
        the axis, the centre of mass and the angular velocity."""
        R, p, axes, origins = self.fk(q)
        com = p + R @ self.cue_offset
        x = R[..., :, 0]
        tip = com + self.tip_length * x
        J_tip = torch.cross(axes, (tip[:, None] - origins), dim=-1).transpose(1, 2)
        J_com = torch.cross(axes, (com[:, None] - origins), dim=-1).transpose(1, 2)
        J_x = torch.cross(axes, x[:, None].expand_as(axes), dim=-1).transpose(1, 2)
        return dict(R=R, elbow=p, com=com, x=x, tip=tip, J_tip=J_tip, J_com=J_com, J_x=J_x, J_w=axes.transpose(1, 2))


def angle_deg(a, b):
    """Angle (deg) between unit vectors (B, 3)."""
    return torch.rad2deg(torch.atan2(torch.cross(a, b, dim=-1).norm(dim=-1), (a * b).sum(-1)))


def weighted_pinv(J, w, lam):
    """W^-1 J^T (J W^-1 J^T + lam I)^-1 for J (B, m, n) and joint weights w (n,)."""
    JW = J / w
    A = JW @ J.transpose(1, 2) + lam * torch.eye(J.shape[1], dtype=J.dtype, device=J.device)
    return JW.transpose(1, 2) @ torch.linalg.inv(A)


def solve(chain, q0, tip_d, u_d, q_ref, iters, w, lam=1e-4, axis_weight=.25, null_gain=.1, step=.15, margin=.03):
    """IK for tip position tip_d (B, 3) and cue axis u_d (B, 3) from q0 (B, 7), with the null space pulled toward
    q_ref and joint weights w (7,). Returns q, tip error (m) and axis error (deg)."""
    q = q0.clone()
    lo, hi = chain.lower + margin, chain.upper - margin
    eye = torch.eye(q.shape[1], dtype=q.dtype, device=q.device)
    for _ in range(iters):
        c = chain.cue(q)
        e = torch.cat((tip_d - c['tip'], axis_weight * (u_d - c['x'])), -1)
        J = torch.cat((c['J_tip'], axis_weight * c['J_x']), 1)
        P = weighted_pinv(J, w, lam)
        dq = (P @ e[..., None])[..., 0] + ((eye - P @ J) @ (null_gain * (q_ref - q))[..., None])[..., 0]
        q = torch.maximum(torch.minimum(q + dq.clamp(-step, step), hi), lo)
    c = chain.cue(q)
    tip_err = (c['tip'] - tip_d).norm(dim=-1)
    axis_err = angle_deg(c['x'], u_d)
    return q, tip_err, axis_err


def joint_velocity(chain, q, v_tip, w, lam=1e-4, axis_weight=.25, axis_rate=None):
    """Joint velocities (B, 7) that move the tip at v_tip (B, 3) and turn the cue axis at axis_rate (B, 3); None
    holds the axis."""
    c = chain.cue(q)
    J = torch.cat((c['J_tip'], axis_weight * c['J_x']), 1)
    rhs = torch.cat((v_tip, torch.zeros_like(v_tip) if axis_rate is None else axis_weight * axis_rate), -1)
    return (weighted_pinv(J, w, lam) @ rhs[..., None])[..., 0]


def line_direction(psi, elevation):
    """Unit cue axis pointing at the ball: azimuth psi, pitched down by elevation (B,) -> (B, 3)."""
    ce = elevation.cos()
    return torch.stack((ce * psi.cos(), ce * psi.sin(), -elevation.sin()), -1)


def min_elevation(depth_h, rail_top_above_ball_center, shaft_radius, margin):
    """Smallest elevation (rad) at which the shaft clears the rail top by `margin`, for a horizontal distance depth_h
    (B,) from the ball centre to the cushion face along the shot."""
    need = rail_top_above_ball_center + margin
    e = torch.zeros_like(depth_h)
    for _ in range(30):
        e = torch.atan((need + shaft_radius / e.cos()) / depth_h)
    return e
