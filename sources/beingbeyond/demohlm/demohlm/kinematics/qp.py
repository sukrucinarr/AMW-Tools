"""One full-mesh, double-precision IK workspace per worker process."""

import numpy as np
import pink
import pinocchio as pin
from pink.barriers import SelfCollisionBarrier
from pink.solve_ik import build_ik
from pink.tasks import FrameTask, PostureTask
from qpsolvers import Problem, solve_problem

from ..robot import FRAMES, REST
from ..settings import POLICY_DT
from .model import robot_model
from .parameters import IK


class DifferentialIK:
    def __init__(self, gripper, iterations=1):
        robot = robot_model()
        geometry = robot.collision_model
        self.config = pink.Configuration(
            robot.model,
            robot.data,
            REST,
            collision_model=geometry,
            collision_data=pin.GeometryData(geometry),
        )
        self.frames = [FrameTask(FRAMES[0], IK.head_position_cost, IK.head_rotation_cost)] + [
            FrameTask(
                name, IK.hand_position_cost, IK.gripper_rotation_cost if gripper else IK.palm_rotation_cost
            )
            for name in FRAMES[1:]
        ]
        self.posture = PostureTask(cost=IK.posture_cost)
        self.tasks = [*self.frames, self.posture]
        self.pair_count = len(geometry.collisionPairs)
        self.iterations = iterations

    def linearize(self, q):
        self.config.update(q)
        # Pink caches the barrier Jacobian. Each linearization needs its own cache.
        barrier = SelfCollisionBarrier(
            self.pair_count,
            gain=IK.barrier_gain,
            safe_displacement_gain=IK.safe_displacement_gain,
            d_min=IK.clearance_m,
        )
        return build_ik(self.config, self.tasks, POLICY_DT, barriers=[barrier])

    def solve(self, joints, targets):
        # Simulator quaternions arrive in float32. Restore unit rotations before the SE(3) log.
        targets = np.array(targets, dtype=np.float64, copy=True)
        rotations = targets[..., 3:]
        rotations /= np.linalg.norm(rotations, axis=-1, keepdims=True)
        output = joints.copy()
        for row, (start, poses) in enumerate(zip(joints, targets)):
            self.posture.set_target(start)
            for task, pose in zip(self.frames, poses):
                task.set_target(pin.XYZQUATToSE3(pose))
            q = start
            original = problem = self.linearize(start)
            for iteration in range(self.iterations):
                if iteration:
                    current = self.linearize(q)
                    # Limit the total displacement to the original control step.
                    remaining = original.h - original.G @ (q - start)
                    problem = Problem(
                        current.P,
                        current.q,
                        np.vstack((current.G, original.G)),
                        np.r_[current.h, remaining],
                    )
                solution = solve_problem(problem, solver="quadprog")
                if not solution.found:
                    break
                q = pin.integrate(self.config.model, q, solution.x)
            output[row] = q
        return output


def initialize_worker(gripper, iterations=1):
    global workspace
    workspace = DifferentialIK(gripper, iterations)


def solve_chunk(joints, targets):
    return workspace.solve(joints, targets)
