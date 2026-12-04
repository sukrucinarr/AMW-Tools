"""Unit Tests for Handwritten Pure-NumPy Okapi BM25 Index.

Verifies tokenization, non-negative IDF formulation, score monotonicity,
serialization roundtrip, and dictionary compatibility interfaces.
"""

from __future__ import annotations

import math
from pathlib import Path
import pickle

import numpy as np
import pytest

from docpilot.retrieval.bm25 import BM25Index, tokenize


# ==============================================================================
# TOKENIZER TESTS
# ==============================================================================

def test_tokenizer_numbers_and_decimals():
    """Verifies regex tokenizer preserves decimal numbers and integers."""
    text = "NVIDIA revenue grew 217.5% to $60.9 billion in fiscal 2024 with 54.1% operating margin."
    tokens = tokenize(text)
    assert "217.5" in tokens
    assert "60.9" in tokens
    assert "2024" in tokens
    assert "54.1" in tokens
    assert "revenue" in tokens


def test_tokenizer_comma_and_dollar_stripping():
    """Verifies thousand-separator commas and dollar signs are stripped before tokenization."""
    text = "Data Center revenue was $47,525 million, up from $15,005 million."
    tokens = tokenize(text)
    assert "47525" in tokens
    assert "15005" in tokens
    assert "$47,525" not in tokens
    assert "47" not in tokens  # Should not be split into 47 and 525


def test_tokenizer_stopwords_removal():
    """Verifies English grammatical stopwords are removed while section terms remain."""
    text = "The management was of the opinion that cash flow was very strong in 2024."
    tokens = tokenize(text)
    assert "the" not in tokens
    assert "was" not in tokens
    assert "of" not in tokens
    assert "in" not in tokens
    assert "management" in tokens
    assert "cash" in tokens
    assert "flow" in tokens
    assert "2024" in tokens


def test_tokenizer_special_characters_clean():
    """Verifies emojis, currency symbols, and non-alphanumeric punctuation produce empty token lists."""
    assert tokenize("!@#$%^&*()_+") == []
    assert tokenize("🚀💰📈📊🔥") == []
    assert tokenize("... --- ...") == []
    assert tokenize("") == []


# ==============================================================================
# BM25 INDEX CORPUS STATISTICS & IDF TESTS
# ==============================================================================

@pytest.fixture
def sample_corpus():
    return [
        "NVIDIA reported record Data Center revenue driven by the Blackwell architecture.",
        "Gaming revenue was strong while automotive gross margin expanded.",
        "AMD Data Center segment net revenue grew significantly year-over-year.",
        "Microsoft Intelligent Cloud revenue grew 20% led by Azure.",
        "Tesla automotive revenues were high but automotive gross margin declined.",
        "Apple supply chain faced component shortages in Asia.",
    ]


def test_bm25_fit_statistics(sample_corpus):
    """Verifies fit computes correct doc_count, avgdl, and doc_lengths."""
    index = BM25Index(k1=1.5, b=0.75)
    index.fit(sample_corpus)

    assert index.doc_count == len(sample_corpus)
    assert len(index.doc_lengths) == len(sample_corpus)
    assert index.avgdl == pytest.approx(sum(index.doc_lengths) / len(sample_corpus), rel=1e-4)
    assert "revenue" in index.inverted_index
    assert "data" in index.inverted_index


def test_bm25_idf_strictly_non_negative():
    """Verifies the non-negative IDF variant guarantees IDF > 0 even for ubiquitous terms."""
    # Create a corpus of 10 docs where "revenue" appears in ALL 10 docs
    corpus = ["revenue " * i + "item" for i in range(1, 11)]
    index = BM25Index(k1=1.5, b=0.75)
    index.fit(corpus)

    # df("revenue") == 10 == N. Under classical RSJ IDF: ln((10-10+0.5)/(10+0.5)) = ln(0.5/10.5) < 0
    # Under our non-negative formula: ln(1 + 0.5/10.5) > 0
    assert "revenue" in index.idf
    assert index.idf["revenue"] > 0.0
    assert math.isclose(
        index.idf["revenue"],
        math.log(1.0 + (10 - 10 + 0.5) / (10 + 0.5)),
        rel_tol=1e-5,
    )


def test_bm25_term_saturation():
    """Verifies that as term frequency increases, BM25 score increases monotonically but plateaus."""
    doc_low_tf = "revenue profit growth"
    doc_high_tf = "revenue revenue revenue revenue revenue profit growth"
    doc_extreme_tf = "revenue " * 50 + "profit growth"

    corpus = [doc_low_tf, doc_high_tf, doc_extreme_tf]
    index = BM25Index(k1=1.5, b=0.0)  # b=0 to isolate term saturation from length penalty
    index.fit(corpus)

    scores = index.get_scores("revenue")
    assert scores[1] > scores[0]
    assert scores[2] > scores[1]
    # Check saturation: 50x frequency does NOT yield 50x score
    assert scores[2] < scores[0] * 3.0


def test_bm25_length_normalization():
    """Verifies that with b=0.75, a concise document scores higher than a verbose document with same term count."""
    short_doc = "Data Center revenue was $47525 million."
    long_doc = "Data Center revenue was $47525 million. " + ("Unrelated narrative sentences about corporate leases. " * 20)

    corpus = [short_doc, long_doc]
    index = BM25Index(k1=1.5, b=0.75)
    index.fit(corpus)

    scores = index.get_scores("revenue")
    assert scores[0] > scores[1]


# ==============================================================================
# EDGE CASES & QUERY RANKING
# ==============================================================================

def test_bm25_empty_and_unknown_queries(sample_corpus):
    """Verifies empty and OOV queries return all-zero scores and empty search results."""
    index = BM25Index()
    index.fit(sample_corpus)

    # Empty query
    empty_scores = index.get_scores("")
    assert len(empty_scores) == len(sample_corpus)
    assert np.all(empty_scores == 0.0)
    assert index.search("") == []

    # OOV query
    oov_scores = index.get_scores("nonexistenttermxyz999")
    assert np.all(oov_scores == 0.0)
    assert index.search("nonexistenttermxyz999") == []


def test_bm25_search_ranking(sample_corpus):
    """Verifies search ranks the most relevant document at rank #1."""
    chunk_ids = [f"CHK-{i}" for i in range(len(sample_corpus))]
    index = BM25Index()
    index.fit(sample_corpus, chunk_ids=chunk_ids)

    # Query targeting Apple supply chain (doc index 5)
    results = index.search("Apple supply chain component shortages", k=3)
    assert len(results) >= 1
    top_chunk_id, top_score = results[0]
    assert top_chunk_id == "CHK-5"
    assert top_score > 0.0


# ==============================================================================
# SERIALIZATION & DICTIONARY COMPATIBILITY
# ==============================================================================

def test_bm25_serialization_roundtrip(sample_corpus, tmp_path: Path):
    """Verifies save and load produce identical score vectors and attributes."""
    chunk_ids = [f"CHK-{i}" for i in range(len(sample_corpus))]
    index = BM25Index(k1=1.5, b=0.75)
    index.fit(sample_corpus, chunk_ids=chunk_ids)

    save_path = tmp_path / "bm25.pkl"
    index.save(save_path)
    assert save_path.exists()

    # Raw pickle load produces dict matching conftest.py
    with open(save_path, "rb") as f:
        raw_dict = pickle.load(f)
    assert isinstance(raw_dict, dict)
    assert "k1" in raw_dict
    assert "b" in raw_dict
    assert "inverted_index" in raw_dict
    assert raw_dict["doc_count"] == len(sample_corpus)

    # BM25Index.load reconstructs index
    reloaded = BM25Index.load(save_path)
    assert reloaded.doc_count == index.doc_count
    assert reloaded.avgdl == index.avgdl
    assert reloaded["k1"] == index.k1

    orig_scores = index.get_scores("Data Center revenue")
    reloaded_scores = reloaded.get_scores("Data Center revenue")
    np.testing.assert_allclose(orig_scores, reloaded_scores, rtol=1e-5)


def test_bm25_dict_access_compatibility():
    """Verifies __getitem__ and __contains__ satisfy dictionary interface expectations."""
    index = BM25Index(k1=1.5, b=0.75)
    assert "k1" in index
    assert "b" in index
    assert "doc_count" in index
    assert index["k1"] == 1.5
    assert index["b"] == 0.75
    with pytest.raises(KeyError):
        _ = index["non_existent_attribute"]
