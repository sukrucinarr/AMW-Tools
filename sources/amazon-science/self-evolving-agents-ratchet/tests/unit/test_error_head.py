# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""_error_head — cluster-key signature for Python errors.

Previously the function returned the first line of the error string,
which for Python tracebacks is always ``Traceback (most recent call
last):``. Every traceback clustered into one bucket — useless signal.

The current implementation walks the traceback bottom-up for the
actual exception line (``NameError: foo is not defined``,
``IndexError: list index out of range``, etc.).
"""

from __future__ import annotations

from skillevo.capsule.query import _error_head
from skillevo.synthesizer.skill_synth import _error_head as _synth_error_head


def test_shared_between_query_and_synth():
    """query and synth must agree on what counts as the same error."""
    assert _error_head is _synth_error_head


def test_picks_exception_line_not_traceback_header():
    err = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 1, in <module>\n'
        "NameError: name 'foo' is not defined\n"
    )
    assert _error_head(err) == "NameError: name 'foo' is not defined"


def test_picks_last_exception_on_chained_traceback():
    """Chained tracebacks should still pick the final raised exception."""
    err = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 2, in <module>\n'
        "ValueError: original\n"
        "\n"
        "During handling of the above exception, another exception occurred:\n"
        "\n"
        "Traceback (most recent call last):\n"
        '  File "<string>", line 5, in <module>\n'
        "RuntimeError: wrapped\n"
    )
    assert _error_head(err) == "RuntimeError: wrapped"


def test_handles_bare_exception_without_message():
    err = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 1, in <module>\n'
        "AssertionError\n"
    )
    assert _error_head(err) == "AssertionError"


def test_distinct_error_types_cluster_separately():
    """This is the whole point: different error classes must produce
    different heads so they form different synth clusters."""
    a = _error_head(
        "Traceback (most recent call last):\n  File \"<x>\", line 1\nAssertionError\n"
    )
    b = _error_head(
        "Traceback (most recent call last):\n  File \"<x>\", line 1\n"
        "IndexError: list index out of range\n"
    )
    c = _error_head(
        "Traceback (most recent call last):\n  File \"<x>\", line 1\n"
        "NameError: name 'x' is not defined\n"
    )
    assert a != b != c
    # None of them is the useless traceback header.
    for h in (a, b, c):
        assert "Traceback" not in h


def test_falls_back_to_first_non_header_line_for_non_python_errors():
    """E.g. the MBPP runner emits plain strings like 'agent produced
    empty code' — no traceback. The extractor should pass these
    through unchanged (still useful as cluster keys)."""
    assert _error_head("agent produced empty code") == "agent produced empty code"


def test_caps_at_120_chars():
    long = "CustomError: " + "x" * 500
    head = _error_head(
        f"Traceback (most recent call last):\n  File \"<x>\", line 1\n{long}\n"
    )
    assert len(head) <= 120
    assert head.startswith("CustomError:")


def test_empty_and_none_inputs():
    assert _error_head(None) == ""
    assert _error_head("") == ""
    assert _error_head("   \n\n  ") == ""


def test_skips_indented_source_snippets():
    """Newer Python shows source snippets like '    return arr[5]' above
    the exception line — those shouldn't win the 'last line' contest."""
    err = (
        "Traceback (most recent call last):\n"
        '  File "<string>", line 3, in <module>\n'
        "    return arr[5]\n"
        "              ~~~^^^\n"
        "IndexError: list index out of range\n"
    )
    assert _error_head(err) == "IndexError: list index out of range"
