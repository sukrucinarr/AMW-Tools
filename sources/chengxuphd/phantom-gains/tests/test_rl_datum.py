"""Alignment of the policy-gradient training datum.

`TinkerTrainer._build_rl_datum` is the one place in the project where an off-by-one is
both easy to write and invisible in the results: a misaligned advantage vector still
trains, still reports a loss, and simply credits the wrong tokens. The Tinker
`importance_sampling` loss takes inputs `all[:-1]` and targets `all[1:]`, so every
per-target array must be the per-token array with its first element dropped, and prompt
positions must carry advantage zero because there is no separate mask input.

These tests build the datum without touching the network: the trainer is constructed
through `__new__` so no Tinker client is created, and only the pure tokenisation and
alignment logic is exercised.
"""

from __future__ import annotations

import pytest

from ledger.backends.tinker_trainer import TinkerTrainer


class FakeTokenizer:
    """Deterministic stand-in: one token per character, no special tokens."""

    def encode(self, text: str) -> list[int]:
        return [ord(c) for c in text]

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True,
                            enable_thinking=False):
        return messages[0]["content"]


class FakeTinker:
    """Captures what would have been sent, instead of sending it."""

    class ModelInput:
        def __init__(self, ints):
            self.ints = list(ints)

        @classmethod
        def from_ints(cls, ints):
            return cls(ints)

    class Datum:
        def __init__(self, model_input, loss_fn_inputs):
            self.model_input = model_input
            self.loss_fn_inputs = loss_fn_inputs


@pytest.fixture()
def trainer() -> TinkerTrainer:
    t = TinkerTrainer.__new__(TinkerTrainer)
    t._tinker = FakeTinker
    t.tokenizer = FakeTokenizer()
    t.max_tokens_per_datum = 2048
    return t


def test_arrays_are_left_shifted_and_equal_length(trainer):
    datum, n_tokens = trainer._build_rl_datum("ab", [10, 11, 12], [-0.5, -0.25, -0.1], 1.0)

    inputs = datum.model_input.ints
    targets = datum.loss_fn_inputs["target_tokens"]
    logprobs = datum.loss_fn_inputs["logprobs"]
    advantages = datum.loss_fn_inputs["advantages"]

    assert n_tokens == 5  # 2 prompt + 3 completion
    assert len(inputs) == len(targets) == len(logprobs) == len(advantages) == 4
    # Targets are the sequence shifted by one, so the last token is predicted and the
    # first is only ever an input.
    assert targets == [ord("b"), 10, 11, 12]
    assert inputs == [ord("a"), ord("b"), 10, 11]


def test_prompt_positions_carry_no_advantage_and_no_logprob(trainer):
    datum, _ = trainer._build_rl_datum("ab", [10, 11, 12], [-0.5, -0.25, -0.1], 2.0)

    # Target index 0 is the second prompt token: not an action, so no credit.
    assert datum.loss_fn_inputs["advantages"] == [0.0, 2.0, 2.0, 2.0]
    assert datum.loss_fn_inputs["logprobs"] == [0.0, -0.5, -0.25, -0.1]


def test_completion_truncated_away_yields_no_datum(trainer):
    trainer.max_tokens_per_datum = 2  # the prompt alone fills the budget
    datum, n_tokens = trainer._build_rl_datum("ab", [10, 11], [-0.5, -0.25], 1.0)
    assert datum is None and n_tokens == 0


def test_cap_truncates_every_array_consistently(trainer):
    trainer.max_tokens_per_datum = 4
    datum, n_tokens = trainer._build_rl_datum("ab", [10, 11, 12, 13], [-1.0, -2.0, -3.0, -4.0], 1.0)
    assert n_tokens == 4
    lengths = {len(datum.loss_fn_inputs[key])
               for key in ("target_tokens", "logprobs", "advantages")}
    assert lengths == {3}
    assert datum.loss_fn_inputs["advantages"] == [0.0, 1.0, 1.0]


def test_zero_advantage_group_contributes_nothing(trainer):
    """A rollout with no advantage would only add a zero gradient and a billed token."""
    datum, n_tokens = trainer._build_rl_datum("ab", [10, 11], [-0.5, -0.25], 0.0)
    assert datum is None and n_tokens == 0
