"""G1 joint groups and the rigid task frames defined in the robot descriptions."""

from functools import lru_cache
from xml.etree import ElementTree

import numpy as np
from scipy.spatial.transform import Rotation

from . import RESOURCES
from .settings import NOMINAL_PELVIS_HEIGHT_M

IK_URDF = RESOURCES / "assets/g1/g1.urdf"
FRAMES = ("mid360_link", "left_rubber_hand", "right_rubber_hand")
SIM_FRAME_PARENTS = ("torso_link", "left_wrist_yaw_link", "right_wrist_yaw_link")
SIDES = ("left", "right")
LEGS = ("hip_pitch", "hip_roll", "hip_yaw", "knee", "ankle_pitch", "ankle_roll")
WAIST = ("waist_yaw", "waist_roll", "waist_pitch")
ARM = ("shoulder_pitch", "shoulder_roll", "shoulder_yaw", "elbow")
WRIST = ("wrist_roll", "wrist_pitch", "wrist_yaw")
NECK = ("neck_yaw", "neck_pitch")
FINGER_CLOSED_RAD = (-0.785, 0.785, 0.785, -0.785)
GRIP_CLOSE_THRESHOLD = 0.5


def bilateral(joints):
    return tuple(f"{side}_{joint}" for side in SIDES for joint in joints)


LOWER_JOINTS = bilateral(LEGS) + WAIST
ARM_JOINTS, WRIST_JOINTS = bilateral(ARM), bilateral(WRIST)
FINGER_JOINTS = tuple(
    f"{side}_gripper_{finger}_finger_{joint}_linkage"
    for side in SIDES
    for finger in SIDES
    for joint in ("base", "tip")
)
IK_JOINT_NAMES = ("root_height", *WAIST, *bilateral(ARM + WRIST))
POSTURE_NAMES = ("root_height", "waist_roll", "waist_pitch", "waist_yaw", *ARM_JOINTS, *WRIST_JOINTS)
IK_COMMAND_ORDER = [IK_JOINT_NAMES.index(name) for name in POSTURE_NAMES]

# AMO checkpoint calibration. Tuples are (rest angle [rad], Kp, Kd, torque limit [Nm]).
ACTUATORS = {
    "hip_pitch": (-0.1, 150, 2, 88),
    "hip_roll": (0, 150, 2, 139),
    "hip_yaw": (0, 150, 2, 88),
    "knee": (0.3, 300, 4, 139),
    "ankle_pitch": (-0.2, 80, 2, 50),
    "ankle_roll": (0, 20, 1, 50),
    "waist_yaw": (0, 400, 15, 88),
    "waist_roll": (0, 400, 15, 50),
    "waist_pitch": (0, 400, 15, 50),
    "shoulder_pitch": (0.5, 80, 2, 25),
    "shoulder_roll": (0, 80, 2, 25),
    "shoulder_yaw": (0.2, 40, 1, 25),
    "elbow": (0.3, 60, 1, 25),
    "wrist_roll": (0, 20, 1, 25),
    "wrist_pitch": (0, 20, 1, 25),
    "wrist_yaw": (0, 20, 1, 25),
}
NECK_TORQUE_NM = {False: 0.1, True: 0.3}
FINGER_ACTUATOR = (0, 30, 1, 10)


def actuator(name, gripper=False):
    if name in FINGER_JOINTS:
        return FINGER_ACTUATOR
    if name in NECK:
        return (0, 30, 1, NECK_TORQUE_NM[gripper])
    side, _, joint = name.partition("_")
    rest, kp, kd, limit = ACTUATORS[joint if side in SIDES else name]
    if name == "right_shoulder_yaw":
        rest = -rest
    return rest, kp, kd, limit


REST = np.array([NOMINAL_PELVIS_HEIGHT_M, *(actuator(name)[0] for name in IK_JOINT_NAMES[1:])])


@lru_cache(maxsize=1)
def task_frame_offsets():
    """Each IK task link is a fixed child of the corresponding simulator body."""
    tree = ElementTree.parse(IK_URDF)
    offsets = []
    for parent, child in zip(SIM_FRAME_PARENTS, FRAMES):
        joint = next(
            j
            for j in tree.findall("joint")
            if j.find("parent").get("link") == parent and j.find("child").get("link") == child
        )
        origin = joint.find("origin")
        xyz = np.fromstring(origin.get("xyz"), sep=" ")
        rpy = np.fromstring(origin.get("rpy"), sep=" ")
        offsets.append(np.r_[xyz, Rotation.from_euler("xyz", rpy).as_quat()])
    return np.stack(offsets)
