# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Unit tests for Critic YAML parser: 4-way attribution + legacy bool fallback."""

from __future__ import annotations

from skillevo.core.types import Attribution, Confidence
from skillevo.engine.critic import _parse_verdict_yaml


def test_parse_new_schema_helped_high():
    p = _parse_verdict_yaml(
        "attribution: helped\n"
        "confidence: high\n"
        "pattern: edge-case-guard\n"
        "reason: guidance pointed the solver at empty-input handling.\n"
    )
    assert p.attribution == Attribution.HELPED
    assert p.confidence == Confidence.HIGH
    assert p.pattern == "edge-case-guard"
    assert "empty-input" in p.reason


def test_parse_new_schema_inapplicable():
    p = _parse_verdict_yaml(
        "attribution: inapplicable\n"
        "confidence: medium\n"
        "pattern: mis-routed\n"
        "reason: router picked sliding-window for a string-match task.\n"
    )
    assert p.attribution == Attribution.INAPPLICABLE
    assert p.confidence == Confidence.MEDIUM


def test_parse_legacy_helped_bool_true():
    # Pre-schema-change verdict: `helped: true` + `verdict:` text.
    p = _parse_verdict_yaml(
        "helped: true\n"
        "pattern: legacy-bool\n"
        "verdict: the skill helped.\n"
    )
    assert p.attribution == Attribution.HELPED
    assert p.confidence == Confidence.LOW  # default when missing
    assert p.pattern == "legacy-bool"
    assert "skill helped" in p.reason


def test_parse_legacy_helped_bool_false():
    p = _parse_verdict_yaml(
        "helped: false\n"
        "pattern: legacy-fail\n"
        "verdict: bad guidance.\n"
    )
    assert p.attribution == Attribution.HURT
    assert p.confidence == Confidence.LOW


def test_parse_unknown_attribution_degrades_safely():
    # LLM output violating schema must NOT crash — becomes UNKNOWN.
    p = _parse_verdict_yaml(
        "attribution: maybe\n"
        "confidence: unsure\n"
        "pattern: p\n"
        "reason: r\n"
    )
    assert p.attribution == Attribution.UNKNOWN
    assert p.confidence == Confidence.LOW


def test_parse_garbage_text_returns_parse_error():
    p = _parse_verdict_yaml("this is not yaml at all: : : {")
    # Empty/unparseable → all defaults, pattern="parse-error".
    assert p.attribution == Attribution.UNKNOWN
    assert p.confidence == Confidence.LOW
    assert p.pattern == "parse-error"


def test_parse_fenced_yaml():
    p = _parse_verdict_yaml(
        "```yaml\n"
        "attribution: hurt\n"
        "confidence: high\n"
        "pattern: fragile\n"
        "reason: steered toward a solution that breaks on unicode.\n"
        "```"
    )
    assert p.attribution == Attribution.HURT
    assert p.confidence == Confidence.HIGH
