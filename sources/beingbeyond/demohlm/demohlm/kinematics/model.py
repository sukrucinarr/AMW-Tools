"""G1 head and hand kinematics in the horizontal ground frame."""

from itertools import product

import pinocchio as pin

from ..robot import IK_URDF, LEGS, SIDES


def robot_model():
    robot = pin.RobotWrapper.BuildFromURDF(str(IK_URDF), [str(IK_URDF.parent)], pin.JointModelPZ())
    robot = robot.buildReducedRobot([f"{side}_{joint}_joint" for side in SIDES for joint in LEGS])
    geometry = robot.collision_model
    arms = [
        f"{side}_{link}_0" for side in SIDES for link in ("shoulder_yaw_link", "elbow_link", "rubber_hand")
    ]
    for trunk, arm in product(("pelvis_contour_link_0", "torso_link_0", "head_link_0"), arms):
        geometry.addCollisionPair(
            pin.CollisionPair(geometry.getGeometryId(trunk), geometry.getGeometryId(arm))
        )
    return robot
