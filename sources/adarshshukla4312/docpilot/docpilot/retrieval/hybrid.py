"""Reciprocal Rank Fusion (RRF) for Hybrid Retrieval in DocPilot.

Fuses ranked candidate lists from dense vector search (FAISS IndexFlatIP) and
lexical search (handwritten BM25) into a scale-invariant, consensus-boosted
candidate pool with retriever provenance tracking.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:
    from docpilot.retrieval.retriever import Hit

logger = logging.getLogger("docpilot.retrieval.hybrid")


def reciprocal_rank_fusion(
    dense_hits: list[Any],
    bm25_hits: list[Any],
    k_rrf: int = 60,
    top_n: Optional[int] = None,
    top_k: Optional[int] = None,
    k: Optional[int] = None,
) -> list[Any]:
    """Combines dense and BM25 hits using Reciprocal Rank Fusion with 1-based ranks.

    Mathematical Formulation:
        For document d in corpus D retrieved across systems m in {dense, bm25}:
            RRF(d) = sum_{m in {dense, bm25}} 1 / (k_rrf + rank_m(d))
        where rank_m(d) in {1, 2, ...} is the 1-based rank in retriever m.

    Why RRF is Chosen Over Linear Score Combination:
        1. Incompatible Scales & Distributions: FAISS inner-product scores over
           L2-normalized vectors lie in [-1, 1], whereas Okapi BM25 scores are unbounded
           positive reals [0, inf) scaling with document length and term frequency.
        2. Calibration Instability: Min-Max normalization ((s - min) / (max - min)) is
           highly sensitive to outlier chunks; a single high-frequency table cell can
           compress all other BM25 scores toward zero.
        3. Parameter-Free Rank Invariance: RRF operates purely on ordinal ranks, making
           it completely scale-invariant and robust to domain shift without needing
           per-dataset linear weight tuning. As established by Cormack et al. (SIGIR 2009),
           k=60 consistently outperforms tuned linear combinations.
        4. Consensus Principle: A document retrieved by both systems (e.g. rank 2 in dense
           and rank 3 in BM25: 1/62 + 1/63 ~ 0.032) receives a massive consensus boost
           over a document found by only one retriever (e.g. rank 1 in dense only: 1/61 ~ 0.016).

    Args:
        dense_hits: List of candidate Hit objects or dicts from dense vector search.
        bm25_hits: List of candidate Hit objects or dicts from BM25 lexical search.
        k_rrf: Smoothing constant to attenuate rank penalties (default: 60).
        top_n: Maximum number of merged candidates to return (default: 30).
        top_k: Alias for top_n.
        k: Optional smoothing constant override matching test_f26.

    Returns:
        List of fused Hit objects sorted strictly descending by RRF score,
        with provenance tracking (e.g. ['dense', 'bm25']).
    """
    from docpilot.retrieval.retriever import Hit

    smoothing_k = k if k is not None else k_rrf
    limit = top_n if top_n is not None else (top_k if top_k is not None else 30)

    if smoothing_k <= 0:
        raise ValueError(f"k_rrf must be positive, got {smoothing_k}")
    if limit <= 0:
        return []

    scores: dict[str, float] = {}
    chunks_map: dict[str, Any] = {}
    retrievers_map: dict[str, list[str]] = {}

    def _extract_chunk_and_id(hit: Any) -> tuple[str, Any]:
        if hasattr(hit, "chunk"):
            chunk = hit.chunk
            cid = getattr(chunk, "chunk_id", str(chunk))
            return str(cid), chunk
        elif isinstance(hit, dict):
            cid = hit.get("chunk_id", str(hit))
            return str(cid), hit
        elif isinstance(hit, tuple) and len(hit) == 2:
            item = hit[0]
            cid = getattr(item, "chunk_id", str(item))
            return str(cid), item
        else:
            cid = getattr(hit, "chunk_id", str(hit))
            return str(cid), hit

    # 1. Process dense hits
    for enum_rank, hit in enumerate(dense_hits, start=1):
        rank = hit.get("rank") if isinstance(hit, dict) and "rank" in hit else enum_rank
        if rank is None:
            continue
        cid, chunk = _extract_chunk_and_id(hit)
        scores[cid] = scores.get(cid, 0.0) + (1.0 / (smoothing_k + rank))
        chunks_map[cid] = chunk
        sources = retrievers_map.setdefault(cid, [])
        if "dense" not in sources:
            sources.append("dense")

    # 2. Process BM25 hits
    for enum_rank, hit in enumerate(bm25_hits, start=1):
        rank = hit.get("rank") if isinstance(hit, dict) and "rank" in hit else enum_rank
        if rank is None:
            continue
        cid, chunk = _extract_chunk_and_id(hit)
        scores[cid] = scores.get(cid, 0.0) + (1.0 / (smoothing_k + rank))
        if cid not in chunks_map:
            chunks_map[cid] = chunk
        sources = retrievers_map.setdefault(cid, [])
        if "bm25" not in sources:
            sources.append("bm25")

    # 3. Construct fused Hit instances
    fused_hits: list[Hit] = []
    for cid, rrf_score in scores.items():
        chunk = chunks_map[cid]
        sources = retrievers_map[cid]
        fused_hits.append(Hit(chunk=chunk, score=rrf_score, retrievers=sources))

    # 4. Sort strictly descending by RRF score
    fused_hits.sort(key=lambda h: h.score, reverse=True)

    return fused_hits[:limit]
