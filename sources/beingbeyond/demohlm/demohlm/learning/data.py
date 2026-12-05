"""Unpadded successful episodes. Each action chunk stays inside one trajectory."""

import re
from pathlib import Path

import numpy as np
import torch

from .parameters import MINIMUM_HALF_RANGE, MINIMUM_STD


def episodes(source):
    source = Path(source)

    # Increasing seed and batch numbers keep earlier training subsets nested as new shards arrive.
    def shard_order(path):
        return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", str(path))]

    paths = sorted(source.rglob("batch-*.npz"), key=shard_order) if source.is_dir() else [source]
    for path in paths:
        with np.load(path) as batch:
            obs, act = torch.from_numpy(batch["obs"]), torch.from_numpy(batch["action"])
            start = 0
            for n in batch["lengths"]:
                yield obs[start : start + n], act[start : start + n]
                start += n


class Chunks:
    def __init__(self, trajectories, chunk):
        self.obs, self.action = [torch.cat(fields) for fields in zip(*trajectories)]
        self.ends = torch.tensor([len(obs) for obs, _ in trajectories]).cumsum(0)
        self.offsets = torch.arange(chunk)

    def __len__(self):
        return len(self.obs)

    def batch(self, starts):
        ends = self.ends[torch.searchsorted(self.ends, starts, right=True)][:, None]
        indices = starts[:, None] + self.offsets
        return self.obs[starts], self.action[torch.minimum(indices, ends - 1)], indices < ends


def stats(values, method):
    if method == "diffusion":
        lo, hi = values.amin(0), values.amax(0)
        return (hi + lo) / 2, ((hi - lo) / 2).clamp_min(MINIMUM_HALF_RANGE)
    return values.mean(0), values.std(0, unbiased=False).clamp_min(MINIMUM_STD)
