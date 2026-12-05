import os
import numpy as np
from pathlib import Path
from omegaconf import DictConfig

KITTI360_DATASET = Path(os.getenv("KITTI360_DATASET"))
POSES_PATH = KITTI360_DATASET / "data_poses/poses_5_15_5.txt"


def run_distance_reference_sampling(cfg: DictConfig):
    distance_threshold = cfg.reference_sampling.distance_threshold
    semantic_cache_path = cfg.cache.semantic_cache_path
    output_path = Path(semantic_cache_path) / f"reference_batch_distance_{int(distance_threshold)}m.txt"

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

    # Greedy distance-based sampling
    selected_indices = []
    used = np.zeros(len(train_positions), dtype=bool)

    for i in range(len(train_positions)):
        if used[i]:
            continue

        # Select current point
        selected_indices.append(i)

        # Mark all points within DISTANCE_THRESHOLD as used
        distances = np.linalg.norm(train_positions - train_positions[i], axis=1)
        close_indices = np.where(distances < distance_threshold)[0]
        used[close_indices] = True

    print(f"Selected {len(selected_indices)} samples with ≥{distance_threshold}m spacing.")

    # Save to output file
    reference_samples = [train_entries[i] for i in selected_indices]

    with open(output_path, "w") as f_out:
        for idx, (sequence_idx, sequence_name, frame_id, matrix) in enumerate(reference_samples):
            matrix_str = " ".join(map(str, matrix.flatten()))
            f_out.write(f"{idx} {sequence_name} {frame_id} reference {matrix_str}\n")

    print(f"Reference batch saved to {output_path}")

    return None
