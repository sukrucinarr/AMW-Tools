"""Task success at the current physics state (paper section IV-B)."""

import torch

from ..geometry import compose, inverse, relative, rotate
from .scenes import (
    BOARD_CENTER_M,
    BOARD_HALF_EXTENTS_M,
    BOTTLE_RIM_HEIGHT_M,
    BOX_HALF_EXTENTS_M,
    CUBE_HALF_SIDE_M,
    CUP_RIM_HEIGHT_M,
    SMALL_CUBE_HALF_SIDE_M,
    SUCCESS,
    TABLE_SIZE_M,
)


def success(env):
    task = env.name
    obj = env.object_pose()
    delta = obj[:, :3] - env.initial_object[:, :3]
    if task in ("LiftBox", "GraspCube"):
        vertical = rotate(inverse(obj)[:, 3:], obj.new_tensor([0, 0, 1])).abs()
        if task == "LiftBox":
            half_extents = obj.new_tensor(BOX_HALF_EXTENTS_M)
            return obj[:, 2] - (vertical * half_extents).sum(-1) >= SUCCESS.box_clearance_m
        bottom = obj[:, 2] - SMALL_CUBE_HALF_SIDE_M * vertical.sum(-1)
        return bottom >= env.actor("table")[:, 2] + TABLE_SIZE_M[2] / 2 + SUCCESS.grasp_clearance_m
    if task == "PushCube":
        return delta[:, 1] >= SUCCESS.cube_push_m
    if task == "PushCart":
        return env.actor("object")[:, 0] - env.initial_cart_x >= SUCCESS.cart_push_m
    if task == "OpenCabinet":
        return torch.linalg.vector_norm(delta, dim=-1) > SUCCESS.handle_travel_m
    if task == "EraseBoard":
        # Distance to the finite board surface in the board's mesh frame.
        local = relative(env.actor("board"), obj)[:, :3]
        center = local.new_tensor(BOARD_CENTER_M)
        half = local.new_tensor(BOARD_HALF_EXTENTS_M)
        gap = ((local - center).abs() - half).clamp_min(0).norm(dim=-1)
        near = gap < SUCCESS.board_gap_m
        env.wipe_start_y = torch.where(near, torch.minimum(env.wipe_start_y, obj[:, 1]), torch.inf)
        return near & (obj[:, 1] - env.wipe_start_y >= SUCCESS.wipe_distance_m)
    if task == "PourWater":
        bottle_top = compose(obj, obj.new_tensor([0, 0, BOTTLE_RIM_HEIGHT_M, 0, 0, 0, 1]))
        cup_top = compose(env.actor("cup"), obj.new_tensor([0, 0, CUP_RIM_HEIGHT_M, 0, 0, 0, 1]))
        return (bottle_top[:, :3] - cup_top[:, :3]).norm(dim=-1) < SUCCESS.rim_distance_m

    left, right = env.hand_positions()
    left_dist = (left - obj[:, :3]).norm(dim=-1)
    right_dist = (right - obj[:, :3]).norm(dim=-1)
    if task == "PressCube":
        cube = inverse(obj)
        centers = torch.stack((left, right), 1)
        local = rotate(cube[:, None, 3:], centers) + cube[:, None, :3]
        gap = (local.abs() - CUBE_HALF_SIDE_M).clamp_min(0).norm(dim=-1)
        return gap.amin(-1) < SUCCESS.press_distance_m
    # Ownership can switch while both hands touch the cube. The receiver must carry it clear of the table.
    distances = torch.stack((left_dist, right_dist), -1)
    if env.task.gripper:
        distances = distances.masked_fill(~env.grip.bool(), torch.inf)
    owner = (distances < SUCCESS.hand_distance_m) & (
        distances + SUCCESS.receiver_margin_m < distances.flip(-1)
    )
    table = env.actor("table")
    half_side = SMALL_CUBE_HALF_SIDE_M if env.task.gripper else CUBE_HALF_SIDE_M
    above_base = (
        (obj[:, :2] - table[:, :2]).abs() <= (obj.new_tensor(TABLE_SIZE_M[:2]) / 2) + half_side
    ).all(-1)
    on_table = above_base & (
        obj[:, 2] <= table[:, 2] + TABLE_SIZE_M[2] / 2 + half_side + SUCCESS.support_margin_m
    )
    env.previous_holder &= (distances.amin(-1) < SUCCESS.hand_distance_m)[:, None]
    completed = (
        (owner & env.previous_holder.flip(-1)).any(-1)
        & ~on_table
        & (obj[:, 2] > half_side + SUCCESS.support_margin_m)
    )
    env.previous_holder |= owner
    return completed
