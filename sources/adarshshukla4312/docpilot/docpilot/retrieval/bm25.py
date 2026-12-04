"""Handwritten Okapi BM25 Lexical Index for DocPilot.

Pure-NumPy implementation of the Okapi BM25 scoring function with non-negative IDF,
number/decimal-preserving tokenization, and pickle serialization strictly compatible
with test fixtures. Strictly NO external BM25 libraries (e.g. rank-bm25) are used.
"""

from __future__ import annotations

import collections
import math
from pathlib import Path
import pickle
import re
from typing import Any, Optional

import numpy as np

# Token regex preserving alphanumeric words, integers, and decimal numbers (e.g. 60.9, 217.5)
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")

# Standard English stopwords to remove during BM25 indexing and querying.
STOPWORDS: frozenset[str] = frozenset({
    "a", "about", "above", "after", "again", "against", "all", "am", "an",
    "and", "any", "are", "aren't", "as", "at", "be", "because", "been",
    "before", "being", "below", "between", "both", "but", "by", "can't",
    "cannot", "could", "couldn't", "did", "didn't", "do", "does", "doesn't",
    "doing", "don't", "down", "during", "each", "few", "for", "from",
    "further", "had", "hadn't", "has", "hasn't", "have", "haven't", "having",
    "he", "her", "here", "hers", "herself", "him", "himself", "his", "how",
    "i", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself",
    "me", "more", "most", "mustn't", "my", "myself", "no", "nor", "not",
    "of", "off", "on", "once", "only", "or", "other", "ought", "our",
    "ours", "ourselves", "out", "over", "own", "s", "same", "shan't", "she",
    "should", "shouldn't", "so", "some", "such", "than", "that", "the",
    "their", "theirs", "them", "themselves", "then", "there", "these",
    "they", "this", "those", "through", "to", "too", "under", "until",
    "up", "very", "was", "wasn't", "we", "were", "weren't", "what",
    "when", "where", "which", "while", "who", "whom", "why", "with",
    "won't", "would", "wouldn't", "you", "your", "yours", "yourself",
    "yourselves",
})


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """Tokenizes text into lowercase alphanumeric terms and decimal numbers.

    Strips thousand-separator commas (e.g. '60,922' -> '60922') and dollar signs
    before extracting tokens, preserving table figures as whole tokens.

    Args:
        text: Input string to tokenize.
        remove_stopwords: Whether to filter out standard English stopwords.

    Returns:
        List of cleaned token strings.
    """
    if not text:
        return []
    cleaned = text.replace(",", "").replace("$", "")
    tokens = TOKEN_PATTERN.findall(cleaned.lower())
    if remove_stopwords:
        return [t for t in tokens if t not in STOPWORDS]
    return tokens


class BM25Index:
    """Pure-NumPy implementation of Okapi BM25 with non-negative IDF.

    Mathematical Formulation:
        Given query terms q in Q and document D:
            Score(D, Q) = sum_{q in Q} IDF(q) * [ f(q, D) * (k1 + 1) ] / [ f(q, D) + k1 * (1 - b + b * (|D| / avgdl)) ]

    Hyperparameter Rationale:
        k1 = 1.5: Term frequency saturation parameter. Calibrates how rapidly term
            frequency saturates. In financial 10-Ks, repeated mentions of standard
            terminology (e.g. 'revenue', 'segment') in narrative disclosures should
            not overwhelm concise numerical tables. At k1=1.5, score plateaus asymptotically
            at (k1 + 1) = 2.5.
        b = 0.75: Document length normalization penalty. Controls penalty applied to
            verbose documents relative to average document length (avgdl). 10-K filings
            mix compact financial tables (~200 chars) with lengthy MD&A discussions
            (~1000 chars); b=0.75 penalizes verbosity without starving comprehensive disclosures.

    Non-Negative IDF Variant:
        Standard Robertson-Spärck Jones IDF yields negative values when a term appears
        in more than half of the corpus documents (df > N / 2). In financial corpora,
        ubiquitous terms like 'revenue', 'fiscal', and 'consolidated' would receive
        negative weights, actively penalizing matching documents!
        DocPilot employs the non-negative formula:
            IDF(q) = ln(1 + (N - df + 0.5) / (df + 0.5))
        Because df <= N, (N - df + 0.5) / (df + 0.5) > 0, guaranteeing IDF(q) > 0 for
        all vocabulary terms in the corpus.
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1: float = float(k1)
        self.b: float = float(b)
        self.avgdl: float = 0.0
        self.doc_count: int = 0
        self.doc_lengths: list[int] = []
        self.inverted_index: dict[str, list[tuple[int, int]]] = {}
        self.idf: dict[str, float] = {}
        self.chunk_ids: list[str] = []

    def fit(self, corpus_texts: list[str], chunk_ids: Optional[list[str]] = None) -> BM25Index:
        """Indexes a corpus of chunk texts and associated stable chunk IDs.

        Args:
            corpus_texts: List of document text strings.
            chunk_ids: Optional list of chunk IDs matching corpus_texts 1:1.

        Returns:
            self for method chaining.
        """
        self.doc_count = len(corpus_texts)
        if chunk_ids is not None:
            if len(chunk_ids) != self.doc_count:
                raise ValueError(f"chunk_ids length ({len(chunk_ids)}) does not match corpus ({self.doc_count})")
            self.chunk_ids = list(chunk_ids)
        else:
            self.chunk_ids = [str(i) for i in range(self.doc_count)]

        if self.doc_count == 0:
            self.avgdl = 0.0
            self.doc_lengths = []
            self.inverted_index = {}
            self.idf = {}
            return self

        self.doc_lengths = []
        inverted: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)

        for doc_idx, text in enumerate(corpus_texts):
            tokens = tokenize(text)
            self.doc_lengths.append(len(tokens))
            term_counts = collections.Counter(tokens)
            for term, count in term_counts.items():
                inverted[term].append((doc_idx, count))

        self.inverted_index = dict(inverted)
        self.avgdl = float(sum(self.doc_lengths) / self.doc_count) if self.doc_count > 0 else 0.0

        # Calculate non-negative IDF for all vocabulary terms: ln(1 + (N - df + 0.5) / (df + 0.5))
        self.idf = {}
        n = float(self.doc_count)
        for term, postings in self.inverted_index.items():
            df = float(len(postings))
            val = math.log(1.0 + ((n - df + 0.5) / (df + 0.5)))
            self.idf[term] = float(val)

        return self

    def index_documents(self, corpus_texts: list[str], chunk_ids: Optional[list[str]] = None) -> BM25Index:
        """Alias for fit matching feature test contracts."""
        return self.fit(corpus_texts, chunk_ids=chunk_ids)

    def get_scores(self, query: str) -> np.ndarray:
        """Calculates BM25 score vector for all corpus documents against query.

        Uses vectorized NumPy operations over postings lists for wire-speed scoring.

        Args:
            query: User query string.

        Returns:
            1D float32 NumPy array of length doc_count containing BM25 scores.
        """
        if self.doc_count == 0:
            return np.zeros(0, dtype=np.float32)

        tokens = tokenize(query)
        if not tokens:
            return np.zeros(self.doc_count, dtype=np.float32)

        scores = np.zeros(self.doc_count, dtype=np.float32)
        doc_lengths_arr = np.array(self.doc_lengths, dtype=np.float32)
        avgdl = self.avgdl if self.avgdl > 0 else 1.0
        len_norm = 1.0 - self.b + self.b * (doc_lengths_arr / avgdl)

        # Accumulate score contributions from each query term
        term_freqs = collections.Counter(tokens)
        for term, q_tf in term_freqs.items():
            if term not in self.inverted_index:
                continue
            postings = self.inverted_index[term]
            doc_indices = np.array([p[0] for p in postings], dtype=np.int32)
            tfs = np.array([p[1] for p in postings], dtype=np.float32)
            term_idf = self.idf.get(term, 0.0)

            denom = tfs + self.k1 * len_norm[doc_indices]
            term_scores = term_idf * ((tfs * (self.k1 + 1.0)) / denom)
            scores[doc_indices] += term_scores * float(q_tf)

        return scores

    def score(self, query: str) -> np.ndarray:
        """Alias for get_scores matching feature test contracts."""
        return self.get_scores(query)

    def search(
        self,
        query: str,
        k: int = 50,
        ticker: Optional[str] = None,
        fiscal_year: Optional[int] = None,
        chunks_catalog: Optional[list[Any]] = None,
    ) -> list[tuple[str, float]]:
        """Returns top-k documents sorted descending by BM25 score.

        Args:
            query: Query string.
            k: Maximum number of results to return.
            ticker: Optional ticker symbol metadata filter.
            fiscal_year: Optional fiscal year metadata filter.
            chunks_catalog: Optional list of Chunk objects or dicts aligned with doc indices.

        Returns:
            List of (chunk_id, score) tuples sorted descending by score.
        """
        if self.doc_count == 0 or k <= 0 or not query.strip():
            return []

        scores = self.get_scores(query)
        if np.all(scores <= 0.0):
            return []

        # Sort indices descending by score
        ranked_indices = np.argsort(scores)[::-1]

        results: list[tuple[str, float]] = []
        for idx in ranked_indices:
            score = float(scores[idx])
            if score <= 0.0:
                break

            # Metadata filtering if catalog provided
            if chunks_catalog is not None and idx < len(chunks_catalog):
                chunk_item = chunks_catalog[idx]
                c_ticker = getattr(chunk_item, "ticker", None) or (
                    chunk_item.get("ticker") if isinstance(chunk_item, dict) else None
                )
                c_fy = getattr(chunk_item, "fiscal_year", None) or (
                    chunk_item.get("fiscal_year") if isinstance(chunk_item, dict) else None
                )

                if ticker and c_ticker and c_ticker.upper() != ticker.upper():
                    continue
                if fiscal_year and c_fy and int(c_fy) != int(fiscal_year):
                    continue

            cid = self.chunk_ids[idx] if idx < len(self.chunk_ids) else str(idx)
            results.append((cid, score))
            if len(results) == k:
                break

        return results

    def to_dict(self) -> dict[str, Any]:
        """Exports index state dictionary matching the exact fixture schema."""
        return {
            "k1": self.k1,
            "b": self.b,
            "avgdl": self.avgdl,
            "doc_count": self.doc_count,
            "doc_lengths": list(self.doc_lengths),
            "inverted_index": {k: list(v) for k, v in self.inverted_index.items()},
            "idf": dict(self.idf),
            "chunk_ids": list(self.chunk_ids),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BM25Index:
        """Reconstructs BM25Index instance from state dictionary."""
        instance = cls(k1=data.get("k1", 1.5), b=data.get("b", 0.75))
        instance.avgdl = float(data.get("avgdl", 0.0))
        instance.doc_count = int(data.get("doc_count", 0))
        instance.doc_lengths = list(data.get("doc_lengths", []))
        instance.inverted_index = {k: list(v) for k, v in data.get("inverted_index", {}).items()}
        instance.idf = {k: float(v) for k, v in data.get("idf", {}).items()}

        if "chunk_ids" in data:
            instance.chunk_ids = list(data["chunk_ids"])
        else:
            instance.chunk_ids = [str(i) for i in range(instance.doc_count)]

        return instance

    def save(self, path: Path | str) -> None:
        """Serializes index state dictionary to disk using pickle."""
        target_path = Path(path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        with open(target_path, "wb") as f:
            pickle.dump(self.to_dict(), f)

    @classmethod
    def load(cls, path: Path | str) -> BM25Index:
        """Loads index state from pickle file (supports both raw dict or BM25Index)."""
        target_path = Path(path)
        if not target_path.exists():
            raise FileNotFoundError(f"BM25 index file not found at: {target_path}")

        with open(target_path, "rb") as f:
            data = pickle.load(f)

        if isinstance(data, dict):
            return cls.from_dict(data)
        elif isinstance(data, BM25Index):
            return data
        else:
            raise TypeError(f"Unrecognized data type in {target_path}: {type(data)}")

    def __getitem__(self, key: str) -> Any:
        """Enables dictionary-style attribute access for backwards-compatibility."""
        if hasattr(self, key):
            return getattr(self, key)
        raise KeyError(key)

    def __contains__(self, key: str) -> bool:
        """Enables 'in' operator checks for index attributes."""
        return hasattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        """Dictionary-like get method."""
        return getattr(self, key, default)
