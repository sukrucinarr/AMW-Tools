"""Properties that can only be checked against a real model.

Marked `model` and skipped by default:

    pytest -m model

These are the load-bearing claims. If any of them regress, the numbers the
engine reports stop meaning what the README says they mean.
"""

import pytest

from ots.engine import (
    ANSWER_PREFILL,
    Choice,
    Noul,
    Score,
    SystemOneEngine,
)

pytestmark = pytest.mark.model

STATE = {"message": "My card was charged twice for order A-104. Please refund the duplicate."}


@pytest.fixture(scope="module")
def engine():
    return SystemOneEngine()


# --------------------------------------------------------------------------
# Answer labels
# --------------------------------------------------------------------------

def test_every_label_is_one_token_at_the_real_boundary(engine):
    """Checking a label in isolation is not enough: BPE merges across
    boundaries, so a label that is a single token alone can fuse with the
    characters before it and stop being the id we score."""
    prefill = engine._encode(ANSWER_PREFILL)
    for label in engine._one_letter + [str(d) for d in range(10)]:
        ids = engine._encode(ANSWER_PREFILL + label)
        assert ids[:-1] == prefill, f"{label!r} changed the tokenisation of the prefill"
        assert len(ids) == len(prefill) + 1, f"{label!r} is not one token at the boundary"


def test_the_merge_hazard_this_guards_against_is_real(engine):
    """Sanity-check the guard itself: after a boundary ending in a space, the
    same letter does merge. If this ever stops being true the guard is testing
    nothing."""
    ctx = "Answer: "
    ids_ctx = engine._encode(ctx)
    ids_both = engine._encode(ctx + "A")
    assert ids_both[: len(ids_ctx)] != ids_ctx or len(ids_both) != len(ids_ctx) + 1


# --------------------------------------------------------------------------
# The independence guarantee
# --------------------------------------------------------------------------

def test_an_answer_does_not_depend_on_the_other_questions_in_the_request(engine):
    """README and the diagrams state this as a correctness property, not a
    tendency. The cache is rewound after every question; if the rewind ever
    came up short, later answers would silently condition on earlier ones."""
    q = Noul(instructions="Does the customer request a refund?")
    alone = engine.evaluate(STATE, {"refund": q})["answers"]["refund"]["noul"]

    crowded = engine.evaluate(
        STATE,
        {
            "noise_a": Noul(instructions="Is this text about cricket?"),
            "refund": q,
            "noise_b": Score(instructions="How long is this?", criteria=["short", "long"]),
            "noise_c": Choice(instructions="Language?", criteria={"en": None, "fr": None}),
        },
    )["answers"]["refund"]["noul"]

    assert alone == crowded, "question answers are not independent"


def test_question_order_does_not_change_an_answer(engine):
    questions = {
        "a": Noul(instructions="Does the customer request a refund?"),
        "b": Noul(instructions="Is the customer angry?"),
    }
    forward = engine.evaluate(STATE, questions)["answers"]
    backward = engine.evaluate(STATE, dict(reversed(list(questions.items()))))["answers"]
    for key in questions:
        assert forward[key]["noul"] == backward[key]["noul"]


# --------------------------------------------------------------------------
# Typed output
# --------------------------------------------------------------------------

def test_choice_probabilities_are_a_distribution_over_exactly_the_given_options(engine):
    criteria = {"billing": "money", "technical": "bugs", "sales": "pricing"}
    answer = engine.evaluate(STATE, {"q": Choice(instructions="Which team?", criteria=criteria)})["answers"]["q"]
    assert set(answer["probabilities"]) == set(criteria)
    assert sum(answer["probabilities"].values()) == pytest.approx(1.0)
    assert answer["choice"] in criteria
    assert answer["choice"] == max(answer["probabilities"], key=answer["probabilities"].get)


def test_score_is_the_expectation_over_its_levels(engine):
    answer = engine.evaluate(
        STATE, {"q": Score(instructions="How urgent?", criteria=["low", "medium", "high"])}
    )["answers"]["q"]
    probs = answer["probabilities"]
    assert sum(probs.values()) == pytest.approx(1.0)
    expected = sum(int(k) * v for k, v in probs.items())
    assert answer["score"] == pytest.approx(expected)
    assert 0.0 <= answer["score"] <= len(probs) - 1


def test_raw_mass_is_reported_and_high_on_a_well_formed_question(engine):
    answer = engine.evaluate(STATE, {"q": Noul(instructions="Is this about a refund?")})["answers"]["q"]
    assert 0.0 <= answer["raw_mass"] <= 1.0
    assert answer["raw_mass"] > 0.9, "the answer format is not landing"


# --------------------------------------------------------------------------
# Budgets
# --------------------------------------------------------------------------

def test_oversized_state_is_rejected_before_any_gpu_work(engine, monkeypatch):
    import ots.engine as mod

    monkeypatch.setattr(mod, "MAX_STATE_TOKENS", 10)
    with pytest.raises(ValueError, match="state is"):
        engine.evaluate("word " * 500, {"q": Noul(instructions="?")})


def test_many_cheap_questions_are_admitted(engine):
    """Peak residency is state + the largest question, never the sum, because
    the cache is rewound between them. Summing would reject the fan-out this
    design exists to serve."""
    questions = {f"q{i}": Noul(instructions=f"Is this about topic {i}?") for i in range(60)}
    usage = engine.evaluate({"doc": "word " * 300}, questions)["usage"]
    assert usage["question_tokens"] > usage["state_tokens"]


def test_choice_beyond_the_label_alphabet_is_refused(engine):
    criteria = {f"opt{i}": None for i in range(engine.max_choice_options + 1)}
    with pytest.raises(ValueError, match="limit is"):
        engine.evaluate(STATE, {"q": Choice(instructions="?", criteria=criteria)})


def test_a_calibration_fitted_on_another_model_is_refused():
    from ots.engine import Calibration

    wrong = Calibration(noul_a=0.97, noul_b=-3.38, model="some-other-model")
    with pytest.raises(ValueError, match="fitted on"):
        SystemOneEngine(calibration=wrong)
