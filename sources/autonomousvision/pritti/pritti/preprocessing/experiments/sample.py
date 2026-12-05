from dataclasses import dataclass
from typing import List
from pathlib import Path

import numpy as np
import numpy.typing as npt

from kitti360scripts.helpers.annotation import KITTI360Bbox3D_fixed


@dataclass
class Sample:

    sequence_name: str
    split: str
    frame_idx: int
    frame_id: int
    num_frame_ids: int
    objects: List[KITTI360Bbox3D_fixed]
    transform_imu_to_world: npt.NDArray[np.float64]

    def get_sample_path(self) -> Path:
        return Path(self.sequence_name) / self.split / str(self.frame_id)
