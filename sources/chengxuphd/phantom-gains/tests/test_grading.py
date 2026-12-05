"""Grader behaviour on the answer forms that actually appear in MATH generations.

These cases are the cheap half of grader validation: known-answer pairs where the right
verdict is not in doubt. They catch the failure mode that would quietly poison the
audit — a model that writes the same value in a different form (0.5 vs \\frac{1}{2})
being scored as having lost the problem, which the ledger would report as corruption.

The expensive half is `grading/validate.py`, which measures the error rate against hand
labels on real generations.
"""

from __future__ import annotations

import pytest

from ledger.grading.verify import extract_answer, extract_boxed, grade


class TestExtraction:
    def test_boxed_is_preferred(self):
        answer, method = extract_answer("blah \\boxed{42} done")
        assert (answer, method) == ("42", "boxed")

    def test_nested_braces_survive(self):
        """The reason extraction cannot be a regex: answers contain \\frac{a}{b}."""
        assert extract_boxed(r"so \boxed{\frac{1}{2}}") == r"\frac{1}{2}"
        assert extract_boxed(r"\boxed{\frac{\sqrt{3}}{2}}") == r"\frac{\sqrt{3}}{2}"

    def test_last_boxed_wins(self):
        assert extract_boxed(r"\boxed{1} then actually \boxed{2}") == "2"

    def test_unclosed_brace_yields_nothing(self):
        """A truncated generation must not produce a confident wrong answer."""
        assert extract_boxed(r"the answer is \boxed{\frac{1}{2") is None

    def test_falls_back_to_stated_answer(self):
        answer, method = extract_answer("Therefore the final answer is 17.")
        assert (answer, method) == ("17", "answer_is")

    def test_last_number_fallback_is_off_by_default(self):
        """Guessing the last number in truncated reasoning manufactures random flips.

        Random correctness is worse for this project than uniform strictness: it moves
        problems between checkpoints for no reason, which is exactly what the ledger
        counts. Measured at 78% of answers on the first pilot — it must be opt-in.
        """
        assert extract_answer("We compute 3 then 4 then 12") == (None, "none")
        assert extract_answer("We compute 3 then 4 then 12", allow_last_number=True) == (
            "12",
            "last_number",
        )

    def test_reports_when_nothing_was_found(self):
        assert extract_answer("I cannot solve this.") == (None, "none")


class TestEquivalence:
    @pytest.mark.parametrize(
        "predicted,gold",
        [
            ("42", "42"),
            (r"\frac{1}{2}", r"\frac{1}{2}"),
            (r"\frac{1}{2}", "0.5"),  # different form, same value
            ("0.50", "0.5"),
            (r"\dfrac{3}{4}", r"\frac{3}{4}"),
            (r"2\sqrt{3}", r"2\sqrt{3}"),
            (r"\text{even}", "even"),
            ("-7", "-7"),
        ],
    )
    def test_equivalent_forms_are_accepted(self, predicted, gold):
        assert grade(f"\\boxed{{{predicted}}}", gold).correct

    @pytest.mark.parametrize(
        "predicted,gold",
        [
            ("42", "43"),
            (r"\frac{1}{2}", r"\frac{1}{3}"),
            ("0.5", "5"),
            ("-7", "7"),
            ("even", "odd"),
        ],
    )
    def test_different_values_are_rejected(self, predicted, gold):
        assert not grade(f"\\boxed{{{predicted}}}", gold).correct

    def test_missing_answer_is_incorrect_not_an_error(self):
        result = grade("I gave up.", "42")
        assert result.correct is False
        assert result.extracted is None
        assert result.method == "none"

    def test_grader_never_raises_on_malformed_latex(self):
        """Generations at 0.6B produce plenty of broken LaTeX; it must score, not crash."""
        for junk in [r"\boxed{\frac{{{}}", r"\boxed{$$$}", r"\boxed{\\\\}", "\\boxed{}"]:
            assert grade(junk, "42").correct is False


def test_extraction_method_is_recorded_for_diagnosis():
    """Tracked because a drop in \\boxed usage would masquerade as corruption.

    If a checkpoint stops emitting \\boxed{}, its answers get found by weaker fallbacks
    or not at all, and accuracy falls for reasons that have nothing to do with
    capability. Recording the method makes that visible instead of silent.
    """
    assert grade(r"\boxed{4}", "4").method == "boxed"
    assert grade("The answer is 4", "4").method == "answer_is"
