"""Validation and agreement scoring for aligned adjacency matrices."""

import networkx as nx
import numpy as np


def validate_probabilities(probabilities, dimension):
    p = np.asarray(probabilities, dtype=np.float64)
    if p.shape != (dimension, dimension):
        raise ValueError(f"Expected a {dimension} by {dimension} probability matrix")
    off_diagonal = p[~np.eye(dimension, dtype=bool)]
    if not np.isfinite(off_diagonal).all() or np.any((off_diagonal < 0) | (off_diagonal > 1)):
        raise ValueError("Expected finite directed-edge probabilities in [0, 1]")
    return p


def score_candidates(candidates, Q):
    """Score (M, D, D) binary DAGs in input order using a shared (D, D) Q.

    Entry [i, j] represents i -> j in data column order. Higher is better.
    The diagonal of Q is ignored.
    """
    a = np.asarray(candidates)
    if a.ndim != 3 or len(a) == 0 or a.shape[1] < 2 or a.shape[1] != a.shape[2]:
        raise ValueError("Expected at least one square adjacency matrix in an (M, D, D) array")
    if not np.isin(a, (0, 1)).all() or np.diagonal(a, axis1=1, axis2=2).any():
        raise ValueError("Expected zero-diagonal binary adjacency matrices")
    a = a.astype(np.int8, copy=False)
    for candidate in a:
        graph = nx.from_numpy_array(candidate, create_using=nx.DiGraph)
        if not nx.is_directed_acyclic_graph(graph):
            raise ValueError("Expected acyclic candidate graphs")

    dimension = a.shape[1]
    mask = ~np.eye(dimension, dtype=bool)
    edge_probabilities = validate_probabilities(Q, dimension)[mask]
    edges = a[:, mask]
    return (edges * edge_probabilities + (1 - edges) * (1 - edge_probabilities)).sum(axis=1)
