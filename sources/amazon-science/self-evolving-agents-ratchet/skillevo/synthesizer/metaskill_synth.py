# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Synthesise an ACTIVE meta-skill for a given suite.

Meta-skills are ``.md`` files whose first block is a ``---``-fenced
metadata header (id / description / suite / status). The body below
is injected into the Synthesizer prompt verbatim.

Contract:
  * Single-active-per-suite: at most one ACTIVE meta-skill per suite
    bucket at a time. Creating a new one retires the previous ACTIVE
    of the SAME suite only. Nothing is deleted.
  * ``run(suite=...)`` targets one suite; the loop calls it once per
    suite that has enough verdict evidence.
  * Body must fit under ``cfg.metaskill_max_chars`` — oversize →
    re-synthesize up to ``cfg.metaskill_synth_max_retries`` times.
  * The frontmatter ``suite`` field on the LLM's output is clobbered
    to match the requested suite so the LLM can't accidentally drift.

On a fresh repo the loop leans on the shipped defaults installed by
``MetaSkillRegistry.ensure_default``; this synthesizer only runs once
there is enough evidence to refine them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import yaml

from skillevo.core.config import Config, get_config
from skillevo.core.constants import NO_SKILL_SENTINEL
from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import Attribution, MetaSkill, SkillStatus, Verdict
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.prompts import PROMPTS
from skillevo.metaskill.registry import (
    FRONTMATTER_DELIM,
    MetaSkillRegistry,
    _split_frontmatter,
)
from skillevo.metaskill.schema import MetaSkillSchemaModel
from skillevo.observability.logger import get_logger
from skillevo.skill.registry import SkillRegistry

logger = get_logger("synthesizer.metaskill")


@dataclass
class MetaSynthesisReport:
    created: list[str]
    retired: list[str]
    skipped_reasons: list[str]


class MetaSynthesizer:
    def __init__(
        self,
        meta_registry: MetaSkillRegistry,
        skill_registry: SkillRegistry,
        llm: LLMClient | None = None,
        cfg: Config | None = None,
        *,
        min_verdicts: int = 10,
    ):
        self.meta_registry = meta_registry
        self.skill_registry = skill_registry
        self.cfg = cfg or get_config()
        self.llm = llm or get_llm_client()
        self.min_verdicts = min_verdicts

    def run(
        self,
        *,
        suite: str = "",
        min_round_idx: int | None = None,
        since: datetime | None = None,
    ) -> MetaSynthesisReport:
        """Synthesise a new meta-skill for ``suite`` from recent verdicts.

        Window precedence:
          * ``min_round_idx`` (rounds-based) wins — the loop uses
            ``current_round - cfg.metasynth_lookback_rounds + 1``.
          * ``since`` (timestamp floor) is the legacy fallback for
            callers without a round index (e.g. the CLI).
          * Otherwise the full history is scanned (capped at 5000 rows
            and the per-skill cap inside ``_summarise_verdicts``).
        """
        storage = self.meta_registry.storage
        all_verdicts = storage.query_verdicts(
            min_round_idx=min_round_idx, since=since, limit=5000
        )
        verdicts = _verdicts_for_suite(all_verdicts, suite, storage)
        if len(verdicts) < self.min_verdicts:
            return MetaSynthesisReport(
                created=[], retired=[], skipped_reasons=[
                    f"not enough verdicts for suite={suite or '(any)'} "
                    f"({len(verdicts)} < {self.min_verdicts})"
                ]
            )

        prior_active = self.meta_registry.active_for_suite(suite)
        try:
            new_ms = self._synthesize_with_retries(verdicts, prior_active, suite)
        except SkillValidationError as exc:
            return MetaSynthesisReport(
                created=[], retired=[], skipped_reasons=[str(exc)]
            )

        # Single-active-per-suite: retire the prior SAME-suite ACTIVE
        # before installing the new one. Other suites' actives are
        # untouched.
        retired: list[str] = []
        if (
            prior_active is not None
            and prior_active.id != new_ms.id
            and prior_active.suite == suite
        ):
            self.meta_registry.set_status(
                prior_active.id,
                SkillStatus.DEPRECATED,
                reason=f"superseded by new active meta-skill {new_ms.id}",
            )
            retired.append(prior_active.id)

        new_ms.status = SkillStatus.ACTIVE
        self.meta_registry.add_metaskill(new_ms, persist_to_disk=True)
        storage.append_audit(
            "metaskill_synthesized",
            {
                "metaskill_id": new_ms.id,
                "suite": suite,
                "retired": retired,
                "verdict_count": len(verdicts),
            },
        )
        return MetaSynthesisReport(
            created=[new_ms.id], retired=retired, skipped_reasons=[]
        )

    # ---- internals ---------------------------------------------------

    def _synthesize_with_retries(
        self, verdicts: list[Verdict], prior: MetaSkill | None, suite: str
    ) -> MetaSkill:
        tpl = PROMPTS["synthesize_metaskill"]
        suite_label = suite or "(any)"
        sys_prompt = tpl["system"].format(
            char_budget=self.cfg.metaskill_max_chars,
            suite=suite_label,
        )
        user_prompt = tpl["user"].format(
            suite=suite_label,
            prior_metaskill=_render_prior(prior),
            verdict_summary=_summarise_verdicts(
                verdicts,
                self.skill_registry,
                per_skill_cap=self.cfg.metasynth_max_verdicts_per_skill,
            ),
            skill_sample=_summarise_skills(self.skill_registry),
        )
        last_err: str | None = None
        for attempt in range(1, self.cfg.metaskill_synth_max_retries + 1):
            response = self.llm.complete(
                user_prompt,
                system=sys_prompt,
                temperature=self.cfg.temp_synth_metaskill,
            )
            try:
                ms = _parse_metaskill_md(response.text)
            except SkillValidationError as exc:
                last_err = f"attempt {attempt}: parse failed: {exc}"
                logger.warning("metaskill synth %s", last_err)
                continue
            if len(ms.body) > self.cfg.metaskill_max_chars:
                last_err = (
                    f"attempt {attempt}: body {len(ms.body)} chars > "
                    f"cap {self.cfg.metaskill_max_chars}"
                )
                logger.warning("metaskill synth %s", last_err)
                continue
            # Clobber the suite field so the LLM can't mis-tag the row.
            ms.suite = suite
            return ms
        raise SkillValidationError(
            last_err or "synthesis exhausted retries with no valid output"
        )


# ---------------------------------------------------------------- helpers


def _verdicts_for_suite(
    verdicts: list[Verdict], suite: str, storage
) -> list[Verdict]:
    """Filter verdicts to ones that judge a real skill in ``suite``.

    Drops two kinds of rows:
      * No-skill verdicts (``skill_id == NO_SKILL_SENTINEL``) —
        written for bookkeeping when the router picked nothing, but
        they carry no signal about skill authoring; the critic never
        actually judged anything.
      * Verdicts whose skill belongs to a different suite. Suite is
        inferred from the skill's own capsule context tags.

    Empty ``suite`` means keep all real-skill verdicts — the caller
    wants a suite-agnostic meta-skill."""
    # Drop no-skill rows first; they add noise to both the suite
    # lookup and the downstream pattern summary.
    real = [v for v in verdicts if v.skill_id != NO_SKILL_SENTINEL]
    if not suite:
        return real
    # Cache skill_id → suite so we don't re-scan capsules per verdict.
    skill_suite: dict[str, str] = {}
    out: list[Verdict] = []
    for v in real:
        sid = v.skill_id
        if sid not in skill_suite:
            caps = storage.query_capsules(skill_id=sid, limit=5)
            tags: set[str] = set()
            for c in caps:
                for tag in (c.context or {}).get("tags", []) or []:
                    tags.add(str(tag).lower())
            if "mbpp" in tags or "mbpp_plus" in tags:
                skill_suite[sid] = "mbpp"
            elif "swebench" in tags or "swe-bench" in tags:
                skill_suite[sid] = "swebench"
            else:
                skill_suite[sid] = ""
        if skill_suite[sid] == suite:
            out.append(v)
    return out


def _render_prior(prior: MetaSkill | None) -> str:
    if prior is None:
        return "(none — this is the first active meta-skill for this suite)"
    data = {
        "id": prior.id,
        "description": prior.description,
        "suite": prior.suite,
        "status": prior.status.value,
    }
    if not data["suite"]:
        data.pop("suite")
    header = yaml.safe_dump(data, sort_keys=False).rstrip()
    return f"{FRONTMATTER_DELIM}\n{header}\n{FRONTMATTER_DELIM}\n{prior.body}"


def _summarise_verdicts(
    verdicts: list[Verdict],
    skill_registry: SkillRegistry,
    *,
    per_skill_cap: int = 20,
) -> str:
    """Group verdicts by pattern and quote the judged skill's own guidance.

    The meta-synth's job is to critique *how skills are written*, so the
    summary has to carry the skill text the verdicts reference — not just
    the verdict text itself. For every skill cited in a pattern block we
    inline its ``applies_when`` + ``key_insight`` once, so the LLM sees
    both the authoring choice and the evidence of how it played out.

    Per-skill cap (``per_skill_cap``): keep at most that many most-recent
    verdicts per skill to stop a hot skill from dominating the summary.
    The remaining verdicts are rolled into a per-skill tail line
    (``<skill>: N more in window, helped=H hurt=K``) appended once at
    the end. Nothing is silently dropped.
    """
    from collections import Counter

    # Verdicts arrive newest-first from SQLite ORDER BY timestamp DESC;
    # apply the per-skill cap in that order so the kept slice is the
    # freshest. The remainder feeds the tail summary.
    kept: list[Verdict] = []
    tail_by_skill: dict[str, list[Verdict]] = {}
    seen_per_skill: dict[str, int] = {}
    for v in verdicts:
        if v.skill_id == NO_SKILL_SENTINEL or v.pattern == "no-skill":
            continue
        n = seen_per_skill.get(v.skill_id, 0)
        if n < per_skill_cap:
            kept.append(v)
        else:
            tail_by_skill.setdefault(v.skill_id, []).append(v)
        seen_per_skill[v.skill_id] = n + 1

    by_pattern: dict[str, list[Verdict]] = {}
    for v in kept:
        by_pattern.setdefault(v.pattern or "unlabeled", []).append(v)
    ordered = sorted(by_pattern.items(), key=lambda kv: -len(kv[1]))
    # Cache the guidance snippet per skill_id so we only render it once
    # per pattern block even when a skill recurs.
    snippet_cache: dict[str, str] = {}

    def _skill_snippet(sid: str) -> str:
        if sid in snippet_cache:
            return snippet_cache[sid]
        skill = skill_registry.get_skill(sid)
        if skill is None:
            snippet_cache[sid] = ""
            return ""
        g = skill.guidance
        parts: list[str] = []
        if g.applies_when:
            parts.append(f"applies_when: {g.applies_when}")
        if g.key_insight:
            parts.append(f"key_insight: {g.key_insight}")
        snippet_cache[sid] = " | ".join(parts)[:280]
        return snippet_cache[sid]

    lines: list[str] = []
    for pattern, vs in ordered[:8]:
        counts = Counter(v.outcome.value for v in vs)
        attr_counts = Counter(v.attribution.value for v in vs)
        conf_counts = Counter(v.confidence.value for v in vs)
        lines.append(
            f"--- pattern={pattern} n={len(vs)} outcomes={dict(counts)} "
            f"attribution={dict(attr_counts)} "
            f"confidence={dict(conf_counts)} ---"
        )
        cited_skills: set[str] = set()
        for v in vs[:3]:
            lines.append(
                f"  skill={v.skill_id} "
                f"attribution={v.attribution.value} "
                f"confidence={v.confidence.value} "
                f"outcome={v.outcome.value}: "
                f"{v.verdict_text[:300]}"
            )
            cited_skills.add(v.skill_id)
        for sid in cited_skills:
            snippet = _skill_snippet(sid)
            if snippet:
                lines.append(f"  [{sid} guidance] {snippet}")
    if tail_by_skill:
        lines.append("--- capped-tail (beyond per-skill cap) ---")
        for sid, vs in sorted(
            tail_by_skill.items(), key=lambda kv: -len(kv[1])
        ):
            attr_counts = Counter(v.attribution.value for v in vs)
            lines.append(
                f"  {sid}: {len(vs)} more in window, "
                f"attribution={dict(attr_counts)}"
            )
    # Call out the inapplicable signal explicitly — it's a routing
    # problem, not a skill-text problem, and the meta-skill should say
    # so rather than blaming the guidance.
    inapplicable_by_skill: Counter = Counter()
    for v in verdicts:
        if v.skill_id == NO_SKILL_SENTINEL:
            continue
        if v.attribution == Attribution.INAPPLICABLE:
            inapplicable_by_skill[v.skill_id] += 1
    if inapplicable_by_skill:
        lines.append("--- mis-routed (skill selected but didn't fit) ---")
        for sid, n in inapplicable_by_skill.most_common(5):
            lines.append(
                f"  {sid}: {n}x inapplicable — review applies_when / "
                f"signals_match, not the guidance body"
            )
    return "\n".join(lines)


def _summarise_skills(skill_registry: SkillRegistry) -> str:
    lines: list[str] = []
    for s in skill_registry.list_skills(SkillStatus.ACTIVE):
        blurb = s.guidance.applies_when or s.intent or s.description[:100]
        lines.append(f"- {s.id}: {blurb}")
        if len(lines) >= 20:
            break
    return "\n".join(lines) if lines else "(empty bank)"


def _parse_metaskill_md(text: str) -> MetaSkill:
    """Parse an LLM-emitted Markdown document with YAML frontmatter."""
    if not text or not text.strip():
        raise SkillValidationError("empty metaskill response")
    # Strip an accidental ```markdown ... ``` wrapper if the LLM adds one.
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 2:
            lines = lines[1:]
            while lines and not lines[-1].strip().startswith("```"):
                pass
            if lines and lines[-1].strip().startswith("```"):
                lines = lines[:-1]
            stripped = "\n".join(lines).strip()
    frontmatter_yaml, body = _split_frontmatter(stripped)
    if not frontmatter_yaml:
        raise SkillValidationError(
            "metaskill is missing a YAML frontmatter header delimited by ---"
        )
    try:
        data = yaml.safe_load(frontmatter_yaml) or {}
    except yaml.YAMLError as exc:
        raise SkillValidationError(f"invalid frontmatter YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise SkillValidationError("frontmatter is not a mapping")
    # Drop legacy routing-DSL fields if the LLM leaks them through.
    for key in (
        "rule",
        "triggers_on",
        "applies_to_skills",
        "priority",
    ):
        data.pop(key, None)
    data["status"] = SkillStatus.CANDIDATE.value
    try:
        model = MetaSkillSchemaModel(**data)
    except Exception as exc:
        raise SkillValidationError(str(exc)) from exc
    body = (body or "").strip()
    if not body:
        raise SkillValidationError("metaskill body is empty")
    return MetaSkill(
        id=model.id,
        description=model.description,
        suite=model.suite,
        body=body + "\n",
        status=SkillStatus(model.status),
    )
