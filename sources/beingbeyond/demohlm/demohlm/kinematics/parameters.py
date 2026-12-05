"""Differential IK parameters shared by the released task references."""

from dataclasses import dataclass


@dataclass(frozen=True)
class IKParameters:
    head_position_cost: float = 1.0
    head_rotation_cost: float = 1.0
    hand_position_cost: float = 10.0
    palm_rotation_cost: float = 5.0
    gripper_rotation_cost: float = 10.0
    posture_cost: float = 0.01
    clearance_m: float = 0.01
    barrier_gain: float = 5.0
    safe_displacement_gain: float = 0.001


IK = IKParameters()
DEFAULT_WORKER_LIMIT = 16
