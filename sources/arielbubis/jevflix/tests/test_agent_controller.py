import time

from movie_rec.agent_controller import AgentController, Constraints, UserConstraints, apply_hard_constraints
from movie_rec.data_loader import Movie
from movie_rec.jev_client import GORE_KEY, MATCH_EXISTS_KEY, RECOMMENDATION_KEY, RUNTIME_KEY, SPECIFIC_KEY
from movie_rec.llm_generator import System2Decision, TemplateGenerator
from tests.conftest import default_responder


def _movie(i, runtime=100, genres=(), keywords=()):
    return Movie(movie_id=i, title=f"M{i}", runtime=runtime, genres=list(genres), keywords=list(keywords))


def test_hard_constraints_runtime_and_gore():
    movies = [_movie(1, 90), _movie(2, 150), _movie(3, 80, genres=["Horror"]), _movie(4, 70, keywords=["gore"]), _movie(5, None)]
    kept = apply_hard_constraints(movies, Constraints(max_runtime=120, avoid_graphic=True))
    assert [m.movie_id for m in kept] == [1, 5]  # unknown runtime passes through
    kept = apply_hard_constraints(movies, Constraints())
    assert len(kept) == 5


def make_responder(*, confidence=0.9, runtime="under_120_min", gore=0.9, specific=0.9, match=0.9, winner_index=0):
    def responder(body):
        answers = default_responder(body)["answers"]
        if RUNTIME_KEY in body["questions"]:
            answers[RUNTIME_KEY] = {"type": "choice", "choice": runtime, "confidence": 0.95, "probabilities": {runtime: 0.95}}
            answers[GORE_KEY] = {"type": "noul", "noul": gore}
            answers[SPECIFIC_KEY] = {"type": "noul", "noul": specific}
        if RECOMMENDATION_KEY in body["questions"]:
            labels = list(body["questions"][RECOMMENDATION_KEY]["criteria"])
            win = labels[winner_index]
            rest = (1 - confidence) / max(1, len(labels) - 1)
            probs = {lbl: rest for lbl in labels}
            probs[win] = confidence
            answers[RECOMMENDATION_KEY] = {"type": "choice", "choice": win, "confidence": confidence, "probabilities": probs}
            answers[MATCH_EXISTS_KEY] = {"type": "noul", "noul": match}
        return {"model": "jev-latest", "answers": answers, "usage": {"input_tokens": 10, "output_tokens": 1}}

    return responder


def test_fast_path_high_confidence(index, make_jev):
    client, fake = make_jev(make_responder(confidence=0.92))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=50, max_options=250)
    rec = ctrl.recommend("fast sci-fi heist under two hours, nothing gory")
    assert rec.status == "recommended" and rec.path == "fast"
    assert rec.movie is not None and rec.movie.title in rec.message
    assert rec.confidence == 0.92
    assert rec.constraints.max_runtime == 120 and rec.constraints.avoid_graphic
    assert rec.candidates_retrieved == 50
    # every candidate offered to Jev respected the hard runtime cap
    offered = fake.requests[1]["questions"][RECOMMENDATION_KEY]["criteria"]
    assert len(offered) == rec.candidates_after_filter <= 50
    by_id = {m.movie_id: m for m in index.movies}
    for lbl in offered:
        m = by_id[int(lbl.removeprefix("movie_"))]
        assert m.runtime is None or m.runtime <= 120
        assert "Horror" not in m.genres
    assert len(fake.requests) == 2
    assert rec.timings.total_ms > 0 and len(rec.shortlist) == 5


def test_low_confidence_triggers_clarify_fallback(index, make_jev):
    client, _ = make_jev(make_responder(confidence=0.41, runtime="no_runtime_limit", gore=0.1))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=30)
    rec = ctrl.recommend("something good")
    assert rec.status == "clarify" and rec.path == "system2"
    assert rec.movie is None
    assert rec.constraints.max_runtime is None and not rec.constraints.avoid_graphic
    assert "?" in rec.message


def test_threshold_boundary_is_inclusive(index, make_jev):
    client, _ = make_jev(make_responder(confidence=0.80))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20, confidence_threshold=0.80)
    assert ctrl.recommend("x").path == "fast"
    client, _ = make_jev(make_responder(confidence=0.79))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20, confidence_threshold=0.80)
    assert ctrl.recommend("x").path == "system2"


def test_vague_request_goes_system2_even_when_confident(index, make_jev):
    client, _ = make_jev(make_responder(confidence=0.95, specific=0.1))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20)
    assert ctrl.recommend("recommend a movie").path == "system2"


def test_no_match_when_jev_says_nothing_fits(index, make_jev):
    client, _ = make_jev(make_responder(confidence=0.3, match=0.1))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20)
    rec = ctrl.recommend("a silent 1920s bollywood kaiju musical")
    assert rec.status == "no_match" and rec.path == "none"


def test_system2_can_recommend(index, make_jev):
    class PickFirst(TemplateGenerator):
        def system2_fallback(self, user_request, shortlist):
            movie, _ = shortlist[0]
            return System2Decision(action="recommend", movie_id=movie.movie_id, message=f"Go with {movie.title}.")

    client, _ = make_jev(make_responder(confidence=0.5))
    ctrl = AgentController(index, client, PickFirst(), retrieval_k=20)
    rec = ctrl.recommend("heist")
    assert rec.status == "recommended" and rec.path == "system2" and rec.movie is not None


def test_option_count_capped_even_with_large_k(index, make_jev):
    client, fake = make_jev(make_responder(runtime="no_runtime_limit", gore=0.0))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=300, max_options=250)
    ctrl.recommend("anything")
    assert len(fake.requests[1]["questions"][RECOMMENDATION_KEY]["criteria"]) == 250


def test_constraints_that_wipe_all_candidates_fall_back_to_unfiltered(index, make_jev):
    client, fake = make_jev(make_responder(runtime="under_90_min"))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=5)
    # force every retrieved candidate to violate the runtime cap
    original = [m.runtime for m in index.movies]
    for m in index.movies:
        m.runtime = 200
    try:
        rec = ctrl.recommend("short film")
        assert rec.candidates_after_filter == 5
    finally:
        for m, r in zip(index.movies, original):
            m.runtime = r


def test_pipeline_latency_budget_excluding_network(index, make_jev):
    client, _ = make_jev(make_responder())
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=100)
    start = time.perf_counter()
    rec = ctrl.recommend("action comedy")
    elapsed = (time.perf_counter() - start) * 1000
    assert rec.timings.retrieval_ms < 200
    assert elapsed < 2000


def test_user_constraints_override_jev_and_filter(index, make_jev):
    # Jev says no runtime limit + no gore aversion; user explicitly picks <=90 min, no gore, Comedy, rating >= 6
    client, fake = make_jev(make_responder(confidence=0.9, runtime="no_runtime_limit", gore=0.1, specific=0.1))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=100)
    uc = UserConstraints(max_runtime=90, avoid_graphic=True, genres=["Comedy"], min_rating=6.0)
    rec = ctrl.recommend("something funny", uc)
    assert rec.constraints.max_runtime == 90 and rec.constraints.avoid_graphic
    assert rec.constraints.genres == ["Comedy"] and rec.constraints.min_rating == 6.0
    assert rec.constraints.request_is_specific  # explicit criteria override the vague-request flag
    assert rec.path == "fast"
    by_id = {m.movie_id: m for m in index.movies}
    for lbl in fake.requests[1]["questions"][RECOMMENDATION_KEY]["criteria"]:
        m = by_id[int(lbl.removeprefix("movie_"))]
        assert (m.runtime is None or m.runtime <= 90) and "Comedy" in m.genres and (m.vote_average or 0) >= 6.0
    assert fake.requests[1]["state"]["user_selected_criteria"]["max_runtime"] == 90


def test_empty_user_constraints_is_noop(index, make_jev):
    client, fake = make_jev(make_responder())
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=20)
    rec = ctrl.recommend("heist", UserConstraints())
    assert rec.constraints.max_runtime == 120  # from Jev
    assert "user_selected_criteria" not in fake.requests[1]["state"]


def test_recommend_from_likes_excludes_seeds_and_sets_taste_state(index, make_jev):
    client, fake = make_jev(make_responder(confidence=0.9))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=30)
    seeds = [index.movies[0].movie_id, index.movies[1].movie_id]
    rec = ctrl.recommend_from_likes(seeds)
    assert rec.status == "recommended" and rec.path == "fast"
    assert rec.liked_titles == [index.movies[0].title, index.movies[1].title]
    assert rec.movie.movie_id not in seeds
    # no free text -> only ONE Jev call (no constraint parse); state carries liked films
    assert len(fake.requests) == 1
    body = fake.requests[0]
    assert "liked_movies" in body["state"] and len(body["state"]["liked_movies"]) == 2
    assert "user_request" not in body["state"]
    offered = body["questions"][RECOMMENDATION_KEY]["criteria"]
    assert all(int(lbl.removeprefix("movie_")) not in seeds for lbl in offered)
    assert "enjoy next" in body["questions"][RECOMMENDATION_KEY]["instructions"]
    assert rec.constraints.request_is_specific


def test_recommend_from_likes_with_note_parses_constraints(index, make_jev):
    client, fake = make_jev(make_responder(confidence=0.9, runtime="under_90_min"))
    ctrl = AgentController(index, client, TemplateGenerator(), retrieval_k=30)
    rec = ctrl.recommend_from_likes([index.movies[0].movie_id], extra_text="something shorter this time")
    assert len(fake.requests) == 2
    assert rec.constraints.max_runtime == 90
    assert fake.requests[1]["state"]["user_request"] == "something shorter this time"


def test_recommend_from_likes_unknown_ids(index, make_jev):
    client, _ = make_jev(make_responder())
    ctrl = AgentController(index, client, TemplateGenerator())
    import pytest

    with pytest.raises(ValueError):
        ctrl.recommend_from_likes([-1])
