"""Obtain directed-edge probabilities from the pinned upstream checkpoint."""

import hashlib
from pathlib import Path

import numpy as np

from ._graph import validate_probabilities

CHECKPOINT_HASHES = {
    "config.json": "4787703699634465ddcb286c446c927a78be0502bb1eba3f68d1546258e2befd",
    "model.safetensors": "937047358da5368af6e38b99beac1d8b3b789afb8c9c4c857767eb67e07eb760",
}


def predict_probabilities(data, checkpoint):
    import torch
    from cdfm import CDFM

    if not torch.cuda.is_available():
        raise RuntimeError("CausalGrade inference requires a CUDA-enabled PyTorch runtime")

    checkpoint = Path(checkpoint).expanduser().resolve()
    for filename, expected in CHECKPOINT_HASHES.items():
        with (checkpoint / filename).open("rb") as model_file:
            actual = hashlib.file_digest(model_file, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"CDFM checkpoint hash mismatch for {filename}")

    model = CDFM.from_pretrained(str(checkpoint), device="cuda:0")
    result = model.predict(data, threshold=0.5, standardize=True)
    p = validate_probabilities(result.probabilities, data.shape[1]).copy()
    np.fill_diagonal(p, 0)
    return p
