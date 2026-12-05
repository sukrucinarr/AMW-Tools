import numpy as np

from movie_rec.vector_index import HashingEmbedder, MovieVectorIndex


def test_build_and_retrieve(index):
    result = index.retrieve_top_k("Avatar alien Pandora marine", k=5)
    assert len(result.candidates) == 5
    assert result.candidates[0].rank == 1
    assert result.candidates[0].movie.title == "Avatar"
    scores = [c.score for c in result.candidates]
    assert scores == sorted(scores, reverse=True)
    assert result.latency_ms >= 0


def test_k_is_clamped(index):
    result = index.retrieve_top_k("anything", k=10_000)
    assert len(result.candidates) == len(index.movies)


def test_embeddings_are_unit_norm(index):
    norms = np.linalg.norm(index.embeddings, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


def test_save_and_load_roundtrip(small_catalog, tmp_path):
    built = MovieVectorIndex(small_catalog, HashingEmbedder()).build()
    built.save(tmp_path)
    loaded = MovieVectorIndex.load(tmp_path, HashingEmbedder())
    assert len(loaded.movies) == len(small_catalog)
    a = built.retrieve_top_k("pirates caribbean", k=3).candidates
    b = loaded.retrieve_top_k("pirates caribbean", k=3).candidates
    assert [c.movie.movie_id for c in a] == [c.movie.movie_id for c in b]


def test_load_or_build_uses_cache(small_catalog, tmp_path):
    first = MovieVectorIndex.load_or_build(tmp_path, small_catalog, HashingEmbedder())
    assert (tmp_path / "movies.faiss").exists()
    second = MovieVectorIndex.load_or_build(tmp_path, small_catalog, HashingEmbedder())
    assert np.array_equal(first.embeddings, second.embeddings)


def test_load_or_build_rebuilds_when_text_changes(small_catalog, tmp_path):
    MovieVectorIndex.load_or_build(tmp_path, small_catalog, HashingEmbedder())
    changed = [m.model_copy(update={"text_for_embedding": m.text_for_embedding + " extra"}) for m in small_catalog]
    rebuilt = MovieVectorIndex.load_or_build(tmp_path, changed, HashingEmbedder())
    assert rebuilt.movies[0].text_for_embedding.endswith(" extra")


def test_bm25_exact_noun_match():
    from movie_rec.vector_index import BM25Index

    docs = ["a heist on a train with a zip line escape", "romantic comedy in paris", "red hair woman runs through the subway"]
    bm = BM25Index(docs)
    assert bm.search("zip line", k=3)[0][0] == 0
    assert bm.search("red hair subway", k=3)[0][0] == 2
    assert bm.search("nothing matches xyzzy", k=3) == []


def test_rrf_rewards_agreement():
    from movie_rec.vector_index import reciprocal_rank_fusion

    fused = reciprocal_rank_fusion([[1, 2, 3], [3, 1, 4]], k=4)
    ids = [i for i, _ in fused]
    assert ids[0] in (1, 3) and set(ids[:2]) == {1, 3}  # appear in both lists
    assert ids.index(2) > ids.index(3)


def test_retrieval_modes(index):
    q = "Avatar alien Pandora marine"
    dense = index.retrieve_top_k(q, k=10, mode="dense")
    sparse = index.retrieve_top_k(q, k=10, mode="bm25")
    hybrid = index.retrieve_top_k(q, k=10, mode="hybrid")
    assert sparse.candidates[0].movie.title == "Avatar"
    assert hybrid.candidates[0].movie.title == "Avatar"
    assert len(hybrid.candidates) == 10
    hybrid_ids = {c.movie.movie_id for c in hybrid.candidates}
    dense_ids = {c.movie.movie_id for c in dense.candidates}
    sparse_ids = {c.movie.movie_id for c in sparse.candidates}
    assert hybrid_ids <= dense_ids | sparse_ids


def test_retrieve_similar_to_excludes_seeds(index):
    seeds = [index.movies[0].movie_id, index.movies[5].movie_id]
    for mode in ("dense", "bm25", "hybrid"):
        res = index.retrieve_similar_to(seeds, k=15, mode=mode)
        ids = [c.movie.movie_id for c in res.candidates]
        assert len(ids) == 15 and not (set(ids) & set(seeds)), mode
        assert len(set(ids)) == 15
    assert res.query.startswith("similar to: ")


def test_find_by_title(index):
    assert index.find_by_title("avatar").title == "Avatar"
    assert index.find_by_title("nope not a film") is None
