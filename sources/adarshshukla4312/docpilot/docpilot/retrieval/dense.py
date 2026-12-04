"""Dense Vector Index backed by FAISS IndexFlatIP and Parallel Chunk Catalog.

Implements exact Cosine Similarity search over L2-normalized 384-dimensional BGE embeddings,
synchronized 1:1 with an on-disk JSONL catalog, and metadata filtering with k * 10 over-fetching.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path
from typing import Any, Optional, Union

import faiss
import numpy as np

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk, get_embedding_text
from docpilot.retrieval.embedder import Embedder

logger = logging.getLogger("docpilot.retrieval.dense")


class DenseIndex:
    """Manages FAISS IndexFlatIP(384) vector index and parallel chunks.jsonl catalog."""

    def __init__(
        self,
        index: Optional[faiss.IndexFlatIP] = None,
        chunks: Optional[list[Any]] = None,
        dim: int = settings.EMBEDDING_DIMENSION,
    ) -> None:
        """Initializes DenseIndex with an optional pre-existing FAISS index and Chunk list."""
        self.dim = dim
        self.index: faiss.IndexFlatIP = index if index is not None else faiss.IndexFlatIP(self.dim)
        self.chunks: list[Any] = list(chunks) if chunks is not None else []

    def add(self, vectors: np.ndarray, chunks: list[Any]) -> None:
        """Adds pre-computed normalized vectors and chunks to the index.

        Args:
            vectors: Float32 NumPy array of shape (N, dim).
            chunks: List of Chunk objects or dicts matching vectors row-for-row.
        """
        vecs = vectors.astype(np.float32)
        if vecs.ndim == 1:
            vecs = vecs.reshape(1, -1)
        faiss.normalize_L2(vecs)
        self.index.add(vecs)
        for c in chunks:
            if isinstance(c, Chunk):
                self.chunks.append(c)
            elif isinstance(c, dict):
                cid = c.get("chunk_id", f"C_{len(self.chunks)}")
                text = c.get("text", "")
                ticker = c.get("ticker", "")
                company = c.get("company", ticker)
                fy = c.get("fiscal_year", 2024)
                item = c.get("item", "7")
                title = c.get("section_title", "MD&A")
                url = c.get("source_url", "")
                page = c.get("page", None)
                self.chunks.append(
                    Chunk(
                        chunk_id=cid,
                        text=text,
                        ticker=ticker,
                        company=company,
                        fiscal_year=int(fy),
                        item=str(item),
                        section_title=title,
                        source_url=url,
                        page=page,
                    )
                )
            else:
                self.chunks.append(c)

    @classmethod
    def build(cls, chunks: list[Chunk], embedder: Embedder) -> DenseIndex:
        """Encodes chunks with section context headers and builds a FAISS IndexFlatIP.

        Args:
            chunks: List of Chunk objects to index.
            embedder: Embedder instance to compute embeddings.

        Returns:
            DenseIndex instance populated with vectors and chunk records.
        """
        if not chunks:
            return cls(chunks=[])

        logger.info("Encoding %d chunks with BGE embedder...", len(chunks))
        vectors = embedder.embed_documents(chunks, show_progress_bar=len(chunks) > 100)

        dim = vectors.shape[1]
        index = faiss.IndexFlatIP(dim)
        index.add(vectors)

        logger.info("Built FAISS IndexFlatIP with %d vectors (dimension=%d).", index.ntotal, dim)
        return cls(index=index, chunks=chunks, dim=dim)

    def search(
        self,
        query: Union[str, np.ndarray],
        k: int = 50,
        top_k: Optional[int] = None,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
        embedder: Optional[Embedder] = None,
    ) -> list[Any]:
        """Executes metadata-filtered similarity search with k * 10 over-fetching.

        Args:
            query: Query string or pre-computed (1, 384) query vector.
            k: Maximum number of matching chunks to return.
            top_k: Alias for k.
            ticker: Optional ticker symbol to restrict results to.
            fiscal_year: Optional fiscal year to restrict results to.
            embedder: Embedder instance (required if query is str and none initialized).

        Returns:
            List of Hit objects sorted descending by inner product similarity.
        """
        from docpilot.retrieval.retriever import Hit

        limit = top_k if top_k is not None else k
        if self.index.ntotal == 0 or len(self.chunks) == 0 or limit <= 0:
            return []

        # Obtain query vector
        if isinstance(query, str):
            if not query.strip():
                return []
            if embedder is None:
                embedder = Embedder()
            query_vec = embedder.embed_query(query)
        else:
            query_vec = np.array(query, dtype=np.float32)
            if query_vec.ndim == 1:
                query_vec = query_vec.reshape(1, -1)
            faiss.normalize_L2(query_vec)

        has_filter = (ticker is not None) or (fiscal_year is not None)
        fetch_k = min(self.index.ntotal, max(limit * 10, 50)) if has_filter else min(self.index.ntotal, limit)

        distances, indices = self.index.search(query_vec, fetch_k)
        distances_row = distances[0]
        indices_row = indices[0]

        results: list[Hit] = []
        for dist, idx in zip(distances_row, indices_row):
            if idx < 0 or idx >= len(self.chunks):
                continue

            chunk = self.chunks[idx]

            c_ticker = getattr(chunk, "ticker", "") or (chunk.get("ticker", "") if isinstance(chunk, dict) else "")
            c_fy = getattr(chunk, "fiscal_year", 0) or (chunk.get("fiscal_year", 0) if isinstance(chunk, dict) else 0)

            # Apply metadata filters
            if ticker and str(c_ticker).upper() != str(ticker).upper():
                continue
            if fiscal_year and int(c_fy) != int(fiscal_year):
                continue

            results.append(Hit(chunk=chunk, score=float(dist), retrievers=["dense"]))
            if len(results) == limit:
                break

        return results

    def save(self, index_dir: Path | str) -> None:
        """Serializes faiss.index and chunks.jsonl to target directory.

        Args:
            index_dir: Target directory path (e.g. data/index/).
        """
        out_dir = Path(index_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        faiss_path = out_dir / "faiss.index"
        chunks_path = out_dir / "chunks.jsonl"

        faiss.write_index(self.index, str(faiss_path))
        with open(chunks_path, "w", encoding="utf-8") as f:
            for chk in self.chunks:
                if isinstance(chk, Chunk):
                    f.write(json.dumps(dataclasses.asdict(chk)) + "\n")
                elif isinstance(chk, dict):
                    f.write(json.dumps(chk) + "\n")
                else:
                    f.write(json.dumps({"chunk_id": str(chk), "text": str(chk)}) + "\n")

        logger.info("Saved %d vectors to %s and catalog to %s", self.index.ntotal, faiss_path, chunks_path)

    @classmethod
    def load(cls, index_dir: Path | str) -> DenseIndex:
        """Loads faiss.index and chunks.jsonl from directory.

        Args:
            index_dir: Directory containing faiss.index and chunks.jsonl, or path to faiss.index.

        Returns:
            DenseIndex instance.
        """
        in_dir = Path(index_dir)
        if in_dir.is_file():
            faiss_path = in_dir
            chunks_path = in_dir.parent / "chunks.jsonl"
        else:
            faiss_path = in_dir / "faiss.index"
            chunks_path = in_dir / "chunks.jsonl"

        if not faiss_path.exists():
            raise FileNotFoundError(f"Missing FAISS index at {faiss_path}")
        if not chunks_path.exists():
            raise FileNotFoundError(f"Missing chunk catalog at {chunks_path}")

        index = faiss.read_index(str(faiss_path))

        chunks: list[Chunk] = []
        with open(chunks_path, "r", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str:
                    data = json.loads(line_str)
                    chunks.append(Chunk(**data))

        if index.ntotal != len(chunks):
            raise ValueError(
                f"FAISS index vector count ({index.ntotal}) does not match catalog chunk count ({len(chunks)})"
            )

        return cls(index=index, chunks=chunks, dim=index.d)
