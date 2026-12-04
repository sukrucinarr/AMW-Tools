"""Dense Embedding Model Wrapper for DocPilot.

Wraps BAAI/bge-small-en-v1.5 from sentence-transformers with query instruction
prefixing, context header prefixing for SEC 10-K passages, and L2 unit-normalization
for exact inner-product cosine similarity.
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Sequence, Union

import numpy as np
from sentence_transformers import SentenceTransformer

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk, get_embedding_text

logger = logging.getLogger("docpilot.retrieval.embedder")

# Canonical BGE instruction prefix required for asymmetric search queries
BGE_QUERY_PREFIX: str = settings.BGE_QUERY_PREFIX


class Embedder:
    """Wraps BGE embedding model with query prefixing and L2 normalization."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        batch_size: int = settings.EMBEDDING_BATCH_SIZE,
        device: str = "cpu",
    ) -> None:
        """Initializes the Embedder.

        Args:
            model_name: HuggingFace model identifier. Defaults to BAAI/bge-small-en-v1.5.
            batch_size: Batch size for document encoding (default: 64).
            device: Execution device ('cpu' or 'cuda'). Defaults to 'cpu'.
        """
        self.model_name: str = model_name or settings.EMBEDDING_MODEL_NAME
        self.batch_size: int = batch_size
        self.device: str = device
        self._model: Optional[SentenceTransformer] = None

    @property
    def model(self) -> SentenceTransformer:
        """Lazy-loaded SentenceTransformer instance to minimize import-time overhead."""
        if self._model is None:
            logger.info("Loading SentenceTransformer '%s' on %s...", self.model_name, self.device)
            try:
                self._model = SentenceTransformer(self.model_name, device=self.device, local_files_only=True)
            except Exception:
                self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    def embed_query(self, query: str) -> np.ndarray:
        """Encodes a single query string with BGE search instruction prefix.

        Args:
            query: User natural language search string.

        Returns:
            2D float32 NumPy array of shape (1, 384) with L2 unit norm.
        """
        if not query or not query.strip():
            return np.zeros((1, settings.EMBEDDING_DIMENSION), dtype=np.float32)

        prefixed_query = BGE_QUERY_PREFIX + query.strip()
        vec = self.model.encode(
            prefixed_query,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        ).astype(np.float32)

        if vec.ndim == 1:
            vec = vec.reshape(1, -1)
        return vec

    def embed_text(self, text: str, is_query: bool = False) -> np.ndarray:
        """Encodes a single text string, returning a 1D float32 normalized vector."""
        if is_query:
            vec = self.embed_query(text)
        else:
            vec = self.embed_documents([text])
        return vec.flatten()

    def encode_queries(self, queries: Union[str, Sequence[str]]) -> np.ndarray:
        """Encodes one or more queries with BGE instruction prefix.

        Args:
            queries: Single query string or list of query strings.

        Returns:
            2D float32 NumPy array of shape (N, 384) with L2 unit norm.
        """
        if isinstance(queries, str):
            return self.embed_query(queries)

        if not queries:
            return np.zeros((0, settings.EMBEDDING_DIMENSION), dtype=np.float32)

        prefixed = [BGE_QUERY_PREFIX + q.strip() for q in queries]
        vecs = self.model.encode(
            prefixed,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        ).astype(np.float32)

        if vecs.ndim == 1:
            vecs = vecs.reshape(1, -1)
        return vecs

    def embed_documents(
        self,
        documents: Sequence[Union[str, Chunk]],
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        """Encodes document passages into L2-normalized float32 vectors.

        If Chunk objects are provided, their context headers
        ([COMPANY FY... 10-K | Item ...]) are prepended via get_embedding_text().

        Args:
            documents: List of Chunk objects or raw document text strings.
            show_progress_bar: Whether to display progress bar during batch encoding.

        Returns:
            2D float32 NumPy array of shape (N, 384).
        """
        if not documents:
            return np.zeros((0, settings.EMBEDDING_DIMENSION), dtype=np.float32)

        texts: list[str] = []
        for doc in documents:
            if isinstance(doc, Chunk):
                texts.append(get_embedding_text(doc))
            elif hasattr(doc, "company") and hasattr(doc, "fiscal_year") and hasattr(doc, "item"):
                # Duck-typed Chunk
                texts.append(get_embedding_text(doc))
            else:
                texts.append(str(doc))

        vecs = self.model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=show_progress_bar,
            convert_to_numpy=True,
        ).astype(np.float32)

        if vecs.ndim == 1:
            vecs = vecs.reshape(1, -1)
        return vecs

    def encode_documents(
        self,
        documents: Sequence[Union[str, Chunk]],
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        """Alias for embed_documents matching dispatch specification."""
        return self.embed_documents(documents, show_progress_bar=show_progress_bar)
