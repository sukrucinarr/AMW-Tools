"""The cue held rigidly on the right elbow link.

The cue body origin is its centre of mass, at a fixed offset in the elbow link frame with the same orientation;
the tip is TIP_FROM_ROOT along the cue's local +x.
"""
import torch

from poolbot.frames import rotate

FIXTURE_OFFSET = (.3, -.065, -.035)
TIP_FROM_ROOT = .725


def attached_cue_state(elbow_state):
    """Cue root state (..., 13: pos, quat, lin vel, ang vel; world frame) rigidly attached to the elbow link state."""
    offset = elbow_state.new_tensor(FIXTURE_OFFSET).expand_as(elbow_state[..., :3])
    r = rotate(elbow_state[..., 3:7], offset)
    return torch.cat((elbow_state[..., :3] + r, elbow_state[..., 3:7],
                      elbow_state[..., 7:10] + torch.cross(elbow_state[..., 10:13], r, dim=-1),
                      elbow_state[..., 10:13]), dim=-1)


def fixture_errors(elbow_state, cue_state):
    """Position (m) and angle (rad) of the simulated cue from where the fixture puts it."""
    expected = attached_cue_state(elbow_state)
    position = (cue_state[..., :3] - expected[..., :3]).norm(dim=-1)
    a = cue_state[..., 3:7]
    b = expected[..., 3:7]
    a = a / a.norm(dim=-1, keepdim=True).clamp_min(1e-12)
    b = b / b.norm(dim=-1, keepdim=True).clamp_min(1e-12)
    b = b * torch.where((a * b).sum(-1, keepdim=True) < 0, -1., 1.)
    angle = 4 * torch.atan2((a - b).norm(dim=-1), (a + b).norm(dim=-1).clamp_min(1e-12))
    return position, angle


def cue_pose(root_pos, root_quat):
    """Cue tip (..., 3) and unit axis (..., 3) from the cue root position and orientation."""
    axis = rotate(root_quat, root_quat.new_tensor([1., 0., 0.]).expand_as(root_pos))
    return root_pos + TIP_FROM_ROOT * axis, axis
