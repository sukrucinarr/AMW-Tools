"""Stage 1: hybrid retrieval over the TMDB catalog.

Dense k-NN (SentenceTransformer + FAISS) catches semantic matches; BM25 catches exact nouns the
embedder blurs ("zip line", "red hair"). Results are fused with Reciprocal Rank Fusion so no
score normalisation is needed. ``RETRIEVAL_MODE`` selects hybrid (default), dense, or bm25.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Literal, Protocol

import numpy as np
from pydantic import BaseModel

from movie_rec.data_loader import Movie


class Embedder(Protocol):
    """Anything that maps a list of strings to an (n, d) float32 array of unit vectors."""

    def encode(self, texts: list[str]) -> np.ndarray: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2", batch_size: int = 64):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.batch_size = batch_size

    def encode(self, texts: list[str]) -> np.ndarray:
        vecs = self.model.encode(
            texts, batch_size=self.batch_size, normalize_embeddings=True, show_progress_bar=len(texts) > 256
        )
        return np.asarray(vecs, dtype=np.float32)


class HashingEmbedder:
    """Dependency-free bag-of-words hashing embedder. Used in tests; not for production quality."""

    _token_re = re.compile(r"[a-z0-9]+")

    def __init__(self, dim: int = 4096):
        self.dim = dim

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            for tok in self._token_re.findall(text.lower()):
                out[i, zlib.crc32(tok.encode()) % self.dim] += 1.0
        out = np.log1p(out)  # dampen repeated tokens
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms


RetrievalMode = Literal["hybrid", "dense", "bm25"]

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an the and or of to in on for with about is are was were be by at from as it its this that "
    "movie film movies films looking want recommend me any good mood i im not no nothing please".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


class BM25Index:
    """Okapi BM25 over tokenized documents with an inverted index. Small corpus, pure Python is fine."""

    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.doc_len: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)  # term -> [(doc_id, tf)]
        for doc_id, doc in enumerate(docs):
            toks = tokenize(doc)
            self.doc_len.append(len(toks))
            for term, tf in Counter(toks).items():
                self.postings[term].append((doc_id, tf))
        self.n_docs = len(docs)
        self.avg_len = (sum(self.doc_len) / self.n_docs) if self.n_docs else 0.0
        self.idf = {
            term: math.log(1 + (self.n_docs - len(pl) + 0.5) / (len(pl) + 0.5)) for term, pl in self.postings.items()
        }

    def search(self, query: str, k: int) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            pl = self.postings.get(term)
            if not pl:
                continue
            idf = self.idf[term]
            for doc_id, tf in pl:
                norm = self.k1 * (1 - self.b + self.b * self.doc_len[doc_id] / self.avg_len)
                scores[doc_id] += idf * tf * (self.k1 + 1) / (tf + norm)
        return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:k]


def reciprocal_rank_fusion(rankings: list[list[int]], k: int, c: int = 60) -> list[tuple[int, float]]:
    """RRF: score(d) = sum over rankings of 1 / (c + rank). Rankings are lists of doc ids, best first."""
    fused: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            fused[doc_id] += 1.0 / (c + rank)
    return sorted(fused.items(), key=lambda kv: kv[1], reverse=True)[:k]


class Candidate(BaseModel):
    movie: Movie
    score: float  # cosine (dense), BM25 score (bm25), or RRF score (hybrid)
    rank: int


class RetrievalResult(BaseModel):
    query: str
    candidates: list[Candidate]
    latency_ms: float


def catalog_fingerprint(movies: list[Movie]) -> str:
    h = hashlib.sha1()
    for m in movies:
        h.update(m.text_for_embedding.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


def _l2_normalize(vecs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vecs / norms).astype(np.float32)


class MovieVectorIndex:
    def __init__(self, movies: list[Movie], embedder: Embedder, mode: RetrievalMode = "hybrid"):
        import faiss

        self.movies = movies
        self.embedder = embedder
        self.mode: RetrievalMode = mode
        self._faiss = faiss
        self.index: "faiss.Index | None" = None
        self.embeddings: np.ndarray | None = None
        # BM25 is cheap to build (<1 s) so it is always rebuilt in memory, never persisted.
        self.bm25 = BM25Index([m.text_for_embedding for m in movies])

    # -- build / persist -----------------------------------------------------

    def build(self) -> "MovieVectorIndex":
        texts = [m.text_for_embedding for m in self.movies]
        self.embeddings = _l2_normalize(self.embedder.encode(texts))
        self.index = self._faiss.IndexFlatIP(self.embeddings.shape[1])
        self.index.add(self.embeddings)
        return self

    def save(self, directory: Path) -> None:
        assert self.index is not None and self.embeddings is not None, "build() first"
        directory.mkdir(parents=True, exist_ok=True)
        self._faiss.write_index(self.index, str(directory / "movies.faiss"))
        np.save(directory / "embeddings.npy", self.embeddings)
        (directory / "movies.json").write_text(
            json.dumps([m.model_dump() for m in self.movies]), encoding="utf-8"
        )
        (directory / "meta.json").write_text(
            json.dumps({"fingerprint": catalog_fingerprint(self.movies), "embedder": type(self.embedder).__name__}),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, directory: Path, embedder: Embedder, mode: RetrievalMode = "hybrid") -> "MovieVectorIndex":
        import faiss

        movies = [Movie(**m) for m in json.loads((directory / "movies.json").read_text(encoding="utf-8"))]
        obj = cls(movies, embedder, mode=mode)
        obj.index = faiss.read_index(str(directory / "movies.faiss"))
        obj.embeddings = np.load(directory / "embeddings.npy")
        return obj

    @classmethod
    def load_or_build(
        cls, directory: Path, movies: list[Movie], embedder: Embedder, mode: RetrievalMode = "hybrid"
    ) -> "MovieVectorIndex":
        required = ("movies.faiss", "embeddings.npy", "movies.json", "meta.json")
        if all((directory / f).exists() for f in required):
            meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
            # Rebuild whenever the embedding text or the embedder changed, not just the row count.
            if meta.get("fingerprint") == catalog_fingerprint(movies) and meta.get("embedder") == type(embedder).__name__:
                return cls.load(directory, embedder, mode=mode)
        built = cls(movies, embedder, mode=mode).build()
        built.save(directory)
        return built

    # -- query ---------------------------------------------------------------

    def _dense(self, user_query: str, k: int) -> list[tuple[int, float]]:
        assert self.index is not None, "index not built"
        q = _l2_normalize(self.embedder.encode([user_query]))
        scores, ids = self.index.search(q, k)
        return [(int(i), float(s)) for s, i in zip(scores[0], ids[0]) if i >= 0]

    def retrieve_similar_to(
        self, seed_ids: list[int], k: int = 100, mode: RetrievalMode | None = None, extra_text: str = ""
    ) -> RetrievalResult:
        """Item-to-item retrieval: centroid of the seed movies' embeddings (+ their tags for BM25).

        Seeds are excluded from the result. ``extra_text`` (e.g. "but lighter") is folded into both
        the dense query and the BM25 query so it can steer the neighbourhood.
        """
        assert self.index is not None and self.embeddings is not None, "index not built"
        start = time.perf_counter()
        mode = mode or self.mode
        pos = {m.movie_id: i for i, m in enumerate(self.movies)}
        seed_rows = [pos[i] for i in seed_ids if i in pos]
        if not seed_rows:
            raise ValueError("none of the seed ids are in the catalog")
        seed_set = set(seed_rows)
        fetch = min(k + len(seed_rows), len(self.movies))

        centroid = self.embeddings[seed_rows].mean(axis=0, keepdims=True)
        if extra_text.strip():
            centroid = centroid + 0.5 * self._l2(self.embedder.encode([extra_text]))
        q = _l2_normalize(centroid.astype(np.float32))
        scores, ids = self.index.search(q, fetch)
        dense = [(int(i), float(sc)) for sc, i in zip(scores[0], ids[0]) if i >= 0 and int(i) not in seed_set]

        tag_query = " ".join(
            " ".join(self.movies[r].genres + self.movies[r].keywords) for r in seed_rows
        ) + " " + extra_text
        sparse = [(i, sc) for i, sc in self.bm25.search(tag_query, fetch) if i not in seed_set]

        if mode == "dense":
            ranked = dense[:k]
        elif mode == "bm25":
            ranked = sparse[:k]
        else:
            ranked = reciprocal_rank_fusion([[i for i, _ in dense], [i for i, _ in sparse]], k)
        candidates = [
            Candidate(movie=self.movies[i], score=score, rank=rank) for rank, (i, score) in enumerate(ranked, start=1)
        ]
        label = "similar to: " + ", ".join(self.movies[r].title for r in seed_rows)
        return RetrievalResult(query=label, candidates=candidates, latency_ms=(time.perf_counter() - start) * 1000)

    @staticmethod
    def _l2(vecs: np.ndarray) -> np.ndarray:
        return _l2_normalize(np.asarray(vecs, dtype=np.float32))

    def find_by_title(self, title: str) -> Movie | None:
        t = title.strip().lower()
        return next((m for m in self.movies if m.title.lower() == t), None)

    def retrieve_top_k(self, user_query: str, k: int = 100, mode: RetrievalMode | None = None) -> RetrievalResult:
        start = time.perf_counter()
        mode = mode or self.mode
        k = max(1, min(k, len(self.movies)))
        if mode == "dense":
            ranked = self._dense(user_query, k)
        elif mode == "bm25":
            ranked = self.bm25.search(user_query, k)
        else:
            # Over-fetch from each retriever so RRF has overlap to work with, then cut to k.
            dense = [i for i, _ in self._dense(user_query, k)]
            sparse = [i for i, _ in self.bm25.search(user_query, k)]
            ranked = reciprocal_rank_fusion([dense, sparse], k)
        candidates = [
            Candidate(movie=self.movies[i], score=score, rank=rank) for rank, (i, score) in enumerate(ranked, start=1)
        ]
        return RetrievalResult(
            query=user_query, candidates=candidates, latency_ms=(time.perf_counter() - start) * 1000
        )


if __name__ == "__main__":
    import sys

    from movie_rec.config import get_settings
    from movie_rec.data_loader import load_movies

    s = get_settings()
    catalog = load_movies(s.movies_csv, s.credits_csv)
    idx = MovieVectorIndex.load_or_build(s.index_dir, catalog, SentenceTransformerEmbedder(s.embedding_model))
    query = " ".join(sys.argv[1:]) or "fast-paced sci-fi heist movie"
    result = idx.retrieve_top_k(query, k=10)
    print(f"{result.latency_ms:.1f} ms")
    for c in result.candidates:
        print(f"{c.rank:>3} {c.score:.3f} {c.movie.title} ({c.movie.runtime} min)")
