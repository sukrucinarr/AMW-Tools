"""Parallel differential IK with independent warm starts for simulator environments."""

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import torch

from ..robot import IK_COMMAND_ORDER, REST
from .parameters import DEFAULT_WORKER_LIMIT
from .qp import DifferentialIK, initialize_worker, solve_chunk


def command_joints(q):
    """Map IK joint order to height, roll, pitch, yaw, both arms and both wrists."""
    return q[:, IK_COMMAND_ORDER]


class WholeBodyIK:
    def __init__(self, count, device, gripper=False, workers=None, iterations=1):
        self.device = device
        self.q = np.tile(REST, (count, 1))
        self.gripper = gripper
        self.iterations = iterations
        self.workers = min(count, workers or min(DEFAULT_WORKER_LIMIT, len(os.sched_getaffinity(0))))
        self.serial = None
        self.pool = None

    def reset(self):
        self.q[:] = REST

    def solve(self, indices, targets):
        """Advance one 10 Hz tick for the selected environments, preserving their order."""
        ids = indices.cpu().numpy()
        poses = targets.detach().cpu().numpy().astype(np.float64, copy=False)
        q = self.q[ids]
        if self.workers == 1 or len(ids) == 1:
            if self.serial is None:
                self.serial = DifferentialIK(self.gripper, self.iterations)
            result = self.serial.solve(q, poses)
        else:
            if self.pool is None:
                self.pool = ProcessPoolExecutor(
                    self.workers,
                    mp_context=multiprocessing.get_context("forkserver"),
                    initializer=initialize_worker,
                    initargs=(self.gripper, self.iterations),
                )
            chunks = min(self.workers, len(ids))
            result = np.concatenate(
                list(self.pool.map(solve_chunk, np.array_split(q, chunks), np.array_split(poses, chunks)))
            )
        self.q[ids] = result
        return torch.as_tensor(result, dtype=targets.dtype, device=self.device)

    def close(self):
        if self.pool is not None:
            self.pool.shutdown()
            self.pool = None
