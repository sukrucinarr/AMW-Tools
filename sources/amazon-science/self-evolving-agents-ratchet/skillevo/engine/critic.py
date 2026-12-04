# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Verbal critic: judge the skill that was applied to a task.

The critic ONLY runs on capsules where a skill was actually applied;
no-skill capsules get a consistent skipped-shape Verdict written
directly without an LLM call. That keeps the prompt focused on the
one question that matters — "did the skill help?" — and avoids
asking the LLM to pretend-evaluate a null skill.

Reads a Capsule (task, inputs, emitted code/patch, grader outcome) +
the applied Skill, and writes a Verdict — a short natural-language
explanation of whether the skill helped or hurt, plus a one-phrase
pattern label. Evidence (= append-only Verdict log) replaces the
scalar `#used/#success/#failed` counters as the Synthesizer's input.

On LLM failure the critic falls back to a deterministic verdict
derived from the grader outcome so the loop keeps making progress;
evidence is thinner but the row still lands.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import yaml

from skillevo.core.config import Config, get_config
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.types import (
    Attribution,
    Capsule,
    Confidence,
    Skill,
    Verdict,
)
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.prompts import PROMPTS
from skillevo.observability.logger import get_logger

logger = get_logger("engine.critic")


@dataclass
class Critic:
    llm: LLMClient | None = None
    cfg: Config | None = None

    def __post_init__(self):
        if self.llm is None:
            self.llm = get_llm_client()
        if self.cfg is None:
            self.cfg = get_config()

    def judge(
        self,
        capsule: Capsule,
        *,
        skill: Skill | None,
        round_idx: int = -1,
    ) -> Verdict:
        # No skill → skip the LLM. The verdict is a bookkeeping row
        # with a consistent "no-skill" shape so downstream consumers
        # (MetaSynthesizer, plotting) can filter it out cleanly.
        if skill is None:
            return Verdict(
                task_id=capsule.task_id,
                skill_id=NO_SKILL_SENTINEL,
                round_idx=round_idx,
                outcome=capsule.outcome,
                verdict_text="no skill applied; critic skipped",
                attribution=Attribution.UNKNOWN,
                confidence=Confidence.LOW,
                pattern="no-skill",
            )

        try:
            tpl = PROMPTS["critic_verdict"]
            user = tpl["user"].format(
                task_prompt=_shorten(_task_prompt(capsule), 2000),
                guidance=_shorten(_guidance_text(skill), 1500),
                emitted=_shorten(_emitted(capsule), 1500),
                outcome=capsule.outcome.value,
                error=_shorten(capsule.error or "", 600),
            )
            resp = self.llm.complete(
                user, system=tpl["system"], temperature=self.cfg.temp_critic
            )
            parsed = _parse_verdict_yaml(resp.text)
        except Exception as exc:  # noqa: BLE001 — critic boundary
            logger.warning("critic LLM failed: %s", exc)
            return _fallback_verdict(
                capsule, skill_id=skill.id, round_idx=round_idx
            )
        return Verdict(
            task_id=capsule.task_id,
            skill_id=skill.id,
            round_idx=round_idx,
            outcome=capsule.outcome,
            verdict_text=parsed.reason,
            attribution=parsed.attribution,
            confidence=parsed.confidence,
            pattern=parsed.pattern,
        )


# ---------------------------------------------------------------- helpers


def _task_prompt(capsule: Capsule) -> str:
    inputs = capsule.inputs or {}
    return (
        inputs.get("prompt")
        or inputs.get("problem_statement")
        or inputs.get("description")
        or ""
    )


def _guidance_text(skill: Skill | None) -> str:
    if skill is None:
        return ""
    g = skill.guidance
    parts = []
    if g.applies_when:
        parts.append(f"Applies when: {g.applies_when}")
    if g.key_insight:
        parts.append(f"Key insight: {g.key_insight}")
    if g.common_pitfalls:
        parts.append("Common pitfalls: " + "; ".join(g.common_pitfalls))
    if g.verify_before_returning:
        parts.append(f"Verify: {g.verify_before_returning}")
    return "\n".join(parts)


def _emitted(capsule: Capsule) -> str:
    out = capsule.output or {}
    if isinstance(out, dict):
        return str(out.get("code") or out.get("patch") or "")
    return str(out)


def _shorten(text: str, n: int) -> str:
    if not text:
        return ""
    return text if len(text) <= n else text[: n - 3] + "..."


def _fallback_verdict(
    capsule: Capsule, *, skill_id: str, round_idx: int
) -> Verdict:
    """Deterministic verdict when the critic LLM call fails.

    Grader outcome alone can't attribute — a FAIL could be the skill's
    fault, or completely unrelated. Record the row for bookkeeping but
    with ``attribution=NEUTRAL`` at ``confidence=LOW`` so downstream
    consumers don't treat it as evidence of harm. Pollution-free by
    design: a silent LLM outage won't feed retirement decisions.
    """
    text = (
        f"skill applied; grader={capsule.outcome.value} "
        f"(critic LLM unavailable — attribution withheld)"
    )
    return Verdict(
        task_id=capsule.task_id,
        skill_id=skill_id,
        round_idx=round_idx,
        outcome=capsule.outcome,
        verdict_text=text,
        attribution=Attribution.NEUTRAL,
        confidence=Confidence.LOW,
        pattern="critic-unavailable",
    )


_FENCE_RE = re.compile(
    r"```(?:ya?ml)?\s*\n(.*?)```", flags=re.DOTALL | re.IGNORECASE
)


@dataclass
class _ParsedVerdict:
    attribution: Attribution
    confidence: Confidence
    pattern: str
    reason: str


def _parse_verdict_yaml(text: str) -> _ParsedVerdict:
    """Extract the 4-field verdict from the LLM's YAML response.

    Accepts both the new schema (``attribution`` + ``confidence`` +
    ``reason``) and the legacy shape (``helped`` + ``verdict``) so a
    mid-round prompt rollout doesn't lose evidence. Unknown values for
    either enum field collapse to UNKNOWN / LOW instead of raising —
    the verdict is soft-discarded from retirement math but still
    retained for audit.
    """
    fallback = _ParsedVerdict(
        attribution=Attribution.UNKNOWN,
        confidence=Confidence.LOW,
        pattern="parse-error",
        reason=(text or "").strip()[:600],
    )
    t = text or ""
    m = _FENCE_RE.search(t)
    if m:
        t = m.group(1).strip()
    try:
        data = yaml.safe_load(t)
    except yaml.YAMLError:
        return fallback
    if not isinstance(data, dict):
        return fallback

    attribution = _parse_attribution(data)
    confidence = _parse_confidence(data.get("confidence"))
    pattern = str(data.get("pattern", "") or "").strip()[:80] or "unlabeled"
    # Prefer new `reason`; fall back to legacy `verdict` so prompt
    # rollouts don't drop the reason text silently.
    reason = (
        str(data.get("reason") or data.get("verdict") or "").strip()[:600]
    )
    return _ParsedVerdict(
        attribution=attribution,
        confidence=confidence,
        pattern=pattern,
        reason=reason,
    )


def _parse_attribution(data: dict) -> Attribution:
    raw = data.get("attribution")
    if isinstance(raw, str):
        key = raw.strip().lower()
        for a in Attribution:
            if a.value == key:
                return a
    # Legacy bool `helped` — fold into the new enum so old prompts
    # still produce usable evidence.
    helped = data.get("helped")
    if helped is True:
        return Attribution.HELPED
    if helped is False:
        return Attribution.HURT
    return Attribution.UNKNOWN


def _parse_confidence(raw: Any) -> Confidence:
    if isinstance(raw, str):
        key = raw.strip().lower()
        for c in Confidence:
            if c.value == key:
                return c
    return Confidence.LOW
