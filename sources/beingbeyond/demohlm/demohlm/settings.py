"""Rates, command layout and rollout settings shared by synthesis and evaluation."""

import json
from enum import IntEnum
from pathlib import Path

DEMONSTRATIONS = Path(__file__).parent / "demonstrations"
BUNDLED_REFERENCES = json.loads((DEMONSTRATIONS / "manifest.json").read_text())
PHYSICS_HZ = 500
CONTROLLER_HZ = 50
POLICY_HZ = 10
PHYSICS_DT = 1 / PHYSICS_HZ
CONTROLLER_DT = 1 / CONTROLLER_HZ
POLICY_DT = 1 / POLICY_HZ


# Equation (1), followed by the two arms, two wrists and optional grippers.
class Command(IntEnum):
    VX = 0
    VY = 1
    YAW_RATE = 2
    HEIGHT = 3
    ROLL = 4
    PITCH = 5
    YAW = 6


BASE_COMMAND_SIZE = len(Command)
UPPER_JOINT_COUNT = 14
UPPER_COMMANDS = slice(BASE_COMMAND_SIZE, BASE_COMMAND_SIZE + UPPER_JOINT_COUNT)
GRIPPER_COMMANDS = slice(UPPER_COMMANDS.stop, None)
VELOCITY_COMMANDS = slice(Command.VX, Command.HEIGHT)
POSTURE_COMMANDS = slice(Command.HEIGHT, UPPER_COMMANDS.stop)
AMO_COMMAND_ORDER = (
    Command.VX,
    Command.YAW_RATE,
    Command.VY,
    Command.HEIGHT,
    Command.YAW,
    Command.PITCH,
    Command.ROLL,
)
POLICY_COMMAND_ORDER = tuple(AMO_COMMAND_ORDER.index(i) for i in Command)
AMO_PLANAR_VELOCITY = [AMO_COMMAND_ORDER.index(axis) for axis in (Command.VX, Command.VY)]
AMO_TURN = AMO_COMMAND_ORDER.index(Command.YAW_RATE)
AMO_HEIGHT = AMO_COMMAND_ORDER.index(Command.HEIGHT)
AMO_ORIENTATION = slice(AMO_COMMAND_ORDER.index(Command.YAW), len(AMO_COMMAND_ORDER))

NOMINAL_PELVIS_HEIGHT_M = 0.75
FALL_HEIGHT_M = 0.35
SYNTHESIS_HORIZON = 240
EVALUATION_HORIZON = 150
EVALUATION_TRIALS = 5000
EVALUATION_SEEDS = (201, 202, 203)
TRAINING_SEED = 7
TRAINING_UPDATES = 1000
