# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""YAML repair pass for the Synthesizer's LLM output.

The solver LLM commonly emits scalars like
    key_insight: "Ratio of A to B" means A/B
which YAML parses as a double-quoted scalar followed by unexpected
trailing text. ``_repair_embedded_quotes`` rewrites such lines to a
single-quoted scalar so the meaning survives. These tests pin the
exact shapes the MBPP+ synth run hit and the ones we must NOT touch.
"""

from __future__ import annotations

import yaml

from skillevo.synthesizer.skill_synth import _repair_embedded_quotes


def test_repair_key_value_with_embedded_quoted_phrase():
    broken = (
        "guidance:\n"
        "  key_insight: \"Ratio of A to B\" means A/B\n"
    )
    repaired = _repair_embedded_quotes(broken)
    # Must parse now.
    data = yaml.safe_load(repaired)
    assert data["guidance"]["key_insight"] == '"Ratio of A to B" means A/B'


def test_repair_list_item_with_embedded_quoted_phrase():
    broken = (
        "common_pitfalls:\n"
        "  - \"Ratio of zeros\" may mean zeros/total, not zeros/len\n"
    )
    repaired = _repair_embedded_quotes(broken)
    data = yaml.safe_load(repaired)
    assert data["common_pitfalls"] == [
        '"Ratio of zeros" may mean zeros/total, not zeros/len'
    ]


def test_repair_preserves_cleanly_quoted_scalar():
    # Fully quoted string — leave as-is.
    clean = 'description: "hello world"\n'
    assert _repair_embedded_quotes(clean) == clean


def test_repair_leaves_bare_values_alone():
    # No embedded quote at all — untouched.
    clean = "id: my_skill\nversion: 0.1.0\n"
    assert _repair_embedded_quotes(clean) == clean


def test_repair_skips_block_scalar_markers():
    # Block scalar indicator on a single line must not be mangled.
    src = (
        "key_insight: |\n"
        "  Ratio of A to B\n"
        "  means A/B\n"
    )
    assert _repair_embedded_quotes(src) == src


def test_repair_handles_single_quote_in_value():
    # Embedded single-quote must be doubled for the repaired form.
    broken = "description: don't use the \"bad\" pattern\n"
    repaired = _repair_embedded_quotes(broken)
    data = yaml.safe_load(repaired)
    assert data["description"] == 'don\'t use the "bad" pattern'


def test_repair_end_to_end_roundtrip_on_synth_failure_shape():
    # Reproduces the exact shape from logs/run_skill_loop_mbpp.log
    broken = (
        "id: ratio-convention\n"
        "name: ratio_convention\n"
        "version: 0.1.0\n"
        "guidance:\n"
        "  applies_when: Prompt asks for a \"ratio\" of zeros/ones/etc\n"
        "  key_insight: \"Ratio of A to B\" conventionally returns A/B\n"
        "  common_pitfalls:\n"
        "    - \"Ratio of zeros\" may mean zeros/total, not zeros/len\n"
    )
    repaired = _repair_embedded_quotes(broken)
    data = yaml.safe_load(repaired)
    assert '"ratio"' in data["guidance"]["applies_when"]
    assert '"Ratio of A to B"' in data["guidance"]["key_insight"]
    assert data["guidance"]["common_pitfalls"][0].startswith('"Ratio of zeros"')
