"""Retrieval Subsystem for DocPilot.

Includes handwritten pure-NumPy Okapi BM25, dense FAISS IndexFlatIP indexing,
BGE embedding generation, Reciprocal Rank Fusion, Cross-Encoder neural re-ranking,
and the unified Retriever facade.
"""

from docpilot.retrieval.bm25 import BM25Index, tokenize
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.hybrid import reciprocal_rank_fusion
from docpilot.retrieval.rerank import CrossEncoderReranker
from docpilot.retrieval.retriever import Hit, Retriever

__all__ = [
    "BM25Index",
    "tokenize",
    "DenseIndex",
    "Embedder",
    "reciprocal_rank_fusion",
    "CrossEncoderReranker",
    "Hit",
    "Retriever",
]
