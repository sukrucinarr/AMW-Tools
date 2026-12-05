"""Batched rigid transforms as (x, y, z, qx, qy, qz, qw)."""

import torch


def multiply(a, b):
    av, aw = a[..., :3], a[..., 3:]
    bv, bw = b[..., :3], b[..., 3:]
    av, bv = torch.broadcast_tensors(av, bv)
    return torch.cat(
        (aw * bv + bw * av + torch.cross(av, bv, dim=-1), aw * bw - (av * bv).sum(-1, keepdim=True)), -1
    )


def rotate(q, v):
    axis, v = torch.broadcast_tensors(q[..., :3], v)
    uv = torch.cross(axis, v, dim=-1)
    return v + 2 * (q[..., 3:] * uv + torch.cross(axis, uv, dim=-1))


def compose(a, b):
    return torch.cat((a[..., :3] + rotate(a[..., 3:], b[..., :3]), multiply(a[..., 3:], b[..., 3:])), -1)


def inverse(a):
    q = torch.cat((-a[..., 3:6], a[..., 6:]), -1)
    return torch.cat((rotate(q, -a[..., :3]), q), -1)


def relative(parent, child):
    return compose(inverse(parent), child)


SLERP_SINE_TOLERANCE = 1e-5


def interpolate(start, end, fraction):
    """Linear translation and shortest-arc spherical interpolation."""
    a, b = start[..., 3:], end[..., 3:]
    dot = (a * b).sum(-1, keepdim=True)
    b = torch.where(dot < 0, -b, b)
    angle = dot.abs().clamp(max=1).acos()
    sine = angle.sin()
    q = ((1 - fraction) * angle).sin() * a + (fraction * angle).sin() * b
    q = torch.where(
        sine > SLERP_SINE_TOLERANCE, q / sine.clamp_min(SLERP_SINE_TOLERANCE), a.lerp(b, fraction)
    )
    return torch.cat(
        (start[..., :3].lerp(end[..., :3], fraction), torch.nn.functional.normalize(q, dim=-1)), -1
    )


def rpy(q):
    x, y, z, w = q.unbind(-1)
    return torch.stack(
        (
            torch.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)),
            torch.asin((2 * (w * y - z * x)).clamp(-1, 1)),
            torch.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)),
        ),
        -1,
    )


def yaw_rotation(angle):
    q = angle.new_zeros((*angle.shape, 4))
    q[..., 2] = (angle / 2).sin()
    q[..., 3] = (angle / 2).cos()
    return q


def ground_frame(root, use_y_axis=False):
    """Project a pose onto the floor, using the same heading axis for a pair of poses."""
    pos = root[..., :3].clone()
    pos[..., 2] = 0
    q = root[..., 3:]
    if use_y_axis:
        axis = rotate(q, q.new_tensor([0, 1, 0]))
        yaw = torch.atan2(axis[..., 1], axis[..., 0])
    else:
        yaw = rpy(q)[..., 2]
    return torch.cat((pos, yaw_rotation(yaw)), -1)
