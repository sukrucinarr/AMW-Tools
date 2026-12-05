"""CausalGrade builds one edge judgment matrix and reuses it across graphs."""

from dataclasses import dataclass
import os

import numpy as np

from ._graph import score_candidates

__all__ = ["judge_edges", "score_candidates"]


@dataclass(frozen=True)
class _EvidenceSpec:
    n_samples: int
    n_variables: int

    @property
    def names(self):
        return [f"X{i + 1}" for i in range(self.n_variables)]

    @property
    def mask(self):
        return ~np.eye(self.n_variables, dtype=bool)

    @property
    def edges(self):
        return [(i, j) for i in range(self.n_variables) for j in range(self.n_variables) if i != j]

    def rng(self, case, stage, *keys):
        return np.random.default_rng(np.random.SeedSequence([2026101403, case, stage, *keys]))


def judge_edges(data, *, checkpoint):
    """Build Q from an (N, D) observation matrix and a local CDFM checkpoint.

    Observation columns must be finite, numeric, and nonconstant. Inference
    requires CUDA, the inference dependencies, and TYPESAFE_API_KEY.
    """
    x = np.asarray(data, dtype=np.float64)
    if x.ndim != 2 or x.shape[0] < 5 or x.shape[1] < 3:
        raise ValueError("Expected an (N, D) matrix with at least five rows and three columns")
    if not np.isfinite(x).all() or np.any(np.all(x == x[0], axis=0)):
        raise ValueError("Expected finite, nonconstant observation columns")

    key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set TYPESAFE_API_KEY in the process environment")

    from ._cdfm import predict_probabilities
    from ._jev import build_batches, request_judgments
    from ._statistics import build_report

    spec = _EvidenceSpec(*x.shape)
    p = predict_probabilities(x, checkpoint)
    report, _, _ = build_report(x, 1, spec)
    batches = build_batches(report, p, spec)
    return request_judgments(batches, spec, key)
