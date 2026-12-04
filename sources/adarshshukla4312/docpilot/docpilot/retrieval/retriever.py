"""Unified Retriever Facade for DocPilot.

Provides a unified retrieval entrypoint coordinating dense FAISS search, handwritten
BM25 lexical search, reciprocal rank fusion, and neural cross-encoder re-ranking
with per-stage millisecond latency telemetry.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import time
from typing import Any, Optional

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk
from docpilot.retrieval.bm25 import BM25Index
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.hybrid import reciprocal_rank_fusion
from docpilot.retrieval.rerank import CrossEncoderReranker

logger = logging.getLogger("docpilot.retrieval.retriever")


@dataclass
class Hit:
    """Represents a retrieved document chunk with relevance score and provenance.

    Attributes:
        chunk: The underlying Chunk dataclass instance.
        score: Relevance score (RRF score, cross-encoder logit, or cosine similarity).
        retrievers: List of retriever names that identified this chunk (e.g. ['dense', 'bm25']).
    """

    chunk: Chunk
    score: float
    retrievers: list[str]

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            if key == 0:
                return self.chunk
            elif key == 1:
                return self.score
            raise IndexError("Hit index out of range (0=chunk, 1=score)")
        if key == "score":
            return self.score
        if key == "retrievers":
            return self.retrievers
        if key == "chunk":
            return self.chunk
        if hasattr(self.chunk, key):
            return getattr(self.chunk, key)
        if isinstance(self.chunk, dict) and key in self.chunk:
            return self.chunk[key]
        if hasattr(self, key):
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        return iter((self.chunk, self.score))

    def __contains__(self, key: str) -> bool:
        return (
            key in ("score", "retrievers", "chunk")
            or hasattr(self.chunk, key)
            or (isinstance(self.chunk, dict) and key in self.chunk)
        )

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except (KeyError, IndexError):
            return default


class Retriever:
    """Unified retrieval interface coordinating dense, BM25, RRF, and re-ranking."""

    def __init__(
        self,
        dense_index: Optional[DenseIndex] = None,
        bm25_index: Optional[BM25Index] = None,
        reranker: Optional[CrossEncoderReranker] = None,
        embedder: Optional[Embedder] = None,
        index_dir: Optional[Path | str] = None,
        auto_load: bool = True,
    ) -> None:
        """Initializes the Retriever facade.

        Supports explicit dependency injection (for unit tests with mock indices)
        or disk-based loading from index_dir.

        Args:
            dense_index: Optional pre-initialized DenseIndex.
            bm25_index: Optional pre-initialized BM25Index.
            reranker: Optional CrossEncoderReranker instance.
            embedder: Optional Embedder instance.
            index_dir: Target directory containing index files (default: settings.INDEX_DIR).
            auto_load: Whether to load index files from disk if not provided.
        """
        self.index_dir = Path(index_dir) if index_dir else settings.INDEX_DIR
        self.dense_index = dense_index
        self.bm25_index = bm25_index
        self.reranker = reranker
        self.embedder = embedder

        self.last_telemetry: dict[str, float] = {
            "dense_ms": 0.0,
            "bm25_ms": 0.0,
            "embed_ms": 0.0,
            "dense_search_ms": 0.0,
            "bm25_search_ms": 0.0,
            "rrf_ms": 0.0,
            "rerank_ms": 0.0,
            "total_ms": 0.0,
        }

        if auto_load and (self.dense_index is None or self.bm25_index is None):
            self.load()

    def load(self) -> None:
        """Loads index files and models from disk."""
        faiss_path = self.index_dir / "faiss.index"
        chunks_path = self.index_dir / "chunks.jsonl"
        bm25_path = self.index_dir / "bm25.pkl"

        if not (faiss_path.exists() and chunks_path.exists() and bm25_path.exists()):
            raise FileNotFoundError(
                f"Retrieval index files missing in {self.index_dir.resolve()}. "
                "Please run 'python scripts/build_index.py' to generate index files."
            )

        if self.embedder is None:
            self.embedder = Embedder()

        if self.dense_index is None:
            logger.info("Loading DenseIndex from %s...", self.index_dir)
            self.dense_index = DenseIndex.load(self.index_dir)

        if self.bm25_index is None:
            logger.info("Loading BM25Index from %s...", bm25_path)
            self.bm25_index = BM25Index.load(bm25_path)

        if self.reranker is None:
            self.reranker = CrossEncoderReranker()

    def search(
        self,
        query: str,
        k: int = settings.TOP_K_FINAL,
        mode: str = "hybrid",
        rerank: bool = True,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
    ) -> list[Hit]:
        """Executes a retrieval query across the SEC filing corpus.

        Args:
            query: User natural language search string.
            k: Number of final chunks to return (default: 5).
            mode: Search mode: 'hybrid', 'dense', or 'bm25'.
            rerank: Whether to apply cross-encoder neural re-ranking.
            ticker: Optional company ticker filter (e.g. 'NVDA').
            fiscal_year: Optional fiscal year filter (e.g. 2024).

        Returns:
            List of Hit objects sorted descending by relevance.

        Raises:
            ValueError: If mode is not one of ('hybrid', 'dense', 'bm25').
        """
        valid_modes = {"hybrid", "dense", "bm25"}
        if mode not in valid_modes:
            raise ValueError(f"Invalid mode '{mode}'. Must be one of: {sorted(valid_modes)}")

        if not query or not query.strip() or k <= 0:
            return []

        t_total_start = time.perf_counter()
        dense_ms = 0.0
        bm25_ms = 0.0
        embed_ms = 0.0
        dense_search_ms = 0.0
        bm25_search_ms = 0.0
        rrf_ms = 0.0
        rerank_ms = 0.0

        dense_hits: list[Hit] = []
        bm25_hits: list[Hit] = []

        # ----------------------------------------------------------------------
        # Stage 1: Candidate Generation
        # ----------------------------------------------------------------------
        if mode in ("hybrid", "dense"):
            t_d0 = time.perf_counter()
            if self.dense_index is not None:
                if self.embedder is None:
                    self.embedder = Embedder()

                t_e0 = time.perf_counter()
                query_vec = self.embedder.embed_query(query)
                embed_ms = (time.perf_counter() - t_e0) * 1000.0

                t_s0 = time.perf_counter()
                dense_k = settings.TOP_K_RETRIEVAL if mode == "hybrid" else (settings.TOP_K_RERANK if rerank else k)
                dense_hits = self.dense_index.search(
                    query_vec,
                    k=dense_k,
                    ticker=ticker,
                    fiscal_year=fiscal_year,
                    embedder=self.embedder,
                )
                dense_search_ms = (time.perf_counter() - t_s0) * 1000.0
            dense_ms = (time.perf_counter() - t_d0) * 1000.0

        if mode in ("hybrid", "bm25"):
            t_b0 = time.perf_counter()
            if self.bm25_index is not None:
                bm25_k = settings.TOP_K_RETRIEVAL if mode == "hybrid" else (settings.TOP_K_RERANK if rerank else k)
                catalog = self.dense_index.chunks if self.dense_index else None
                raw_bm25 = self.bm25_index.search(
                    query,
                    k=bm25_k,
                    ticker=ticker,
                    fiscal_year=fiscal_year,
                    chunks_catalog=catalog,
                )

                chunk_map: dict[str, Chunk] = {}
                if catalog:
                    for c in catalog:
                        chunk_map[c.chunk_id] = c

                for cid, score in raw_bm25:
                    if cid in chunk_map:
                        chk = chunk_map[cid]
                    elif cid.isdigit() and catalog and int(cid) < len(catalog):
                        chk = catalog[int(cid)]
                    else:
                        chk = Chunk(
                            chunk_id=cid,
                            text="",
                            ticker=ticker or "",
                            company=ticker or "",
                            fiscal_year=fiscal_year or 2024,
                            item="7",
                            section_title="Unknown",
                            source_url="",
                        )
                    bm25_hits.append(Hit(chunk=chk, score=score, retrievers=["bm25"]))

            bm25_ms = (time.perf_counter() - t_b0) * 1000.0
            bm25_search_ms = bm25_ms

        # ----------------------------------------------------------------------
        # Stage 2: Fusion or Candidate Selection
        # ----------------------------------------------------------------------
        if mode == "hybrid":
            t_r0 = time.perf_counter()
            candidates = reciprocal_rank_fusion(
                dense_hits,
                bm25_hits,
                k_rrf=settings.RRF_K,
                top_n=settings.TOP_K_RERANK,
            )
            rrf_ms = (time.perf_counter() - t_r0) * 1000.0
        elif mode == "dense":
            candidates = dense_hits
        else:  # mode == "bm25"
            candidates = bm25_hits

        # ----------------------------------------------------------------------
        # Stage 3: Neural Re-ranking
        # ----------------------------------------------------------------------
        if rerank and candidates:
            if self.reranker is None:
                self.reranker = CrossEncoderReranker()
            t_rk0 = time.perf_counter()
            final_hits = self.reranker.rerank(query, candidates, top_k=k)
            rerank_ms = (time.perf_counter() - t_rk0) * 1000.0
        else:
            final_hits = candidates[:k]

        total_ms = (time.perf_counter() - t_total_start) * 1000.0

        self.last_telemetry = {
            "dense_ms": round(dense_ms, 2),
            "bm25_ms": round(bm25_ms, 2),
            "embed_ms": round(embed_ms, 2),
            "dense_search_ms": round(dense_search_ms, 2),
            "bm25_search_ms": round(bm25_search_ms, 2),
            "rrf_ms": round(rrf_ms, 2),
            "rerank_ms": round(rerank_ms, 2),
            "total_ms": round(total_ms, 2),
        }

        return final_hits
