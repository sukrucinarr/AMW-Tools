import pytest
from pydantic import ValidationError

from movie_rec.jev_client import (
    MAX_CHOICE_OPTIONS,
    RECOMMENDATION_KEY,
    ChoiceAnswer,
    ChoiceQuestion,
    JevError,
    JevResponse,
    NoulAnswer,
    ScoreQuestion,
    build_constraint_request,
    build_recommendation_request,
    candidate_label,
    parse_candidate_label,
)
from tests.conftest import default_responder


def test_choice_rejects_more_than_255_options():
    with pytest.raises(ValidationError):
        ChoiceQuestion(criteria={f"o{i}": None for i in range(MAX_CHOICE_OPTIONS + 1)})
    ChoiceQuestion(criteria={f"o{i}": None for i in range(MAX_CHOICE_OPTIONS)})  # boundary ok


def test_choice_rejects_empty():
    with pytest.raises(ValidationError):
        ChoiceQuestion(criteria={})


def test_score_level_bounds():
    with pytest.raises(ValidationError):
        ScoreQuestion(criteria=["only one"])
    ScoreQuestion(criteria=["bad", "ok", "great"])


def test_recommendation_payload_never_exceeds_limit(catalog):
    req = build_recommendation_request("anything", catalog[:1000], max_options=250)
    payload = req.model_dump(mode="json", exclude_none=True)
    options = payload["questions"][RECOMMENDATION_KEY]["criteria"]
    assert len(options) == 250 <= 255
    assert all(k.startswith("movie_") for k in options)
    assert payload["model"] == "jev-latest"
    assert payload["state"] == {"user_request": "anything"}


def test_recommendation_payload_wire_shape(catalog):
    payload = build_recommendation_request("q", catalog[:3]).model_dump(mode="json", exclude_none=True)
    q = payload["questions"][RECOMMENDATION_KEY]
    assert q["type"] == "choice"
    assert isinstance(q["instructions"], str)
    label = candidate_label(catalog[0])
    assert catalog[0].title in q["criteria"][label]
    assert parse_candidate_label(label) == catalog[0].movie_id


def test_constraint_payload_has_all_three_primitives():
    payload = build_constraint_request("short and not gory").model_dump(mode="json", exclude_none=True)
    types = {q["type"] for q in payload["questions"].values()}
    assert types == {"choice", "noul"}
    noul = payload["questions"]["avoid_graphic_content"]
    assert set(noul["criteria"]) == {"true", "false"}


def test_response_parsing_and_accessors():
    resp = JevResponse.model_validate(
        {
            "model": "jev-latest",
            "answers": {
                "recommendation": {"type": "choice", "choice": "movie_1", "confidence": 0.93,
                                   "probabilities": {"movie_1": 0.93, "movie_2": 0.07}},
                "flag": {"noul": 0.81},  # missing type -> inferred
                "quality": {"score": 2.4, "confidence": 0.7, "legend": {"0": "bad"}, "probabilities": {"0": 0.1}},
            },
            "usage": {"input_tokens": 100, "output_tokens": 3},
        }
    )
    c = resp.choice("recommendation")
    assert isinstance(c, ChoiceAnswer) and c.choice == "movie_1" and c.confidence == pytest.approx(0.93)
    assert c.top_n(1) == [("movie_1", 0.93)]
    assert isinstance(resp.noul("flag"), NoulAnswer) and resp.noul("flag").is_yes
    assert resp.score("quality").score == pytest.approx(2.4)
    with pytest.raises(TypeError):
        resp.noul("recommendation")


def test_response_rejects_out_of_range_confidence():
    with pytest.raises(ValidationError):
        JevResponse.model_validate({"answers": {"x": {"type": "choice", "choice": "a", "confidence": 1.5}}})


def test_client_sends_expected_request(make_jev, catalog):
    client, fake = make_jev()
    req = build_recommendation_request("heist", catalog[:10])
    resp = client.send(req)
    assert resp.choice(RECOMMENDATION_KEY).choice == candidate_label(catalog[0])
    assert resp.latency_ms >= 0
    sent = fake.requests[0]
    assert set(sent) == {"model", "state", "questions"}
    assert len(sent["questions"][RECOMMENDATION_KEY]["criteria"]) == 10


def test_client_retries_on_429_then_succeeds(make_jev, catalog, monkeypatch):
    monkeypatch.setattr("movie_rec.jev_client.time.sleep", lambda _: None)
    client, fake = make_jev()
    fake.status_sequence = [429, 529]
    resp = client.send(build_recommendation_request("x", catalog[:2]))
    assert len(fake.requests) == 3
    assert RECOMMENDATION_KEY in resp.answers


def test_client_does_not_retry_422(make_jev, catalog):
    client, fake = make_jev()
    fake.status_sequence = [422]
    with pytest.raises(JevError) as exc:
        client.send(build_recommendation_request("x", catalog[:2]))
    assert exc.value.status_code == 422
    assert len(fake.requests) == 1


def test_client_requires_key():
    with pytest.raises(ValueError):
        from movie_rec.jev_client import JevClient

        JevClient(api_key="")


def test_default_responder_is_schema_valid(catalog):
    body = build_recommendation_request("x", catalog[:5]).model_dump(mode="json", exclude_none=True)
    JevResponse.model_validate(default_responder(body))
