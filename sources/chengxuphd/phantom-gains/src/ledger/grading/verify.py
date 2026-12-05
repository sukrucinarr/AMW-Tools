"""Answer extraction and equivalence checking for math problems.

This module is load-bearing in a way that is easy to underestimate. The whole project
counts problems that flip between correct and incorrect, so a grader that is wrong on
3% of outputs invents ~6 spurious flips per 200 problems — the same order of magnitude
as the real transition counts we intend to report. An unvalidated grader would make
every CLR number contestable, which is why `validate.py` measures its error rate
against hand labels before any sweep runs.

We wrap `math-verify` rather than hand-rolling equivalence: LaTeX normalisation,
fractions, intervals, and unit handling are a deep pit, and using a published grader
also means the audit's oracle is not a novel artifact we would have to defend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

# \boxed{...} is the MATH convention and the primary extraction target. The fallbacks
# below only fire when it is absent, which is itself worth counting: a model that stops
# emitting \boxed at later checkpoints would otherwise look like it had been corrupted.
_BOXED = re.compile(r"\\boxed\s*{")
_ANSWER_IS = re.compile(
    r"(?:final answer|answer)\s*(?:is|:)\s*\$?([^\n\.\$]+)", re.IGNORECASE
)


@dataclass(frozen=True, slots=True)
class GradeResult:
    correct: bool
    extracted: str | None
    gold: str
    method: str  # how the answer was located: "boxed" | "answer_is" | "last_number" | "none"


def extract_boxed(text: str) -> str | None:
    """Return the content of the last \\boxed{...}, honouring nested braces.

    A regex cannot do this correctly — answers routinely contain `\\frac{a}{b}` — so we
    scan for the final opening token and match braces by depth.
    """
    matches = list(_BOXED.finditer(text))
    if not matches:
        return None
    start = matches[-1].end()
    depth = 1
    for i in range(start, len(text)):
        char = text[i]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:i].strip()
    return None  # unclosed brace: usually a truncated generation


def extract_answer(text: str, *, allow_last_number: bool = False) -> tuple[str | None, str]:
    """Locate the model's final answer. Returns (answer, extraction method).

    `allow_last_number` is off by default, and that default is a substantive choice.
    Grabbing the last number in a completion that never stated an answer is a guess, and
    on truncated reasoning it is close to a random one. Random correctness is far more
    damaging to this project than systematic under-counting: a lottery-ticket grader
    flips problems between checkpoints for no reason, which is precisely the signal the
    ledger measures. Systematic strictness costs accuracy uniformly across checkpoints
    and mostly cancels in the transition counts.

    Measured on the first pilot: at a 192-token cap, 79% of Qwen3-0.6B completions
    truncated and **78% of answers came from `last_number`** — the audit would have been
    reading noise. Keep it off; watch the census to see how much is being lost.
    """
    boxed = extract_boxed(text)
    if boxed is not None:
        return boxed, "boxed"

    match = _ANSWER_IS.search(text)
    if match:
        return match.group(1).strip().rstrip("."), "answer_is"

    if allow_last_number:
        numbers = re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", text)
        if numbers:
            return numbers[-1], "last_number"

    return None, "none"


@lru_cache(maxsize=1)
def _math_verify():
    """Import lazily so the ledger and its tests stay dependency-free."""
    from math_verify import parse, verify  # type: ignore[import-not-found]

    return parse, verify


def answers_equivalent(predicted: str, gold: str) -> bool:
    """Symbolic equivalence via math-verify, with a normalised string fallback."""
    if predicted is None:
        return False
    try:
        parse, verify = _math_verify()
        return bool(verify(parse(f"${gold}$"), parse(f"${predicted}$")))
    except Exception:
        # math-verify raises on some malformed generations; a normalised string
        # comparison is a strictly conservative fallback (it can only miss matches,
        # never invent them).
        return _normalise(predicted) == _normalise(gold)


def _normalise(value: str) -> str:
    value = value.strip().strip("$").replace(" ", "").replace("\\!", "").replace("\\,", "")
    value = value.replace("\\left", "").replace("\\right", "")
    value = re.sub(r"\\text\s*{([^}]*)}", r"\1", value)
    value = re.sub(r"\\d?frac\s*{([^}]*)}\s*{([^}]*)}", r"\1/\2", value)
    value = value.rstrip(".").lstrip("0") or "0"
    return value.lower()


def grade(output: str, gold: str, *, allow_last_number: bool = False) -> GradeResult:
    """Grade one generation against the gold answer."""
    extracted, method = extract_answer(output, allow_last_number=allow_last_number)
    correct = extracted is not None and answers_equivalent(extracted, gold)
    return GradeResult(correct=correct, extracted=extracted, gold=gold, method=method)
