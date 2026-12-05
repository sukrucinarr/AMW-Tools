from movie_rec.agent_controller import AgentController
from movie_rec.evaluate import (
    EvalQuery,
    SystemResult,
    build_query_set,
    format_table,
    load_query_set,
    regex_constraints,
    run_jev_pipeline,
    run_retrieval_only,
    run_retrieval_regex,
    save_query_set,
    summarize,
)
from movie_rec.llm_generator import TemplateGenerator
from tests.test_agent_controller import make_responder


def test_query_set_is_deterministic_and_valid(catalog):
    a = build_query_set(catalog, n=20, seed=1)
    b = build_query_set(catalog, n=20, seed=1)
    assert [q.query for q in a] == [q.query for q in b]
    assert len(a) == 20 and len({q.target_id for q in a}) == 20
    by_id = {m.movie_id: m for m in catalog}
    for q in a:
        target = by_id[q.target_id]
        # target must satisfy its own constraints, else the eval is unwinnable
        assert q.max_runtime is None or target.runtime <= q.max_runtime
        assert q.target_title == target.title
        assert q.query.endswith(".")


def test_query_set_roundtrip(catalog, tmp_path):
    qs = build_query_set(catalog, n=5)
    save_query_set(qs, tmp_path / "q.jsonl")
    assert load_query_set(tmp_path / "q.jsonl") == qs


def test_regex_constraints():
    assert regex_constraints("a heist film under 120 minutes").max_runtime == 120
    assert regex_constraints("something short, 90 minutes tops").max_runtime == 90
    assert regex_constraints("comedy under two hours").max_runtime == 120
    assert regex_constraints("no longer than an hour and a half").max_runtime == 90
    assert regex_constraints("under two and a half hours").max_runtime == 150
    assert regex_constraints("epic drama").max_runtime is None
    assert regex_constraints("thriller, nothing too gory").avoid_graphic
    assert regex_constraints("no gore please").avoid_graphic
    assert not regex_constraints("violent action").avoid_graphic


def test_baselines_run_and_detect_violations(index):
    q = EvalQuery(query="pirates caribbean adventure under 90 minutes", target_id=285, target_title="x", max_runtime=90)
    a = run_retrieval_only(index, q, k=20)
    b = run_retrieval_regex(index, q, k=20)
    assert a.system == "A_retrieval_only" and len(a.top5_ids) == 5
    assert b.system == "B_retrieval_regex"
    by_id = {m.movie_id: m for m in index.movies}
    # regex baseline never returns a runtime violator when any candidate passes
    assert by_id[b.top1_id].runtime is None or by_id[b.top1_id].runtime <= 90 or not b.violated


def test_jev_pipeline_result_uses_controller(index, make_jev):
    client, _ = make_jev(make_responder(confidence=0.9, runtime="no_runtime_limit", gore=0.0))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20)
    target = index.movies[0]
    q = EvalQuery(query=target.text_for_embedding[:200], target_id=target.movie_id, target_title=target.title)
    r = run_jev_pipeline(ctrl, index, q)
    assert r.system == "C_retrieval_jev" and r.path == "fast" and r.confidence == 0.9
    assert r.top1_id in r.top5_ids and len(r.top5_ids) == 5
    assert r.jev_input_tokens == 20  # 10 per mocked call x 2 calls


def test_summarize_and_table():
    rs = [
        SystemResult(system="X", query="q", target_id=1, top1_id=1, top5_ids=[1], latency_ms=10, violated=False, path="fast", confidence=0.9),
        SystemResult(system="X", query="q", target_id=2, top1_id=3, top5_ids=[3, 2], latency_ms=30, violated=True, path="system2", confidence=0.5),
    ]
    s = summarize(rs)
    assert s.hit_at_1 == 0.5 and s.hit_at_5 == 1.0 and s.constraint_violation_rate == 0.5
    assert s.mean_latency_ms == 20 and s.fast_path_rate == 0.5 and s.mean_confidence == 0.7
    table = format_table([s])
    assert "hit@1" in table and "50.0%" in table


def test_base_title_strips_sequel_markers():
    from movie_rec.evaluate import base_title

    assert base_title("Scream 3") == "scream"
    assert base_title("The Hangover Part II") == "the hangover"
    assert base_title("Nanny McPhee and the Big Bang") == "nanny mcphee"
    assert base_title("Nanny McPhee") == "nanny mcphee"
    assert base_title("Mad Max: Fury Road") == "mad max"
    assert base_title("Room") == "room"
    assert base_title("Se7en") == "se7en"


def test_classify_miss_buckets():
    from movie_rec.data_loader import Movie
    from movie_rec.evaluate import classify_miss

    target = Movie(movie_id=1, title="Nanny McPhee and the Big Bang", keywords=["nanny", "children", "fantasy"])
    twin = Movie(movie_id=2, title="Nanny McPhee", keywords=["nanny", "children", "magic"])
    other = Movie(movie_id=3, title="Up", keywords=["balloon", "old man"])
    q = "Looking for a comedy fantasy movie about fantasy, children, nanny, under two hours."
    assert classify_miss(q, target, twin, [2, 1]) == "twin"
    assert classify_miss(q, target, other, [3, 1, 4]) == "near"
    assert classify_miss(q, target, other, [3, 4, 5, 6, 1]) == "blind"
    # keyword overlap alone (different titles) also counts as twin
    lookalike = Movie(movie_id=4, title="Mary Poppins", keywords=["nanny", "children"])
    assert classify_miss(q, target, lookalike, [4, 5, 6, 1]) == "twin"
    # natural query: no ' about ' segment -> same base title still counts, otherwise catalog keyword overlap
    assert classify_miss("a nanny film", target, twin, [2]) == "twin"
    assert classify_miss("a nanny film", target, other, [3, 4, 5, 6]) == "blind"


def test_distinctive_query_set_avoids_common_keywords_and_twins(catalog):
    from movie_rec.evaluate import base_title, query_keywords
    from collections import Counter

    df = Counter(k.lower() for m in catalog for k in m.keywords)
    bases = Counter(base_title(m.title) for m in catalog)
    qs = build_query_set(catalog, n=20, seed=3, distinctive=True, max_keyword_df=20)
    assert len(qs) == 20
    by_id = {m.movie_id: m for m in catalog}
    for q in qs:
        assert bases[base_title(by_id[q.target_id].title)] == 1
        for k in query_keywords(q.query):
            assert df[k] <= 20, (q.query, k, df[k])


def test_short_summary_includes_keywords(catalog):
    avatar = next(m for m in catalog if m.title == "Avatar")
    s = avatar.short_summary()
    assert "Keywords: " in s and "culture clash" in s and "Starring: Sam Worthington" in s
