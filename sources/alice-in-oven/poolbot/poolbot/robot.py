"""Unitree G1 joint layout, PD gains and the nominal standing pose."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data'
ASSET = Path(__file__).resolve().parents[1] / 'assets' / 'g1_29dof_forearm_cue.usd'

POLICY_JOINTS = (
    'left_hip_pitch_joint', 'right_hip_pitch_joint', 'waist_yaw_joint',
    'left_hip_roll_joint', 'right_hip_roll_joint', 'waist_roll_joint',
    'left_hip_yaw_joint', 'right_hip_yaw_joint', 'waist_pitch_joint',
    'left_knee_joint', 'right_knee_joint', 'left_shoulder_pitch_joint',
    'right_shoulder_pitch_joint', 'left_ankle_pitch_joint', 'right_ankle_pitch_joint',
    'left_shoulder_roll_joint', 'right_shoulder_roll_joint', 'left_ankle_roll_joint',
    'right_ankle_roll_joint', 'left_shoulder_yaw_joint', 'right_shoulder_yaw_joint',
    'left_elbow_joint', 'right_elbow_joint', 'left_wrist_roll_joint',
    'right_wrist_roll_joint', 'left_wrist_pitch_joint', 'right_wrist_pitch_joint',
    'left_wrist_yaw_joint', 'right_wrist_yaw_joint',
)
HAND_JOINTS = (
    'left_hand_index_0_joint', 'left_hand_middle_0_joint', 'left_hand_thumb_0_joint',
    'right_hand_index_0_joint', 'right_hand_middle_0_joint', 'right_hand_thumb_0_joint',
    'left_hand_index_1_joint', 'left_hand_middle_1_joint', 'left_hand_thumb_1_joint',
    'right_hand_index_1_joint', 'right_hand_middle_1_joint', 'right_hand_thumb_1_joint',
    'left_hand_thumb_2_joint', 'right_hand_thumb_2_joint',
)
ALL_JOINTS = POLICY_JOINTS + HAND_JOINTS
# Legs and waist, as indices into POLICY_JOINTS: the joints the walker drives.
WALKER_JOINTS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14, 17, 18)
FEET = ('left_ankle_roll_link', 'right_ankle_roll_link')
# Bodies allowed to touch the ground, and bodies whose contact ends an episode.
ALLOWED_SUPPORT = {'left_ankle_roll_link', 'right_ankle_roll_link', 'left_toe_link', 'right_toe_link'}
DANGER = ('pelvis', 'torso_link', 'left_knee_link', 'right_knee_link')


def hold_gains(name):
    """(stiffness, damping, armature) of the PD that holds a joint the policy does not drive."""
    if '_hand_' in name:
        return 40., 10., .001
    if any(k in name for k in ('_shoulder_', '_elbow_joint', '_wrist_')):
        return 40., 10., .01
    if '_ankle_' in name:
        return 20., 2., .01
    if '_hip_yaw_joint' in name or '_hip_roll_joint' in name:
        return 150., 5., .01
    if '_hip_pitch_joint' in name or '_knee_joint' in name or name.startswith('waist_'):
        return 200., 5., .01
    raise KeyError(name)


def group_gains(names, table):
    """Per-joint gains from a {substring: values} table, first matching key wins."""
    return {j: table[next(k for k in table if k in j)] for j in names}


def load_nominal():
    """Nominal pose: q_nom over POLICY_JOINTS, root position and quaternion (wxyz), cue mass (kg)."""
    nominal = json.loads((DATA / 'g1_nominal.json').read_text())
    if tuple(nominal['policy_joints']) != POLICY_JOINTS:
        raise ValueError('g1_nominal.json joint order differs from POLICY_JOINTS')
    return nominal
