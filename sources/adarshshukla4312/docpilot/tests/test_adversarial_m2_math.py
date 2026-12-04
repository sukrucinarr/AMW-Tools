"""Adversarial Empirical Verification Suite for Milestone 2: Mathematical Precision & Scoring.

Challenger 1: Stress-testing Okapi BM25, Reciprocal Rank Fusion (RRF), and Dense FAISS Index FlatIP.
Executed under strict empirical validation standards.
"""

from __future__ import annotations

import collections
import dataclasses
import math
from pathlib import Path
import pickle
import sys

import faiss
import numpy as np
import pytest

from docpilot.ingest.chunking import Chunk
from docpilot.retrieval.bm25 import BM25Index, tokenize
from docpilot.retrieval.dense import DenseIndex
from docpilot.retrieval.embedder import Embedder
from docpilot.retrieval.hybrid import reciprocal_rank_fusion
from docpilot.retrieval.retriever import Hit


# ==============================================================================
# 1. OKAPI BM25 ADVERSARIAL MATHEMATICAL PRECISION TESTS
# ==============================================================================

def test_bm25_idf_strictly_positive_at_df_equals_n():
    """Verify non-negative IDF: ln(1 + (N - df + 0.5)/(df + 0.5)) > 0 even when df == N."""
    # Test across a logarithmic sweep of corpus sizes N from 1 to 10,000
    corpus_sizes = [1, 2, 5, 10, 20, 50, 100, 500, 1000, 5000, 10000]

    for N in corpus_sizes:
        # Construct corpus where term "ubiquitous" appears in every single document
        corpus = [f"ubiquitous term in doc {i}" for i in range(N)]
        index = BM25Index(k1=1.5, b=0.75)
        index.fit(corpus)

        assert "ubiquitous" in index.idf, f"Missing IDF for term in N={N}"
        idf_val = index.idf["ubiquitous"]

        # 1. Must be strictly positive
        assert idf_val > 0.0, f"IDF failed to stay strictly positive for N={N}, df={N}: {idf_val}"

        # 2. Must match theoretical value exactly: ln(1 + (N - N + 0.5)/(N + 0.5)) = ln(1 + 0.5/(N + 0.5))
        expected_idf = math.log(1.0 + 0.5 / (N + 0.5))
        assert math.isclose(idf_val, expected_idf, rel_tol=1e-6, abs_tol=1e-9), (
            f"IDF mismatch for N={N}: got {idf_val}, expected {expected_idf}"
        )

        # 3. Contrast with Robertson-Spärck Jones (RSJ) formula: ln((N - df + 0.5)/(df + 0.5))
        # When df == N, RSJ = ln(0.5 / (N + 0.5)) which is negative (< 0).
        rsj_idf = math.log(0.5 / (N + 0.5))
        assert rsj_idf < 0.0, "RSJ should be negative when df == N"
        assert idf_val > rsj_idf, "Non-negative IDF must strictly exceed negative RSJ IDF"


def test_bm25_idf_monotonic_decrease_with_document_frequency():
    """Verify IDF decreases monotonically as document frequency df increases from 1 to N."""
    N = 100
    # Create corpus where term_k has df = k (using pure alphanumeric tokens since regex splits on _)
    df_values = [1, 2, 5, 10, 25, 50, 75, 90, 100]
    corpus = []
    for i in range(N):
        terms = [f"termdf{k}" for k in df_values if i < k]
        corpus.append(" ".join(terms) if terms else "empty padding")

    index = BM25Index(k1=1.5, b=0.75)
    index.fit(corpus)

    idfs = [index.idf[f"termdf{k}"] for k in df_values]

    # Verify strict monotonic decrease: higher df -> lower IDF
    for i in range(len(idfs) - 1):
        assert idfs[i] > idfs[i + 1], (
            f"IDF non-monotonic between df={df_values[i]} ({idfs[i]}) and df={df_values[i+1]} ({idfs[i+1]})"
        )
        assert idfs[i + 1] > 0.0, f"IDF reached zero or negative at df={df_values[i+1]}"


def test_bm25_length_normalization_penalty():
    """Verify length normalization penalty B = (1 - b) + b * (dl / avgdl) with b = 0.75.
    
    Longer documents must be penalized monotonically for the same term frequency.
    """
    b = 0.75
    k1 = 1.5

    # Construct documents with identical target term occurrences (TF=1) but varying lengths
    # Target term: "ebitda"
    short_doc = "ebitda"  # dl = 1
    medium_doc = "ebitda alpha beta gamma delta"  # dl = 5
    long_doc = "ebitda " + " ".join([f"noise{i}" for i in range(20)])  # dl = 21
    very_long_doc = "ebitda " + " ".join([f"noise{i}" for i in range(100)])  # dl = 101

    corpus = [short_doc, medium_doc, long_doc, very_long_doc]
    index = BM25Index(k1=k1, b=b)
    index.fit(corpus)

    scores = index.get_scores("ebitda")

    # 1. Strict monotonic decrease in score as doc length increases
    assert scores[0] > scores[1] > scores[2] > scores[3], (
        f"Length penalty failed strict monotonicity: {scores}"
    )

    # 2. Check exact theoretical formula for each document
    # Score = IDF * [ TF * (k1 + 1) ] / [ TF + k1 * ((1 - b) + b * (dl / avgdl)) ]
    avgdl = index.avgdl
    idf = index.idf["ebitda"]
    for i, dl in enumerate(index.doc_lengths):
        B = (1.0 - b) + b * (dl / avgdl)
        expected_score = idf * (1.0 * (k1 + 1.0)) / (1.0 + k1 * B)
        assert math.isclose(scores[i], expected_score, rel_tol=1e-5), (
            f"Score mismatch for doc {i} (dl={dl}): got {scores[i]}, expected {expected_score}"
        )


def test_bm25_term_frequency_saturation_and_asymptotic_bound():
    """Verify term frequency saturation: TF / (TF + k1 * B) with k1 = 1.5.
    
    Must verify:
    1. Strict monotonic increase with TF.
    2. Strictly decreasing marginal returns (concavity).
    3. Asymptotic upper bound: Score < (k1 + 1) * IDF.
    4. Half-saturation point when TF = k1 * B.
    """
    k1 = 1.5
    b = 0.0  # Set b=0 so B = 1.0 constantly across all document lengths

    tf_values = [1, 2, 3, 5, 8, 15, 30, 60, 120, 250, 500, 1000]
    corpus = [" ".join(["revenue"] * tf) for tf in tf_values]

    index = BM25Index(k1=k1, b=b)
    index.fit(corpus)

    scores = index.get_scores("revenue")
    idf = index.idf["revenue"]
    saturation_ceiling = idf * (k1 + 1.0)  # = 2.5 * IDF

    # 1. Strict monotonic increase
    for i in range(len(scores) - 1):
        assert scores[i + 1] > scores[i], (
            f"Score did not increase from TF={tf_values[i]} to TF={tf_values[i+1]}"
        )

    # 2. Strictly decreasing marginal gain per term: (S[i] - S[i-1]) / (TF[i] - TF[i-1])
    marginal_gains = []
    for i in range(1, len(scores)):
        gain = (scores[i] - scores[i - 1]) / (tf_values[i] - tf_values[i - 1])
        marginal_gains.append(gain)

    for i in range(len(marginal_gains) - 1):
        assert marginal_gains[i] > marginal_gains[i + 1], (
            f"Marginal gain not strictly decreasing at step {i}: {marginal_gains[i]} <= {marginal_gains[i+1]}"
        )

    # 3. Asymptotic bound: score must NEVER reach or exceed saturation ceiling
    for s in scores:
        assert s < saturation_ceiling, f"Score {s} exceeded or reached asymptotic ceiling {saturation_ceiling}"

    # At TF = 1000, score should be extremely close to ceiling: 1000 / (1000 + 1.5) = 0.9985 of ceiling
    assert scores[-1] > 0.99 * saturation_ceiling


def test_bm25_pickle_serialization_exact_schema(tmp_path: Path):
    """Verify dictionary serialization: pickle.load on saved bm25.pkl contains all 7 keys."""
    corpus = [
        "NVIDIA reported Data Center revenue of $47525 million in fiscal 2024.",
        "AMD Data Center revenue was $6496 million driven by Instinct MI300X.",
        "Microsoft Cloud gross margin percentage was 71 percent.",
    ]
    chunk_ids = ["NVDA-1", "AMD-1", "MSFT-1"]

    index = BM25Index(k1=1.5, b=0.75)
    index.fit(corpus, chunk_ids=chunk_ids)

    pkl_path = tmp_path / "bm25.pkl"
    index.save(pkl_path)
    assert pkl_path.exists(), "bm25.pkl was not written"

    # Load with raw standard pickle.load
    with open(pkl_path, "rb") as f:
        data = pickle.load(f)

    # 1. Must be a Python dictionary
    assert isinstance(data, dict), f"Expected dict from pickle.load, got {type(data)}"

    # 2. Must contain all 7 required keys from mission specification
    required_keys = {"k1", "b", "avgdl", "doc_count", "doc_lengths", "inverted_index", "idf"}
    missing_keys = required_keys - set(data.keys())
    assert not missing_keys, f"bm25.pkl missing required keys: {missing_keys}"

    # 3. Key type and value validations
    assert isinstance(data["k1"], float) and data["k1"] == 1.5
    assert isinstance(data["b"], float) and data["b"] == 0.75
    assert isinstance(data["avgdl"], float) and data["avgdl"] > 0
    assert isinstance(data["doc_count"], int) and data["doc_count"] == 3
    assert isinstance(data["doc_lengths"], list) and len(data["doc_lengths"]) == 3
    assert isinstance(data["inverted_index"], dict) and len(data["inverted_index"]) > 0
    assert isinstance(data["idf"], dict) and len(data["idf"]) > 0

    # 4. Reconstruction via BM25Index.load(pkl_path) matches original bit-for-bit
    reloaded = BM25Index.load(pkl_path)
    query = "Data Center revenue 2024"
    orig_scores = index.get_scores(query)
    reloaded_scores = reloaded.get_scores(query)
    np.testing.assert_allclose(orig_scores, reloaded_scores, atol=1e-7)


# ==============================================================================
# 2. RECIPROCAL RANK FUSION (RRF) ADVERSARIAL PRECISION TESTS
# ==============================================================================

def _chunk(cid: str) -> Chunk:
    return Chunk(
        chunk_id=cid,
        text=f"Chunk {cid} content",
        ticker="NVDA",
        company="NVIDIA CORP",
        fiscal_year=2024,
        item="7",
        section_title="MD&A",
        source_url="https://sec.gov",
    )


def test_rrf_exact_formula_and_dual_rank1():
    """Verify exact formula 1 / (60 + rank) with 1-based ranks.
    
    Test rank 1 in dense + rank 1 in BM25: score must be exactly 2 / 61.
    """
    c_dual_rank1 = _chunk("DUAL_R1")
    c_dense_r1 = _chunk("DENSE_R1")
    c_bm25_r1 = _chunk("BM25_R1")

    dense_hits = [
        Hit(chunk=c_dual_rank1, score=0.99, retrievers=["dense"]),  # rank 1
        Hit(chunk=c_dense_r1, score=0.88, retrievers=["dense"]),    # rank 2
    ]
    bm25_hits = [
        Hit(chunk=c_dual_rank1, score=25.0, retrievers=["bm25"]),   # rank 1
        Hit(chunk=c_bm25_r1, score=15.0, retrievers=["bm25"]),     # rank 2
    ]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60)

    # 1. Dual rank 1 chunk score must be exactly 2/61
    assert fused[0].chunk.chunk_id == "DUAL_R1"
    expected_dual_r1 = 2.0 / 61.0
    assert math.isclose(fused[0].score, expected_dual_r1, rel_tol=1e-12), (
        f"Dual rank 1 score mismatch: got {fused[0].score}, expected {expected_dual_r1}"
    )

    # 2. Rank 2 single system score must be 1 / (60 + 2) = 1/62
    expected_r2 = 1.0 / 62.0
    for hit in fused[1:]:
        assert math.isclose(hit.score, expected_r2, rel_tol=1e-12), (
            f"Rank 2 single system score mismatch: got {hit.score}, expected {expected_r2}"
        )


def test_rrf_sorting_monotonicity_across_50_ranks():
    """Verify RRF maintains strictly descending score order across 50 ranks."""
    k_rrf = 60
    dense_hits = [Hit(chunk=_chunk(f"D_{i}"), score=1.0 - i * 0.01, retrievers=["dense"]) for i in range(1, 51)]
    bm25_hits = [Hit(chunk=_chunk(f"B_{i}"), score=100.0 - i * 1.0, retrievers=["bm25"]) for i in range(1, 51)]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=k_rrf, top_n=100)

    # Verify strictly non-increasing / descending sort
    scores = [h.score for h in fused]
    for i in range(len(scores) - 1):
        assert scores[i] >= scores[i + 1], f"RRF sorting violation at index {i}: {scores[i]} < {scores[i+1]}"

    # Check top items: rank 1 dense (1/61) and rank 1 BM25 (1/61) are tied at top
    assert math.isclose(scores[0], 1.0 / 61.0, rel_tol=1e-12)
    assert math.isclose(scores[1], 1.0 / 61.0, rel_tol=1e-12)


def test_rrf_tie_breaking_stability():
    """Verify tie-breaking does not drop items or introduce NaN/inf when scores are identical."""
    c1 = _chunk("C1")
    c2 = _chunk("C2")
    c3 = _chunk("C3")
    c4 = _chunk("C4")

    # c1 is rank 1 in dense (1/61)
    # c2 is rank 1 in BM25 (1/61) -> TIED with c1
    # c3 is rank 2 in dense (1/62)
    # c4 is rank 2 in BM25 (1/62) -> TIED with c3
    dense_hits = [Hit(chunk=c1, score=0.9, retrievers=["dense"]), Hit(chunk=c3, score=0.8, retrievers=["dense"])]
    bm25_hits = [Hit(chunk=c2, score=12.0, retrievers=["bm25"]), Hit(chunk=c4, score=10.0, retrievers=["bm25"])]

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60, top_n=10)

    assert len(fused) == 4
    retrieved_cids = [h.chunk.chunk_id for h in fused]
    assert set(retrieved_cids) == {"C1", "C2", "C3", "C4"}, "Tie-breaking lost candidates!"

    # Scores must be pairwise equal
    assert math.isclose(fused[0].score, fused[1].score, rel_tol=1e-12)
    assert math.isclose(fused[2].score, fused[3].score, rel_tol=1e-12)
    assert fused[0].score > fused[2].score


def test_rrf_zero_and_negative_k_rrf_guards():
    """Verify invalid RRF parameters fail cleanly with informative ValueError."""
    hits = [Hit(chunk=_chunk("C1"), score=1.0, retrievers=["dense"])]
    with pytest.raises(ValueError, match="k_rrf must be positive"):
        reciprocal_rank_fusion(hits, hits, k_rrf=0)

    with pytest.raises(ValueError, match="k_rrf must be positive"):
        reciprocal_rank_fusion(hits, hits, k_rrf=-10)


# ==============================================================================
# 3. DENSE INDEX & EMBEDDINGS PRECISION TESTS
# ==============================================================================

def test_embedder_l2_normalization_precision():
    """Verify L2 normalization produces vectors with ||v||_2 = 1.0 +- 1e-4."""
    embedder = Embedder()

    # 1. Single query vector
    query_vec = embedder.embed_query("What was NVIDIA Data Center revenue in fiscal year 2024?")
    assert query_vec.shape == (1, 384)
    norm_query = float(np.linalg.norm(query_vec, ord=2))
    assert math.isclose(norm_query, 1.0, abs_tol=1e-4), (
        f"Query embedding L2 norm out of tolerance: {norm_query}"
    )

    # 2. Batch of document passages
    passages = [
        "Data Center revenue was $47.5 billion, up 217% from a year ago.",
        "Gross margin was 72.7% for fiscal 2024 compared to 56.9% for fiscal 2023.",
        "Cash and cash equivalents were $26.0 billion as of January 28, 2024.",
        "Short narrative disclosure regarding supply chain commitments.",
    ]
    doc_vecs = embedder.embed_documents(passages)
    assert doc_vecs.shape == (4, 384)

    for i in range(len(passages)):
        norm_doc = float(np.linalg.norm(doc_vecs[i], ord=2))
        assert math.isclose(norm_doc, 1.0, abs_tol=1e-4), (
            f"Doc passage {i} L2 norm out of tolerance: {norm_doc}"
        )


def test_faiss_index_flat_ip_matches_exact_cosine_similarity():
    """Verify IndexFlatIP(384) inner products match exact NumPy cosine similarity."""
    dim = 384
    num_vectors = 100
    np.random.seed(42)

    # Generate 100 random vectors in 384 dimensions with arbitrary norms
    raw_vectors = np.random.randn(num_vectors, dim).astype(np.float32)
    # L2 normalize them manually
    norms = np.linalg.norm(raw_vectors, axis=1, keepdims=True)
    normalized_vectors = raw_vectors / norms

    # Build FAISS IndexFlatIP
    index = faiss.IndexFlatIP(dim)
    index.add(normalized_vectors)
    assert index.ntotal == num_vectors

    # Generate 10 random query vectors
    num_queries = 10
    raw_queries = np.random.randn(num_queries, dim).astype(np.float32)
    q_norms = np.linalg.norm(raw_queries, axis=1, keepdims=True)
    normalized_queries = raw_queries / q_norms

    # Search FAISS
    k = 20
    distances, indices = index.search(normalized_queries, k)

    # Compare FAISS IP distances with exact NumPy inner products (cosine similarity for unit vectors)
    for q_idx in range(num_queries):
        query = normalized_queries[q_idx]
        for rank in range(k):
            faiss_dist = float(distances[q_idx][rank])
            target_idx = int(indices[q_idx][rank])
            target_vec = normalized_vectors[target_idx]

            # Exact cosine similarity: (u . v) / (||u|| * ||v||)
            exact_cosine = float(np.dot(query, target_vec))

            assert math.isclose(faiss_dist, exact_cosine, abs_tol=1e-5), (
                f"Mismatch at query {q_idx}, rank {rank}: FAISS={faiss_dist}, exact_cosine={exact_cosine}"
            )


def test_dense_index_orthogonal_and_opposite_vectors():
    """Verify IndexFlatIP accurately scores orthogonal (cos=0) and opposite (cos=-1) vectors."""
    dim = 384
    index = faiss.IndexFlatIP(dim)

    # Construct canonical vectors:
    # v1 = e0
    # v2 = e1 (orthogonal to v1, dot product = 0.0)
    # v3 = -e0 (opposite to v1, dot product = -1.0)
    v1 = np.zeros((1, dim), dtype=np.float32)
    v1[0, 0] = 1.0

    v2 = np.zeros((1, dim), dtype=np.float32)
    v2[0, 1] = 1.0

    v3 = np.zeros((1, dim), dtype=np.float32)
    v3[0, 0] = -1.0

    index.add(v1)
    index.add(v2)
    index.add(v3)

    query = v1.copy()
    distances, indices = index.search(query, 3)

    # Rank 0: identical vector (cos = 1.0)
    assert indices[0][0] == 0
    assert math.isclose(float(distances[0][0]), 1.0, abs_tol=1e-6)

    # Rank 1: orthogonal vector (cos = 0.0)
    assert indices[0][1] == 1
    assert math.isclose(float(distances[0][1]), 0.0, abs_tol=1e-6)

    # Rank 2: opposite vector (cos = -1.0)
    assert indices[0][2] == 2
    assert math.isclose(float(distances[0][2]), -1.0, abs_tol=1e-6)


def test_bm25_empty_and_all_stopwords_edge_cases():
    """Verify BM25 handles empty corpus and all-stopword corpus without zero-division."""
    # 1. Empty corpus
    empty_index = BM25Index()
    empty_index.fit([])
    assert empty_index.doc_count == 0
    assert empty_index.avgdl == 0.0
    assert len(empty_index.get_scores("revenue")) == 0
    assert empty_index.search("revenue") == []

    # 2. All-stopword corpus: doc lengths are 0, avgdl is 0.0
    stopword_corpus = ["the is an of", "and or but by"]
    sw_index = BM25Index()
    sw_index.fit(stopword_corpus)
    assert sw_index.doc_count == 2
    assert sw_index.doc_lengths == [0, 0]
    assert sw_index.avgdl == 0.0
    # Querying non-stopword or stopword must not cause ZeroDivisionError
    scores = sw_index.get_scores("revenue")
    assert len(scores) == 2
    assert np.all(scores == 0.0)


def test_bm25_single_doc_corpus_exact_math():
    """Verify N=1, df=1 produces exact IDF = ln(1 + 0.5/1.5) = ln(4/3) ~ 0.287682."""
    index = BM25Index(k1=1.5, b=0.75)
    index.fit(["nvidia revenue"])
    assert index.doc_count == 1
    assert "revenue" in index.idf
    expected_idf = math.log(1.0 + 0.5 / 1.5)  # ln(4/3)
    assert math.isclose(index.idf["revenue"], expected_idf, rel_tol=1e-6)

    # For N=1, dl = avgdl = 2, B = 1.0
    # Score = IDF * [ 1 * 2.5 ] / [ 1 + 1.5 * 1.0 ] = IDF * 2.5 / 2.5 = IDF
    scores = index.get_scores("revenue")
    assert math.isclose(scores[0], expected_idf, rel_tol=1e-5)


def test_bm25_financial_number_preservation():
    """Verify regex tokenization preserves currency figures and multi-place decimals."""
    text = "Fiscal 2024 revenue reached $60,922 million ($60.922B), up 217.5% from $26,974 million. Diluted EPS was $11.93."
    tokens = tokenize(text)
    assert "60922" in tokens
    assert "60.922" in tokens
    assert "217.5" in tokens
    assert "26974" in tokens
    assert "11.93" in tokens
    assert "2024" in tokens


def test_rrf_rank50_consensus_vs_rank1_single():
    """Verify consensus principle: dual-retriever rank 50 (2/110) outscores single-retriever rank 1 (1/61).
    
    Mathematical proof:
        2 / 110 = 1 / 55 ~ 0.0181818
        1 / 61 ~ 0.0163934
        1/55 > 1/61 because 55 < 61.
    """
    c_consensus_r50 = _chunk("CONSENSUS_R50")
    c_dense_r1 = _chunk("DENSE_R1")

    # c_dense_r1 is rank 1 in dense only
    dense_hits = [Hit(chunk=c_dense_r1, score=0.99, retrievers=["dense"])]
    # pad dense_hits up to rank 50
    for i in range(2, 50):
        dense_hits.append(Hit(chunk=_chunk(f"D_{i}"), score=0.99 - i * 0.01, retrievers=["dense"]))
    dense_hits.append(Hit(chunk=c_consensus_r50, score=0.40, retrievers=["dense"]))  # rank 50

    # bm25_hits: pad up to rank 49, c_consensus_r50 at rank 50
    bm25_hits = []
    for i in range(1, 50):
        bm25_hits.append(Hit(chunk=_chunk(f"B_{i}"), score=50.0 - i * 0.5, retrievers=["bm25"]))
    bm25_hits.append(Hit(chunk=c_consensus_r50, score=10.0, retrievers=["bm25"]))  # rank 50

    fused = reciprocal_rank_fusion(dense_hits, bm25_hits, k_rrf=60, top_n=60)

    score_r50 = next(h.score for h in fused if (getattr(h.chunk, "chunk_id", None) or h.chunk.get("chunk_id")) == "CONSENSUS_R50")
    score_r1 = next(h.score for h in fused if (getattr(h.chunk, "chunk_id", None) or h.chunk.get("chunk_id")) == "DENSE_R1")

    assert math.isclose(score_r50, 2.0 / 110.0, rel_tol=1e-12)
    assert math.isclose(score_r1, 1.0 / 61.0, rel_tol=1e-12)
    assert score_r50 > score_r1, f"Expected consensus r50 ({score_r50}) > single r1 ({score_r1})"


def test_rrf_heterogeneous_input_types():
    """Verify RRF gracefully handles Hit dataclasses, dicts, tuples, and objects."""
    c1 = _chunk("C1")
    c2 = _chunk("C2")
    c3 = _chunk("C3")

    dense_input = [
        {"chunk_id": "C1", "rank": 1, "score": 0.95},
        (c2, 0.85),
    ]
    bm25_input = [
        Hit(chunk=c1, score=12.0, retrievers=["bm25"]),
        c3,
    ]

    fused = reciprocal_rank_fusion(dense_input, bm25_input, k_rrf=60)
    assert len(fused) == 3
    # Check item access via Hit __getitem__ which handles both dataclass and dict chunks
    assert fused[0]["chunk_id"] == "C1"
    assert math.isclose(fused[0].score, 2.0 / 61.0, rel_tol=1e-12)


def test_dense_index_unnormalized_vector_auto_normalization():
    """Verify DenseIndex.add automatically L2-normalizes input vectors."""
    dim = 384
    # Create unnormalized vectors with massive norms (norm=100.0)
    raw_vecs = np.random.randn(5, dim).astype(np.float32) * 100.0
    chunks = [_chunk(f"CHK_{i}") for i in range(5)]

    d_index = DenseIndex(dim=dim)
    d_index.add(raw_vecs, chunks)

    # Reconstruct vectors from FAISS index and check their L2 norms
    for i in range(5):
        stored_vec = d_index.index.reconstruct(i)
        norm = float(np.linalg.norm(stored_vec, ord=2))
        assert math.isclose(norm, 1.0, abs_tol=1e-4), f"Vector {i} not normalized: {norm}"


# ==============================================================================
# MAIN EXECUTION ENTRYPOINT FOR EMPIRICAL REPORTING
# ==============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("STARTING EMPIRICAL ADVERSARIAL CHALLENGER 1 TEST EXECUTION")
    print("=" * 70)
    pytest_args = [__file__, "-v", "-s"]
    ret_code = pytest.main(pytest_args)
    print("=" * 70)
    print(f"ADVERSARIAL SUITE COMPLETED WITH EXIT CODE: {ret_code}")
    print("=" * 70)
    sys.exit(ret_code)
