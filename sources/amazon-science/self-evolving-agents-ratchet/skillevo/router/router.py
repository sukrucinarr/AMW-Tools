# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Router: task → 0 or 1 skill, decided by a dedicated LLM call.

The routing decision is itself an LLM call so the router can weigh
natural-language skill applicability against the incoming task shape.
We do NOT score + rank with a hand-tuned formula anymore.

Flow:
  1. Pull every ACTIVE skill from storage; apply precondition filter.
  2. If the bank has <= ``cfg.router_full_bank_max`` skills, pass ALL
     of them into the LLM selection prompt.
  3. Otherwise, union two pre-filters — TF-IDF top-k (keyword surface)
     and embedding top-k (semantic surface) — deduplicate by id, and
     pass the merged shortlist to the LLM.
  4. The LLM returns either a skill id or the literal ``NONE``.
  5. Return 0 or 1 ``Selection`` objects for the Engine to consume.
"""

from __future__ import annotations

from skillevo.core.config import Config, get_config
from skillevo.core.types import Skill, SkillStatus
from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.embedding import Embedder, get_embedder
from skillevo.llm.prompts import PROMPTS
from skillevo.observability.logger import get_logger
from skillevo.router.embed_retriever import SkillEmbedRetriever
from skillevo.router.filter import SkillFilter
from skillevo.router.retriever import RetrievalHit, SkillRetriever
from skillevo.router.selector import Selection
from skillevo.storage.sqlite_store import SQLiteStorage

logger = get_logger("router")


class Router:
    def __init__(
        self,
        storage: SQLiteStorage,
        cfg: Config | None = None,
        llm: LLMClient | None = None,
        embedder: Embedder | None = None,
        tfidf_retriever: SkillRetriever | None = None,
        embed_retriever: SkillEmbedRetriever | None = None,
        filter_: SkillFilter | None = None,
    ):
        self.storage = storage
        self.cfg = cfg or get_config()
        self.llm = llm or get_llm_client()
        self.embedder = embedder or get_embedder()
        self.tfidf = tfidf_retriever or SkillRetriever(
            top_k=self.cfg.router_tfidf_top_k
        )
        self.embed = embed_retriever or SkillEmbedRetriever(
            self.embedder, top_k=self.cfg.router_embed_top_k
        )
        self.filter = filter_ or SkillFilter()

    def route(
        self, task: dict, *, include_candidates: bool = False
    ) -> list[Selection]:
        # A1 ablation: force NO-SKILL routing. Returns an empty list
        # before any retrieval or LLM call so the Engine falls through
        # to the base solver path.
        if self.cfg.force_no_skill:
            return []

        all_skills = self.storage.list_skills()
        active = [
            s
            for s in all_skills
            if s.status == SkillStatus.ACTIVE
            or (include_candidates and s.status == SkillStatus.CANDIDATE)
        ]
        if not active:
            return []

        # Apply preconditions via the retrieval hit wrapper so the same
        # filter is used whether we're small-bank or big-bank.
        active = [h.skill for h in self._filter(active, task)]
        if not active:
            return []

        if len(active) <= self.cfg.router_full_bank_max:
            shortlist = active
        else:
            shortlist = self._shortlist_large_bank(
                task, active, include_candidates
            )

        if not shortlist:
            return []

        # A2 ablation: bypass the LLM gate. Use rank-0 of the
        # retrieval shortlist directly. For small banks the shortlist
        # order is the raw storage order, so fall through to the
        # embedding retriever to get a meaningful ranking.
        if self.cfg.retrieval_only:
            picked = self._retrieval_only_pick(
                task, shortlist, include_candidates
            )
            if picked is None:
                return []
        else:
            picked = self._llm_pick(task, shortlist)
            if picked is None:
                return []

        stats = self.storage.get_stats(picked.id)
        skill_score = stats.score if stats is not None else 0.5
        # final_score / retrieval_score are legacy fields the Engine
        # still reads on capsules; populate them with sane values for
        # logging but they no longer drive ranking.
        return [
            Selection(
                skill=picked,
                final_score=skill_score,
                retrieval_score=1.0,
                skill_score=skill_score,
            )
        ]

    # ---- internals ---------------------------------------------------

    def _filter(self, skills: list[Skill], task: dict) -> list[RetrievalHit]:
        """Reuse SkillFilter by wrapping each skill in a stub hit. The
        filter only inspects ``h.skill.preconditions`` so score=0 is fine.
        """
        hits = [RetrievalHit(skill=s, score=0.0) for s in skills]
        return self.filter.filter(hits, task)

    def _shortlist_large_bank(
        self, task: dict, active: list[Skill], include_candidates: bool
    ) -> list[Skill]:
        query_text = _task_to_query(task)
        tfidf_hits = self.tfidf.retrieve(
            query_text, active, include_candidates=include_candidates
        )
        try:
            embed_hits = self.embed.retrieve(
                query_text, active, include_candidates=include_candidates
            )
        except Exception as exc:  # noqa: BLE001 — embedder boundary
            logger.warning("embed retriever failed, falling back to tfidf only: %s", exc)
            embed_hits = []
        ordered_ids: list[str] = []
        seen: set[str] = set()
        # Interleave rather than concatenate so top matches from each
        # retriever appear early. The LLM still gets the full union.
        for a, b in _zip_longest_safely(tfidf_hits, embed_hits):
            for h in (a, b):
                if h is None:
                    continue
                sid = h.skill.id
                if sid in seen:
                    continue
                seen.add(sid)
                ordered_ids.append(sid)
        by_id = {s.id: s for s in active}
        return [by_id[i] for i in ordered_ids if i in by_id]

    def _retrieval_only_pick(
        self,
        task: dict,
        shortlist: list[Skill],
        include_candidates: bool,
    ) -> Skill | None:
        """A2 ablation path: return the rank-0 skill from the tf-idf ∪
        embed interleaved ranking, without the ``select_skill`` LLM
        call. Used to isolate the contribution of the LLM gate vs.
        retrieval alone. ``_shortlist_large_bank`` already computes
        this order, so we reuse it even when the bank is small enough
        to skip the big-bank path in normal routing."""
        query_text = _task_to_query(task)
        if not query_text:
            return shortlist[0] if shortlist else None
        tfidf_hits = self.tfidf.retrieve(
            query_text, shortlist, include_candidates=include_candidates
        )
        try:
            embed_hits = self.embed.retrieve(
                query_text, shortlist, include_candidates=include_candidates
            )
        except Exception as exc:  # noqa: BLE001 — embedder boundary
            logger.warning(
                "retrieval-only: embed retriever failed, tfidf only: %s", exc
            )
            embed_hits = []
        for a, b in _zip_longest_safely(tfidf_hits, embed_hits):
            for h in (a, b):
                if h is not None:
                    return h.skill
        return shortlist[0] if shortlist else None

    def _llm_pick(self, task: dict, shortlist: list[Skill]) -> Skill | None:
        tpl = PROMPTS["select_skill"]
        user = tpl["user"].format(
            task_text=_task_to_query(task) or "(no task description)",
            n_candidates=len(shortlist),
            candidates=_format_candidates(shortlist),
        )
        try:
            resp = self.llm.complete(
                user, system=tpl["system"], temperature=self.cfg.temp_router
            )
        except Exception as exc:  # noqa: BLE001 — LLM boundary
            logger.warning("router LLM failed: %s", exc)
            return None
        picked_id = _parse_choice(resp.text)
        if picked_id is None:
            return None
        by_id = {s.id: s for s in shortlist}
        return by_id.get(picked_id)


# ----------------------------------------------------------------- helpers


def _zip_longest_safely(a: list, b: list):
    n = max(len(a), len(b))
    for i in range(n):
        yield (a[i] if i < len(a) else None, b[i] if i < len(b) else None)


def _format_candidates(skills: list[Skill]) -> str:
    """One compact block per candidate. The LLM sees enough of each
    skill to decide applicability without the full YAML (which would
    bloat the prompt). Intent / applies_when / key_insight / signals
    are the load-bearing fields."""
    lines: list[str] = []
    for s in skills:
        g = s.guidance
        parts: list[str] = [f"id: {s.id}"]
        if s.intent:
            parts.append(f"intent: {s.intent}")
        if g.applies_when:
            parts.append(f"applies_when: {g.applies_when}")
        if g.key_insight:
            parts.append(f"key_insight: {g.key_insight}")
        if s.signals_match:
            parts.append(f"signals_match: {', '.join(s.signals_match[:6])}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)


def _parse_choice(text: str) -> str | None:
    """LLM returns a single-line choice: skill id or the word NONE.
    Strip code fences / whitespace / trailing punctuation."""
    if not text:
        return None
    line = text.strip().splitlines()[0].strip()
    line = line.strip("`'\"")
    line = line.split()[0] if line.split() else ""
    line = line.strip(".,:;")
    if not line or line.upper() == "NONE":
        return None
    return line


# Benchmark / language tokens that identify the suite, not the task
# shape. A skill that declares signals_match=["mbpp"] would otherwise
# match every MBPP task regardless of what it's actually for, which
# turns "scheduling" into "default dispatch". The filter is also
# applied to the skill's own describe surface via SkillRetriever so
# both sides of the cosine agree on what's ignorable.
_SUITE_STOPWORDS = frozenset(
    {
        "mbpp",
        "mbpp_plus",
        "mbpp-plus",
        "python_code",
        "python",
        "swebench",
        "swe-bench",
        "swe_bench",
        "code",
        "codegen",
        "code_generation",
    }
)


def _filter_suite_tags(items: list[str]) -> list[str]:
    return [s for s in items if isinstance(s, str) and s.lower() not in _SUITE_STOPWORDS]


def _task_to_query(task: dict) -> str:
    """Build the retrieval query. Task shape words go in as-is; tags /
    triggers minus benchmark / language identifiers."""
    parts = []
    for k in ("description", "goal", "title", "prompt"):
        v = task.get(k)
        if isinstance(v, str):
            parts.append(v)
    triggers = task.get("triggers", [])
    if isinstance(triggers, list):
        parts.extend(_filter_suite_tags(triggers))
    tags = task.get("tags", [])
    if isinstance(tags, list):
        parts.extend(_filter_suite_tags(tags))
    return " ".join(parts)
