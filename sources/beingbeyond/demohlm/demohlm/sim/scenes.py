"""Scene layouts and initial-state distributions. Positions are in metres and angles in radians."""

from dataclasses import dataclass
from math import pi
from typing import Optional


@dataclass(frozen=True)
class Actor:
    """Nominal rigid-body pose in the simulator world frame, using XYZ and roll/pitch/yaw."""

    name: str
    asset: str
    xyz: tuple
    rpy: tuple = (0, 0, 0)
    fixed: bool = False
    gravity: bool = True


@dataclass(frozen=True)
class Task:
    """Robot XY position, yaw half-range and object translation offsets from its nominal pose."""

    gripper: bool
    actors: tuple
    robot_x: tuple = (-1.2, -0.5)
    robot_y: float = 0.2
    robot_yaw: float = pi / 8
    object_y: tuple = (0, 0.1)
    object_z: tuple = (-0.2, 0)
    object_yaw: float = pi
    target_link: Optional[str] = None
    # Task frame expressed in the object mesh frame: XYZ metres and XYZW quaternion.
    target_offset: Optional[tuple] = None


TABLE = Actor("table", "table", (0.75, 0, 0.69), fixed=True)
CUBE = "cube/cube.urdf"
SMALL = "cube/small_cube.urdf"
BOX = "box/real_box.urdf"

TASKS = {
    "LiftBox": Task(
        False,
        (Actor("object", BOX, (0.35, 0, 0.195)),),
        object_y=(0, 0),
        object_z=(0, 0),
        object_yaw=pi / 800,
    ),
    "PressCube": Task(
        False,
        (
            Actor("object", CUBE, (0.35, -0.15, 1), fixed=True),
            Actor("table", "wide_table", (0.45, 0, 0.69), (0, pi / 2, 0), fixed=True),
        ),
        robot_y=0.3,
    ),
    "PushCube": Task(
        False, (Actor("object", CUBE, (0.35, -0.16, 0.74)), TABLE), robot_y=0.3, object_y=(0, 0.08)
    ),
    "Handover": Task(
        False,
        (Actor("object", CUBE, (0.35, -0.16, 0.74)), TABLE),
        robot_x=(-0.6, -0.5),
        robot_y=0.05,
        robot_yaw=pi / 16,
        object_y=(0, 0.02),
        object_z=(-0.05, 0),
        object_yaw=pi / 4,
    ),
    "GraspCube": Task(True, (Actor("object", SMALL, (0.35, -0.18, 0.74)), TABLE)),
    "OpenCabinet": Task(
        True,
        (
            Actor("object", "cabinet_handle/handle.urdf", (0.35, -0.15, 0.9), fixed=True),
            Actor("cabinet", "cabinet/mobility.urdf", (6.65, -0.15, 0.6), fixed=True),
            Actor("table", "table", (0.75, 0, 0), fixed=True),
        ),
        object_z=(-0.2, -0.03),
        object_yaw=0,
        target_link="handle",
    ),
    "PushCart": Task(
        True,
        (Actor("object", "cart/mobility.urdf", (0.9, 0, 0.178), (0, 0, pi)),),
        robot_x=(-1.2, -0.3),
        object_y=(0, 0.001),
        object_z=(0, 0.001),
        object_yaw=0,
        target_offset=(0.1, 0.0, 0.06, 0.5, 0.5, -0.5, 0.5),
    ),
    "EraseBoard": Task(
        True,
        (
            Actor("object", "cube/eraser.urdf", (0.35, -0.18, 1), (0, -pi / 2, 0), gravity=False),
            Actor("board", "cube/whiteboard.urdf", (0.5885, 0, 0.9), (pi / 2, 0, pi / 2), fixed=True),
        ),
        robot_x=(-1.2, -0.3),
        object_z=(-0.2, -0.05),
        object_yaw=pi / 1000,
    ),
    "PourWater": Task(
        True,
        (
            Actor("object", "cube/bottle.urdf", (0.35, -0.18, 0.7)),
            TABLE,
            Actor("cup", "cube/cup.urdf", (0.35, 0.18, 0.705)),
        ),
        robot_x=(-1.2, -0.3),
        robot_y=0.3,
        object_y=(0, 0),
        object_z=(-0.1, -0.09),
        object_yaw=0,
    ),
    "ExchangeCube": Task(
        True,
        (Actor("object", SMALL, (0.35, -0.18, 0.74)), TABLE),
        robot_x=(-1.2, -0.3),
        robot_y=0.3,
        object_y=(0, 0.08),
        object_z=(-0.15, -0.03),
    ),
}


# Table III: robot x/y widths [m], yaw half-range [rad], object y/z widths [m], yaw half-range [rad].
# The near edge of the robot x range is fixed in the simulator world frame.
REGION_NEAR_X_M = -0.3
REGIONS = {
    "R1": (0.3, 0.1, pi / 6, 0.02, 0.05, pi / 4),
    "R2": (0.7, 0.2, pi / 6, 0.05, 0.10, pi / 2),
    "R3": (0.9, 0.6, pi / 4, 0.10, 0.20, pi),
}

# Full scene dimensions and local feature positions, in metres.
TABLE_SIZE_M = (0.9, 1.0, 0.02)
WIDE_TABLE_SIZE_M = (1.5, 1.5, 0.02)
BOX_HALF_EXTENTS_M = (0.0925, 0.13, 0.195)
CUBE_HALF_SIDE_M = 0.0285
SMALL_CUBE_HALF_SIDE_M = 0.02
BOARD_CENTER_M = (0.01313, 0.00692, 0.0)
BOARD_HALF_EXTENTS_M = (0.375, 0.25, 0.0025)
PALM_CENTERS_M = ((0.053613, -0.002959, 0.002154), (0.053613, 0.002959, 0.002154))
BOTTLE_RIM_HEIGHT_M = 0.152088
CUP_RIM_HEIGHT_M = 0.0525
POUR_TARGET_SWITCH_Y_M = -0.1


# Paper section IV-B and the numerical hand-transfer definition used in simulation.
@dataclass(frozen=True)
class SuccessCriteria:
    box_clearance_m: float = 0.4
    grasp_clearance_m: float = 0.2
    press_distance_m: float = 0.05
    cube_push_m: float = 0.4
    cart_push_m: float = 0.2
    handle_travel_m: float = 0.1
    wipe_distance_m: float = 0.4
    board_gap_m: float = 0.05
    rim_distance_m: float = 0.1
    hand_distance_m: float = 0.08
    receiver_margin_m: float = 0.01
    support_margin_m: float = 0.01


SUCCESS = SuccessCriteria()
