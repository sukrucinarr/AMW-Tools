# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Synthesise a candidate guidance skill from a cluster of failures.

A skill is guidance (structured markdown injected into an LLM prompt),
not executable code. Synth clusters recent FAIL capsules by
``(skill_id, first-exception-line)``, asks the LLM to write prose-
shaped guidance for each cluster, and registers the result as ACTIVE.

The Synthesizer prompt gives the LLM four things:
  1. Representative error logs for the cluster (task inputs /
     requirements that produced the failures).
  2. The active meta-skill's Markdown body — the schema lock telling
     the LLM what fields each skill must have and the length budget.
  3. Short descriptions of every ACTIVE skill already in the bank.
  4. On retries: the specific reason the previous attempt was
     rejected (oversize / duplicate-of / parse-error) so the LLM
     knows what to fix.

Acceptance gates on each attempt:
  * YAML parse succeeds and has at least applies_when + one of
    key_insight / common_pitfalls.
  * Rendered YAML fits under ``cfg.skill_max_chars``.
  * Cohere embed-v4 cosine against every ACTIVE skill's embedding is
    strictly below ``cfg.skill_dup_similarity_threshold``.
Up to ``cfg.skill_synth_max_retries`` attempts; exhausting retries
logs the cluster as skipped (not saved).

Bank cap ``cfg.skill_bank_max``: when full and a new skill is about to
be added, the lowest-score ACTIVE skill is deprecated (row + evidence
log retained).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import yaml

from skillevo.capsule.query import CapsuleQuery, _error_head
from skillevo.core.config import Config, get_config
from skillevo.core.exceptions import SkillValidationError
from skillevo.core.types import (
    Attribution,
    Capsule,
    LifecycleDecision,
    Outcome,
    Skill,
    SkillStats,
    SkillStatus,
    Verdict,
)
from skillevo.curator.policy import LifecyclePolicy, contribution_score
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.embedding import Embedder, get_embedder
from skillevo.llm.prompts import PROMPTS
from skillevo.metaskill.registry import MetaSkillRegistry
from skillevo.observability.logger import get_logger
from skillevo.skill.registry import SkillRegistry

logger = get_logger("synthesizer.skill")


@dataclass
class SynthesisReport:
    created: list[str]
    evicted: list[str]
    skipped: list[str]


@dataclass
class ClusterResult:
    """Output of ``_cluster_by_pattern``.

    ``clusters`` maps signature → list of capsules. The signature
    is ``pattern::<canonical>`` for evidence clusters and
    ``err::<skill_id>::<error_head>`` for error-head backfill.

    ``canon_vecs`` maps canonical pattern string → unit-normalised
    embedding. Only populated when canonicalization ran (i.e. an
    embedder was passed and raw patterns existed). Downstream
    already-covered checks reuse these vectors instead of
    re-embedding.
    """

    clusters: dict[str, list[Capsule]]
    canon_vecs: dict[str, list[float]]


class Synthesizer:
    def __init__(
        self,
        registry: SkillRegistry,
        query: CapsuleQuery,
        llm: LLMClient | None = None,
        meta_registry: MetaSkillRegistry | None = None,
        cfg: Config | None = None,
        embedder: Embedder | None = None,
        *,
        min_cluster_size: int = 3,
        lookback_days: int = 7,
        max_skills_per_round: int = 2,
        use_hard_cases: bool = True,
    ):
        self.registry = registry
        self.query = query
        self.llm = llm or get_llm_client()
        self.meta_registry = meta_registry
        self.cfg = cfg or get_config()
        self.embedder = embedder or get_embedder()
        self.min_cluster_size = min_cluster_size
        self.lookback_days = lookback_days
        self.max_skills_per_round = max_skills_per_round
        self.use_hard_cases = use_hard_cases
        # Remember which (skill_id, error_head) clusters we've already
        # proposed a skill for. Keeps the novelty filter from re-firing
        # on unchanged failure clusters across rounds.
        self._synthesised_signatures: set[str] = set()

    def run(
        self,
        *,
        since: datetime | None = None,
        min_round_idx: int | None = None,
    ) -> SynthesisReport:
        """Synthesise from the last W rounds of evidence.

        **Evidence-first clustering.** The Synthesizer reads Verdicts
        (the verbal critic's attribution labels) and clusters them by
        ``pattern`` — the generalisable lesson the critic extracted.
        This is the Verbal-RL "Evidence drives creation" half of the
        split: verdicts carry more information than error tracebacks
        because the critic already reasoned about *why* the skill
        didn't work. ``helped`` verdicts are excluded (nothing to
        learn); ``inapplicable`` are excluded too (routing bugs, not
        skill-text bugs).

        **Capsule backfill.** Failure capsules without a verdict
        (critic LLM outage, eval-pass capsules) still go through the
        legacy ``(skill_id, error_head)`` cluster path so a silent
        critic outage doesn't starve synth.

        The loop passes ``min_round_idx = current_round - cfg.synth_lookback_rounds + 1``
        so recurring patterns accumulate across rounds. Falls back to
        a time window (``since``) for callers without a round index.
        """
        if min_round_idx is None:
            since = since or datetime.now(timezone.utc) - timedelta(
                days=self.lookback_days
            )
        storage = self.query.storage
        # Evidence: pull verdicts in the window.
        verdicts = storage.query_verdicts(
            since=since if min_round_idx is None else None,
            min_round_idx=min_round_idx,
            limit=5000,
        )
        # Capsules: same window, needed both for verdict→capsule join
        # and for the backfill path.
        if self.use_hard_cases:
            # Novelty filter feeds the backfill path: only legacy
            # "err::<skill>::<head>" signatures carry a usable error_head.
            known_heads = {
                sig.rsplit("::", 1)[1]
                for sig in self._synthesised_signatures
                if sig.startswith("err::") and sig.count("::") >= 2
            }
            capsules = self.query.hard_cases(
                since=since if min_round_idx is None else None,
                min_round_idx=min_round_idx,
                known_error_heads=known_heads,
            )
        else:
            capsules = storage.query_capsules(
                since=since if min_round_idx is None else None,
                min_round_idx=min_round_idx,
                limit=5000,
            )

        # Pattern-based clusters (Evidence-driven) + error-head
        # backfill for un-judged failures. Canonicalisation collapses
        # near-duplicate critic pattern strings into one class so real
        # evidence can meet ``min_cluster_size``.
        cluster_result = _cluster_by_pattern(
            verdicts,
            capsules,
            embedder=self.embedder,
            canon_threshold=self.cfg.pattern_canon_threshold,
        )
        clusters = cluster_result.clusters
        # Pre-compute ACTIVE skill coverage once so we can skip
        # clusters whose canonical pattern is already well-covered
        # by an existing skill's ``applies_when``. Reuses the
        # canonical-pattern vectors computed during clustering, so
        # the already-covered check costs zero extra Bedrock calls
        # per cluster.
        already_covered_threshold = (
            self.cfg.pattern_canon_already_covered_threshold
        )
        covered_by_bank = _bank_coverage_index(
            self.registry,
            self.embedder,
            threshold=already_covered_threshold,
        )

        ordered = sorted(clusters.items(), key=lambda kv: -len(kv[1]))
        created: list[str] = []
        evicted: list[str] = []
        skipped: list[str] = []
        for sig, caps in ordered:
            if len(caps) < self.min_cluster_size:
                continue
            if (
                self.max_skills_per_round > 0
                and len(created) >= self.max_skills_per_round
            ):
                break
            if sig in self._synthesised_signatures:
                continue
            # Already-covered guard: if this is a pattern cluster
            # and an ACTIVE skill's applies_when already covers it
            # by cosine threshold, don't synth — let the existing
            # skill accumulate evidence instead.
            if sig.startswith("pattern::") and covered_by_bank:
                canonical = sig[len("pattern::") :]
                if _pattern_already_covered(
                    canonical,
                    covered_by_bank,
                    self.embedder,
                    threshold=already_covered_threshold,
                    canon_vecs=cluster_result.canon_vecs,
                ):
                    skipped.append(f"{sig} (already covered)")
                    self._synthesised_signatures.add(sig)
                    continue
            # Pick the meta-skill that matches THIS cluster's suite —
            # MBPP+ and SWE-bench need different authoring advice.
            # A3 ablation: skip meta-skill injection entirely so the
            # synth prompt sees "(none)" where authoring_guidance goes.
            suite = _cluster_suite(caps)
            if self.cfg.no_meta_injection:
                authoring = ""
            else:
                authoring = _render_authoring_guidance(self.meta_registry, suite)
            try:
                skill, embedding = self._synthesize_with_retries(
                    sig, caps, authoring
                )
            except SkillValidationError as exc:
                logger.warning(
                    "synthesis rejected for %s: %s",
                    sig,
                    str(exc).replace("\n", " | "),
                )
                skipped.append(sig)
                self._synthesised_signatures.add(sig)
                continue
            evicted_id = self._enforce_bank_cap()
            if evicted_id is not None:
                evicted.append(evicted_id)
            # New skills ship ACTIVE — the active meta-skill is the
            # schema gate, and retirement handles bad outcomes.
            skill.status = SkillStatus.ACTIVE
            skill.embedding = embedding
            self.registry.add_skill(skill, persist_to_disk=True)
            self.registry.storage.append_audit(
                "skill_synthesized",
                {
                    "skill_id": skill.id,
                    "cluster_signature": sig,
                    "size": len(caps),
                    "evicted": evicted_id,
                },
            )
            created.append(skill.id)
            self._synthesised_signatures.add(sig)
        return SynthesisReport(created=created, evicted=evicted, skipped=skipped)

    # ---- internals ---------------------------------------------------

    def _synthesize_with_retries(
        self,
        signature: str,
        capsules: list[Capsule],
        authoring: str,
    ) -> tuple[Skill, list[float]]:
        tpl = PROMPTS["synthesize_skill"]
        system = tpl["system"].format(char_budget=self.cfg.skill_max_chars)
        trace = _summarise_errors(capsules)
        capsule_summary = _summarise_capsules(capsules)
        active_bank = _summarise_active_bank(self.registry)
        # Embed the current ACTIVE bank once so duplicate checks are cheap.
        bank_embeddings = _load_bank_embeddings(self.registry, self.embedder)

        prior_issues: list[str] = []
        last_err: str | None = None
        for attempt in range(1, self.cfg.skill_synth_max_retries + 1):
            user_prompt = tpl["user"].format(
                authoring_guidance=authoring or "(none — no active meta-skill)",
                trace=trace,
                capsule_summary=capsule_summary,
                active_bank=active_bank,
                prior_issues=(
                    "\n".join(f"- {m}" for m in prior_issues)
                    if prior_issues
                    else "(none — first attempt)"
                ),
                char_budget=self.cfg.skill_max_chars,
            )
            response = self.llm.complete(
                user_prompt,
                system=system,
                temperature=self.cfg.temp_synth_skill,
            )
            try:
                skill = _parse_skill_yaml(response.text, signature)
            except SkillValidationError as exc:
                last_err = f"attempt {attempt}: parse failed: {exc}"
                prior_issues.append(
                    f"Attempt {attempt} rejected: YAML parse failed ({exc}). "
                    f"Return valid YAML with all required fields."
                )
                logger.warning("skill synth %s", last_err)
                continue
            rendered = yaml.safe_dump(_skill_to_yaml_dict(skill), sort_keys=False)
            if len(rendered) > self.cfg.skill_max_chars:
                last_err = (
                    f"attempt {attempt}: rendered {len(rendered)} chars > "
                    f"cap {self.cfg.skill_max_chars}"
                )
                prior_issues.append(
                    f"Attempt {attempt} rejected: rendered YAML was "
                    f"{len(rendered)} chars, budget is "
                    f"{self.cfg.skill_max_chars}. Cut verbosity — keep "
                    f"common_pitfalls to at most 3 short bullets, drop "
                    f"filler words, no prose paragraphs."
                )
                logger.warning("skill synth %s", last_err)
                continue
            try:
                embedding = self.embedder.embed(rendered)
            except Exception as exc:  # noqa: BLE001 — embedder boundary
                last_err = f"attempt {attempt}: embedder failed: {exc}"
                prior_issues.append(
                    f"Attempt {attempt}: embedding backend failed; "
                    f"nothing to fix on your end — producing the same "
                    f"output would also fail. Try a shorter YAML."
                )
                logger.warning("skill synth %s", last_err)
                continue
            dup_id, dup_sim = _nearest_duplicate(embedding, bank_embeddings)
            if dup_id is not None and dup_sim >= self.cfg.skill_dup_similarity_threshold:
                last_err = (
                    f"attempt {attempt}: cosine {dup_sim:.3f} >= "
                    f"{self.cfg.skill_dup_similarity_threshold:.3f} vs "
                    f"skill {dup_id}"
                )
                prior_issues.append(
                    f"Attempt {attempt} rejected: too similar to existing "
                    f"skill `{dup_id}` (cosine {dup_sim:.3f} >= "
                    f"{self.cfg.skill_dup_similarity_threshold:.3f}). "
                    f"Cover a DIFFERENT failure pattern than `{dup_id}` — "
                    f"rewrite applies_when / key_insight to target the "
                    f"gap, not the overlap."
                )
                logger.warning("skill synth %s", last_err)
                continue
            return skill, embedding
        raise SkillValidationError(
            last_err or "synthesis exhausted retries with no valid output"
        )

    def _enforce_bank_cap(self) -> str | None:
        """If the ACTIVE bank is at capacity, deprecate the lowest-
        ACTIVE skill to make room. Returns its id (or None).
        The deprecated row + evidence log stay in the DB.

        Eviction policy, in order of preference:
          1. Skills the Curator's contribution-score policy would
             already retire (grace period + threshold). Using the
             same policy here keeps the two retirement paths
             consistent — a skill we softened the rule to keep
             shouldn't get evicted sideways by a cap-driven rule.
          2. If every skill passes the policy (the bank is full of
             genuinely healthy skills), fall back to evicting the
             lowest contribution_score, tie-broken by oldest
             last_used_round. Logged with a distinct reason so the
             audit can tell ``genuine retirement`` from ``cap-forced
             eviction``.
        """
        active = self.registry.list_skills(SkillStatus.ACTIVE)
        if len(active) < self.cfg.skill_bank_max:
            return None

        policy = LifecyclePolicy(self.cfg)
        storage = self.registry.storage

        # Customer lock: do_not_retire skills are exempt from cap-forced
        # eviction. Excluding them up-front keeps the eviction pool to
        # genuinely retirable skills.
        evictable = [s for s in active if not getattr(s, "do_not_retire", False)]
        if not evictable:
            # Bank is at cap and entirely composed of locked skills —
            # nothing we can evict, so we cannot admit a new synth.
            return None

        # Gather (stats, total_applications, skill) for each ACTIVE.
        # ``total_applications`` on the stats row is the cumulative
        # task count we feed into the contribution-score formula.
        scored: list[tuple[float, int, str, SkillStats | None]] = []
        for s in evictable:
            stats = storage.get_stats(s.id)
            total = stats.total_applications if stats else 0
            contrib = (
                contribution_score(stats, total) if stats and total > 0 else 0.0
            )
            last_used = stats.last_used_round if stats else -1
            scored.append((contrib, last_used, s.id, stats))
        # Worst contribution first; tie-break on oldest last_used.
        scored.sort(key=lambda t: (t[0], t[1], t[2]))

        # Pass 1: evict the worst skill the policy would DEPRECATE.
        for contrib, _last, sid, stats in scored:
            if stats is None:
                continue
            total = stats.total_applications
            decision = policy.decide(SkillStatus.ACTIVE, stats, total)
            if decision == LifecycleDecision.DEPRECATE:
                self.registry.set_status(
                    sid,
                    SkillStatus.DEPRECATED,
                    reason=(
                        f"bank cap + retirement policy: contribution "
                        f"{contrib:+.3f} at {total} attempts "
                        f"(threshold {self.cfg.skill_retire_contribution_threshold:+.2f}, "
                        f"min_tasks {self.cfg.skill_retire_min_tasks})"
                    ),
                )
                return sid

        # Pass 2: bank is full of healthy skills. Fall back to
        # contribution-score-worst so we can still admit a new skill,
        # but log it as a cap-forced eviction.
        contrib, _last, sid, _stats = scored[0]
        self.registry.set_status(
            sid,
            SkillStatus.DEPRECATED,
            reason=(
                f"bank cap forced eviction (all healthy): "
                f"lowest contribution {contrib:+.3f} evicted to hold "
                f"skill_bank_max={self.cfg.skill_bank_max}"
            ),
        )
        return sid


# ---------------------------------------------------------------- helpers


# Noise patterns the critic emits when it can't judge anything
# useful — skip them before clustering so they don't dilute signal.
_NOISE_PATTERNS = frozenset({
    "no-skill",
    "critic-unavailable",
    "parse-error",
    "unlabeled",
})


def _cluster_by_pattern(
    verdicts: list[Verdict],
    capsules: list[Capsule],
    *,
    embedder: "Embedder | None" = None,
    canon_threshold: float = 0.85,
) -> "ClusterResult":
    """Cluster failures by critic-labelled pattern, with error-head backfill.

    Two-pass:
      1. Evidence pass. Join verdicts whose attribution is
         ``HURT`` / ``NEUTRAL`` / ``UNKNOWN`` to their capsules via
         ``task_id`` and group by ``pattern``. Skips ``HELPED``
         (nothing to fix) and ``INAPPLICABLE`` (routing bug, not a
         skill-text bug — MetaSynth handles that signal). Near-
         duplicate pattern labels are first canonicalised via
         embedding similarity (see ``pattern_canon.canonicalize``)
         so the Critic's free-form labels don't explode cluster
         cardinality.
      2. Backfill pass. Any FAIL capsule that did NOT get a verdict in
         the window (critic LLM outage, eval-path capsule) goes into
         the legacy ``(skill_id, error_head)`` bucket so a silent
         critic outage doesn't starve the synthesiser.

    Cluster keys are disjoint by construction:
      * pattern clusters: ``"pattern::<label>"``
      * backfill clusters: ``"err::<skill_id>::<error_head>"``
    so the novelty filter downstream can tell which bucket a signature
    came from.

    ``embedder`` — when provided, runs pattern canonicalisation.
    Omitting it (e.g. in unit tests or a no-embedder CLI path) skips
    canonicalisation and falls back to exact-string clustering.
    """
    cap_by_task: dict[str, Capsule] = {}
    for c in capsules:
        if c.task_id is not None:
            # Keep the newest capsule per task (capsules list is newest-
            # first from SQLite).
            cap_by_task.setdefault(c.task_id, c)

    # Canonicalise pattern strings up-front. The Critic invents
    # free-form labels — "function naming mismatch ..." vs
    # "function-name mismatch ..." — so exact-string clustering under-
    # counts real evidence. Collect every distinct useful pattern
    # from the verdict window, embed them in one batch, and build an
    # equivalence map ``raw → canonical``.
    evidence_attrs = {
        Attribution.HURT,
        Attribution.NEUTRAL,
        Attribution.UNKNOWN,
    }
    raw_patterns: list[str] = []
    for v in verdicts:
        if v.attribution not in evidence_attrs:
            continue
        p = (v.pattern or "").strip()
        if not p or p in _NOISE_PATTERNS:
            continue
        raw_patterns.append(p)

    canon_map: dict[str, str] = {}
    canon_vecs: dict[str, list[float]] = {}
    if embedder is not None and raw_patterns:
        try:
            from skillevo.synthesizer.pattern_canon import canonicalize
            canon_map, canon_vecs = canonicalize(
                raw_patterns, embedder, threshold=canon_threshold
            )
        except Exception as exc:  # noqa: BLE001 — embedder boundary
            logger.warning(
                "pattern canonicalization failed, falling back to "
                "exact-string clusters: %s", exc
            )
            canon_map = {}
            canon_vecs = {}

    clusters: dict[str, list[Capsule]] = {}
    covered_task_ids: set[str] = set()

    # Pass 1: verdict-driven pattern clusters (using canonical labels
    # when available, raw otherwise).
    for v in verdicts:
        if v.attribution not in evidence_attrs:
            continue
        raw = (v.pattern or "").strip()
        if not raw or raw in _NOISE_PATTERNS:
            continue
        if v.task_id is None:
            continue
        cap = cap_by_task.get(v.task_id)
        if cap is None:
            continue
        canonical = canon_map.get(raw, raw)
        key = f"pattern::{canonical}"
        clusters.setdefault(key, []).append(cap)
        covered_task_ids.add(v.task_id)

    # Pass 2: error-head backfill for un-judged failures.
    for c in capsules:
        if c.outcome != Outcome.FAIL:
            continue
        if c.task_id in covered_task_ids:
            continue
        key = f"err::{c.skill_id}::{_error_head(c.error)}"
        clusters.setdefault(key, []).append(c)
    return ClusterResult(clusters=clusters, canon_vecs=canon_vecs)


def _summarise_errors(capsules: list[Capsule]) -> str:
    heads = Counter(_error_head(c.error) for c in capsules)
    return "\n".join(f"- ({n}x) {h}" for h, n in heads.most_common(10))


def _summarise_capsules(capsules: list[Capsule]) -> str:
    """Per-capsule forensic record. task_id redacted to an opaque
    per-prompt token so the LLM can't memorise benchmark tasks."""
    id_token: dict[str, str] = {}

    def _opaque(tid: str | None) -> str:
        if tid is None:
            return "t?"
        if tid not in id_token:
            id_token[tid] = f"t{len(id_token)}"
        return id_token[tid]

    lines: list[str] = []
    for c in capsules[:10]:
        inputs = c.inputs or {}
        prompt = inputs.get("prompt", "")
        problem = inputs.get("problem_statement", "")
        task_text = prompt or problem
        output = c.output or {}
        emitted = output.get("code") or output.get("patch") or ""
        lines.append(
            f"--- capsule task={_opaque(c.task_id)} skill={c.skill_id} ---\n"
            f"task_text:\n{task_text}\n"
            f"emitted_output:\n{emitted}\n"
            f"error:\n{c.error or ''}\n"
        )
    return "\n".join(lines)


def _summarise_active_bank(registry: SkillRegistry) -> str:
    """Compact per-skill line: id + applies_when (or intent / desc).
    Only ACTIVE skills go in — deprecated ones are out of the bank."""
    lines: list[str] = []
    for s in registry.list_skills(SkillStatus.ACTIVE):
        blurb = s.guidance.applies_when or s.intent or s.description[:100] or "<no blurb>"
        lines.append(f"- {s.id}: {blurb}")
    return "\n".join(lines) if lines else "(empty bank)"


def _load_bank_embeddings(
    registry: SkillRegistry, embedder: Embedder
) -> list[tuple[str, list[float]]]:
    """Return (skill_id, embedding) pairs for the ACTIVE bank. Lazily
    fills the embedding for any ACTIVE skill that has no stored vector
    (e.g. loaded from a legacy on-disk YAML)."""
    out: list[tuple[str, list[float]]] = []
    for s in registry.list_skills(SkillStatus.ACTIVE):
        vec = list(s.embedding or [])
        if not vec:
            rendered = yaml.safe_dump(_skill_to_yaml_dict(s), sort_keys=False)
            try:
                vec = embedder.embed(rendered)
            except Exception:  # noqa: BLE001 — embedder boundary
                continue
            s.embedding = vec
            registry.storage.save_skill(s)
        out.append((s.id, vec))
    return out


def _bank_coverage_index(
    registry: SkillRegistry,
    embedder: Embedder,
    *,
    threshold: float,
) -> list[tuple[str, list[float]]]:
    """Return (skill_id, applies_when_embedding) pairs for every
    ACTIVE skill, for the "already covered" pattern-cluster check.

    Disabled when ``threshold >= 1.0`` — that value is impossible
    for cosine so the check becomes a no-op. Embeds each
    ``applies_when`` on the fly (not cached on the Skill dataclass
    because the skill's own embedding is over the full YAML, not
    the applies_when slice). Batched in one Bedrock call.
    """
    if threshold >= 1.0:
        return []
    active = registry.list_skills(SkillStatus.ACTIVE)
    if not active:
        return []
    applies_when_texts: list[str] = []
    skill_ids: list[str] = []
    for s in active:
        aw = (s.guidance.applies_when or "").strip()
        if not aw:
            continue
        applies_when_texts.append(aw)
        skill_ids.append(s.id)
    if not applies_when_texts:
        return []
    try:
        vecs = embedder.embed_batch(applies_when_texts)
    except Exception as exc:  # noqa: BLE001 — embedder boundary
        logger.warning(
            "bank coverage embed_batch failed, disabling "
            "already-covered guard this round: %s", exc
        )
        return []
    return list(zip(skill_ids, vecs))


def _pattern_already_covered(
    canonical_pattern: str,
    bank_index: list[tuple[str, list[float]]],
    embedder: Embedder,
    *,
    threshold: float = 0.85,
    canon_vecs: dict[str, list[float]] | None = None,
) -> bool:
    """True iff any ACTIVE skill's applies_when is ≥ threshold cosine
    to the incoming cluster's canonical pattern.

    If ``canon_vecs`` contains the canonical pattern's embedding
    (from a prior ``canonicalize`` call), reuse it — no extra Bedrock
    round-trip. Otherwise embed on demand. Caller is expected to
    short-circuit when ``bank_index`` is empty.
    """
    if not bank_index:
        return False
    pvec: list[float] | None = None
    if canon_vecs is not None:
        pvec = canon_vecs.get(canonical_pattern)
    if pvec is None:
        try:
            pvec = embedder.embed(canonical_pattern)
        except Exception as exc:  # noqa: BLE001 — embedder boundary
            logger.warning(
                "pattern embed failed, skipping already-covered check: %s",
                exc,
            )
            return False
    for _sid, svec in bank_index:
        if _cosine(pvec, svec) >= threshold:
            return True
    return False


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    num = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return num / (na * nb)


def _nearest_duplicate(
    candidate: list[float], bank: list[tuple[str, list[float]]]
) -> tuple[str | None, float]:
    """Return (skill_id, cosine) of the closest existing skill, or
    (None, 0.0) if the bank is empty."""
    best_id: str | None = None
    best_sim = -1.0
    for sid, vec in bank:
        sim = _cosine(candidate, vec)
        if sim > best_sim:
            best_sim = sim
            best_id = sid
    if best_id is None:
        return None, 0.0
    return best_id, best_sim


def _render_authoring_guidance(
    meta_registry: MetaSkillRegistry | None, suite: str = ""
) -> str:
    """Return the active meta-skill body for ``suite``, verbatim, with
    a single-line marker identifying the source. Falls back to the
    suite-agnostic default (``suite=""``) when no suite-specific entry
    is installed. Empty when no active meta-skill applies at all."""
    if meta_registry is None:
        return ""
    ms = meta_registry.active_for_suite(suite)
    if ms is None:
        return ""
    body = (ms.body or "").rstrip()
    if not body:
        return ""
    return f"<!-- active meta-skill: {ms.id} (suite={ms.suite or 'any'}) -->\n{body}"


def _cluster_suite(capsules: list[Capsule]) -> str:
    """Infer which suite a failure cluster came from by inspecting the
    capsules' context tags. Majority wins; empty string if ambiguous."""
    counts: dict[str, int] = {}
    for c in capsules:
        ctx = c.context or {}
        tags = ctx.get("tags") or []
        for tag in tags:
            t = str(tag).lower()
            if t in {"mbpp", "mbpp_plus"}:
                counts["mbpp"] = counts.get("mbpp", 0) + 1
            elif t in {"swebench", "swe-bench"}:
                counts["swebench"] = counts.get("swebench", 0) + 1
    if not counts:
        return ""
    return max(counts.items(), key=lambda kv: kv[1])[0]


def _skill_to_yaml_dict(s: Skill) -> dict:
    return {
        "id": s.id,
        "name": s.name,
        "version": s.version,
        "description": s.description,
        "intent": s.intent,
        "signals_match": list(s.signals_match),
        "tags": list(s.tags),
        "guidance": {
            "applies_when": s.guidance.applies_when,
            "key_insight": s.guidance.key_insight,
            "common_pitfalls": list(s.guidance.common_pitfalls),
            "verify_before_returning": s.guidance.verify_before_returning,
        },
    }


def _parse_skill_yaml(text: str, signature: str) -> Skill:
    """Parse LLM-emitted YAML into a Skill with structured Guidance."""
    text = _strip_code_fences(text)
    text = re.sub(r"!!python/[A-Za-z_][A-Za-z0-9_/]*\s*", "", text)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        # Narrow repair for the most common LLM miss: a scalar value
        # that embeds bare double-quotes (e.g. ``key_insight: "Ratio
        # of A to B" means A/B``). YAML treats the opener as a
        # double-quoted scalar and chokes when trailing text appears
        # on the same line. Rewrite any such line into a single-
        # quoted scalar before retrying; preserves meaning, satisfies
        # the parser, and lets the retry budget attack real problems.
        repaired = _repair_embedded_quotes(text)
        if repaired != text:
            try:
                data = yaml.safe_load(repaired)
            except yaml.YAMLError as exc2:
                raise SkillValidationError(
                    f"synthesis produced invalid YAML (even after repair): {exc2}"
                ) from exc2
        else:
            try:
                yaml.safe_load(text)  # re-raise the original error path
            except yaml.YAMLError as exc:
                raise SkillValidationError(
                    f"synthesis produced invalid YAML: {exc}"
                ) from exc
    if not isinstance(data, dict):
        raise SkillValidationError("synthesis response is not a YAML mapping")

    data.setdefault("author", "synthesized")
    data["status"] = SkillStatus.ACTIVE.value  # ship ACTIVE
    data.setdefault("tags", ["auto"])
    data.setdefault(
        "description", f"auto-synthesised from cluster {signature}"
    )
    data.setdefault("version", "0.1.0")
    data.pop("code", None)  # legacy schema; guidance replaces it

    from skillevo.router.router import _filter_suite_tags

    for key in ("signals_match", "tags"):
        if key in data:
            data[key] = _as_flat_str_list(data[key])
            data[key] = _filter_suite_tags(data[key])
    data.pop("preconditions", None)
    data.pop("depends_on", None)
    data.pop("validation_tests", None)
    data.pop("parameters_schema", None)

    if "intent" in data:
        data["intent"] = _flatten_str(data["intent"])
    if "io_schema" in data and not isinstance(data["io_schema"], dict):
        data["io_schema"] = {}

    guidance = data.get("guidance") or {}
    if not isinstance(guidance, dict):
        guidance = {}
    guidance["applies_when"] = _flatten_str(guidance.get("applies_when", ""))
    guidance["key_insight"] = _flatten_str(guidance.get("key_insight", ""))
    guidance["verify_before_returning"] = _flatten_str(
        guidance.get("verify_before_returning", "")
    )
    pitfalls = guidance.get("common_pitfalls") or []
    guidance["common_pitfalls"] = _as_flat_str_list(pitfalls)
    data["guidance"] = guidance

    has_content = bool(
        guidance["applies_when"]
        or guidance["key_insight"]
        or guidance["common_pitfalls"]
    )
    if not has_content:
        raise SkillValidationError(
            "guidance is empty — need applies_when + at least one of "
            "key_insight / common_pitfalls"
        )

    from skillevo.skill.loader import SkillLoader
    return SkillLoader()._parse(data)


def _strip_code_fences(text: str) -> str:
    m = re.search(
        r"```(?:ya?ml)?\s*\n(.*?)```",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    return text.strip()


# Matches ``  indent key: value_containing_double_quote `` or
# ``  indent - value_containing_double_quote ``. Only lines where the
# value is NOT already a fully-quoted scalar get repaired (the guard
# below rejects values that start AND end with matching quotes).
_SCALAR_WITH_EMBEDDED_QUOTE_RE = re.compile(
    r'^(?P<indent>[ \t]*)'                  # leading whitespace
    r'(?P<prefix>(?:-\s+|[A-Za-z_][\w-]*\s*:\s+))'  # "- " or "key: "
    r'(?P<value>.*".*)$'                   # value contains at least one "
)


def _repair_embedded_quotes(text: str) -> str:
    """Rewrite lines whose scalar value contains unescaped embedded quotes.

    The LLM commonly writes ``key_insight: "Ratio of A to B" means A/B``
    — a plain scalar whose first token is a double-quoted phrase
    followed by more bare text on the same line. YAML parses the
    opening ``"`` as a double-quoted scalar and then chokes on the
    trailing bare text with ``expected <block end>, but found
    '<scalar>'``.

    We rewrite any such line by single-quoting the entire value
    (doubling any embedded single quotes). Single-quoted YAML scalars
    treat ``"`` as a literal character, so the meaning is preserved.

    Values that are already properly quoted (``key: "whole value"``)
    or that live in block scalars (``key: |`` / ``key: >``) are left
    untouched.
    """
    out_lines: list[str] = []
    for line in text.splitlines():
        m = _SCALAR_WITH_EMBEDDED_QUOTE_RE.match(line)
        if not m:
            out_lines.append(line)
            continue
        value = m.group("value").rstrip()
        # Skip already-well-formed lines: entire value is a single
        # balanced quoted scalar with nothing trailing it.
        if (
            len(value) >= 2
            and value[0] in ("'", '"')
            and value[-1] == value[0]
            and value[1:-1].count(value[0]) == 0
        ):
            out_lines.append(line)
            continue
        # Skip block scalars — the LLM meant the multi-line form.
        if value.strip() in ("|", ">", "|-", ">-", "|+", ">+"):
            out_lines.append(line)
            continue
        escaped = value.replace("'", "''")
        out_lines.append(f"{m.group('indent')}{m.group('prefix')}'{escaped}'")
    return "\n".join(out_lines) + ("\n" if text.endswith("\n") else "")


def _flatten_str(v) -> str:
    if isinstance(v, str):
        return v.strip().replace("\n", " ")
    if isinstance(v, list):
        return " ".join(str(x).strip() for x in v if x)
    if isinstance(v, dict):
        return " ".join(str(x).strip() for x in v.values() if x)
    return str(v).strip() if v is not None else ""


def _as_flat_str_list(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        out: list[str] = []
        for item in v:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                out.extend(str(x) for x in item.values() if isinstance(x, str))
            else:
                out.append(str(item))
        return out
    if isinstance(v, dict):
        out = []
        for val in v.values():
            out.extend(_as_flat_str_list(val))
        return out
    return [str(v)]
