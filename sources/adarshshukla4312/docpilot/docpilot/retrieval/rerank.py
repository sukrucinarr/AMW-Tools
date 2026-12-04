"""Cross-Encoder Re-ranker for Second-Stage Retrieval in DocPilot.

Performs deep pairwise token self-attention over [query, passage] sequences
using cross-encoder/ms-marco-MiniLM-L-6-v2 to re-score candidate chunks retrieved
by first-stage hybrid fusion.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

import torch
from sentence_transformers import CrossEncoder

from docpilot.config import settings
from docpilot.ingest.chunking import Chunk

if TYPE_CHECKING:
    from docpilot.retrieval.retriever import Hit

logger = logging.getLogger("docpilot.retrieval.rerank")


class CrossEncoderReranker:
    """Neural cross-encoder re-ranking model for deep query-passage cross-attention."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        batch_size: int = settings.RERANK_BATCH_SIZE,
        device: str = "cpu",
    ) -> None:
        """Initializes the CrossEncoder model.

        Args:
            model_name: HuggingFace model identifier. Defaults to cross-encoder/ms-marco-MiniLM-L-6-v2.
            batch_size: Inference batch size (default: 32).
            device: Computation device ('cpu' or 'cuda'). Defaults to 'cpu'.
        """
        self.model_name: str = model_name or settings.RERANK_MODEL_NAME
        self.batch_size: int = batch_size
        self.device: str = device
        self._model: Optional[CrossEncoder] = None

    @property
    def model(self) -> CrossEncoder:
        """Lazy-loaded CrossEncoder instance."""
        if self._model is None:
            logger.info("Loading CrossEncoder '%s' on %s...", self.model_name, self.device)
            try:
                self._model = CrossEncoder(self.model_name, device=self.device, local_files_only=True)
            except Exception:
                self._model = CrossEncoder(self.model_name, device=self.device)
        return self._model

    def rerank(
        self,
        query: str,
        hits: list[Any],
        top_k: int = settings.TOP_K_FINAL,
    ) -> list[Any]:
        """Re-scores candidate hits using the cross-encoder and returns top-k.

        Args:
            query: User search query string.
            hits: Candidate Hit objects or dicts (typically top 30).
            top_k: Number of re-ranked hits to return (default: 5).

        Returns:
            List of Hit objects sorted descending by cross-encoder relevance score.
        """
        from docpilot.retrieval.retriever import Hit

        if not hits or top_k <= 0 or not query or not query.strip():
            return []

        # Build pairs [query, chunk_text]
        pairs: list[list[str]] = []
        normalized_hits: list[Hit] = []

        for h in hits:
            if isinstance(h, Hit):
                text = h.chunk.text if hasattr(h.chunk, "text") else (h.chunk.get("text", "") if isinstance(h.chunk, dict) else str(h.chunk))
                normalized_hits.append(h)
            elif isinstance(h, dict):
                text = h.get("text", "")
                cid = h.get("chunk_id", "0")
                chk = Chunk(
                    chunk_id=cid,
                    text=text,
                    ticker=h.get("ticker", ""),
                    company=h.get("company", ""),
                    fiscal_year=int(h.get("fiscal_year", 2024)),
                    item=str(h.get("item", "7")),
                    section_title=h.get("section_title", "MD&A"),
                    source_url=h.get("source_url", ""),
                )
                normalized_hits.append(Hit(chunk=chk, score=float(h.get("score", 0.0)), retrievers=list(h.get("retrievers", ["rerank"]))))
            elif hasattr(h, "text"):
                text = h.text
                normalized_hits.append(Hit(chunk=h, score=0.0, retrievers=["rerank"]))
            else:
                text = str(h)
                normalized_hits.append(Hit(chunk=h, score=0.0, retrievers=["rerank"]))

            pairs.append([query.strip(), text])

        # Compute cross-encoder relevance logits
        scores = self.model.predict(
            pairs,
            batch_size=self.batch_size,
            show_progress_bar=False,
        )

        reranked_hits: list[Hit] = []
        for i, nh in enumerate(normalized_hits):
            ce_score = float(scores[i])
            reranked_hits.append(Hit(chunk=nh.chunk, score=ce_score, retrievers=list(nh.retrievers)))

        # Sort strictly descending by cross-encoder logit
        reranked_hits.sort(key=lambda x: x.score, reverse=True)

        return reranked_hits[:top_k]
