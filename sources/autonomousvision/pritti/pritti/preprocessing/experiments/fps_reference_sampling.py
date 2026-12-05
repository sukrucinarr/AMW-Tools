import os
import numpy as np
from typing import List
from pathlib import Path
from omegaconf import DictConfig

KITTI360_DATASET = Path(os.getenv("KITTI360_DATASET"))
POSES_PATH = KITTI360_DATASET / "data_poses/poses_5_15_5.txt"


def run_fps_reference_sampling(cfg: DictConfig):
    num_samples = cfg.reference_sampling.num_samples
    semantic_cache_path = cfg.cache.semantic_cache_path
    output_path = Path(semantic_cache_path) / f"reference_batch_fps_{num_samples}.txt"

    # Load all training samples
    train_positions = []
    train_entries = []

    with open(POSES_PATH, "r") as f:
        for line in f:
            parts = line.strip().split()
            if parts[3] != "train":
                continue

            matrix_flat = list(map(float, parts[4:]))
            matrix = np.array(matrix_flat).reshape(3, 4)
            position = matrix[:3, 3]  # Use x, y, z position
            train_positions.append(position)
            train_entries.append((parts[0], parts[1], parts[2], matrix))

    train_positions = np.array(train_positions)
    print(f"Total training samples found: {len(train_positions)}")

    # Farthest Point Sampling (FPS)
    def farthest_point_sampling(points: np.ndarray, M: int) -> List[int]:
        selected_indices = []
        distances = np.full(len(points), np.inf)

        # Start with a random index
        selected_indices.append(np.random.randint(len(points)))

        for _ in range(1, M):
            last_selected = points[selected_indices[-1]]
            for i, p in enumerate(points):
                d = np.linalg.norm(p - last_selected)
                if d < distances[i]:
                    distances[i] = d
            selected_indices.append(np.argmax(distances))

        return selected_indices

    selected_indices = farthest_point_sampling(train_positions, num_samples)
    reference_samples = [train_entries[i] for i in selected_indices]

    print(f"Selected {len(reference_samples)} diverse reference samples.")

    # Save to output file
    with open(output_path, "w") as f_out:
        for idx, (sequence_idx, sequence_name, frame_id, matrix) in enumerate(reference_samples):
            matrix_str = " ".join(map(str, matrix.flatten()))
            f_out.write(f"{idx} {sequence_name} {frame_id} reference {matrix_str}\n")

    print(f"Reference batch saved to {output_path}")

    return None
