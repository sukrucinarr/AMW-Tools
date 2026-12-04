# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Core dataclasses shared across the whole system."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class SkillStatus(str, Enum):
    CANDIDATE = "candidate"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    ARCHIVED = "archived"


class Outcome(str, Enum):
    SUCCESS = "success"
    FAIL = "fail"
    SKIPPED = "skipped"
    PARTIAL = "partial"


class LifecycleDecision(str, Enum):
    KEEP = "keep"
    PROMOTE = "promote"
    DEPRECATE = "deprecate"
    ARCHIVE = "archive"


class Attribution(str, Enum):
    """Four-way critic verdict on what the skill actually did.

    ``neutral`` and ``inapplicable`` are the escape valves that keep
    Evidence clean. Without them the critic is forced to call any
    FAIL-with-skill ``hurt``, which pollutes the signal: routing bugs
    look like skill bugs, and generic guidance looks like bad guidance.
    """

    HELPED = "helped"              # guidance measurably shaped the output
    HURT = "hurt"                  # guidance steered away from a viable approach
    NEUTRAL = "neutral"            # skill applied, outcome driven by unrelated factors
    INAPPLICABLE = "inapplicable"  # router mistake: skill doesn't fit this task
    UNKNOWN = "unknown"            # LLM failure / no skill applied


class Confidence(str, Enum):
    """Critic's self-rated certainty. Diagnostic only in v1 — not
    score-bearing — since LLM confidence is miscalibrated. Surfaced to
    the MetaSynth so advice can call out low-confidence patterns."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class Guidance:
    """Structured guidance injected into the LLM prompt when this skill
    is selected. All sub-fields are optional — renderer skips empty
    ones. Together they tell a future LLM call: when this skill
    applies, what to watch for, how to verify.
    """
    applies_when: str = ""
    key_insight: str = ""
    common_pitfalls: list[str] = field(default_factory=list)
    verify_before_returning: str = ""


@dataclass
class Skill:
    id: str
    name: str
    version: str
    description: str
    # Routing surface — what the retriever + filter + selector see.
    signals_match: list[str] = field(default_factory=list)
    preconditions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    status: SkillStatus = SkillStatus.CANDIDATE
    author: str = "auto"
    # SSL Scheduling layer (2604.24026) — short imperative intent
    # used as the canonical query-match surface.
    intent: str = ""
    io_schema: dict = field(default_factory=dict)
    # Invocation body — prompt-augmenting guidance rather than
    # executable code. The engine renders this into the LLM prompt
    # when the skill is the top-1 retrieval hit; the LLM writes the
    # actual task code each time, informed by the guidance.
    guidance: Guidance = field(default_factory=Guidance)
    # Cohere embed-v4 vector of the full YAML body. Populated on add
    # by the Synthesizer so the next synth pass can reject duplicates
    # via cosine similarity against the active bank. Stays empty for
    # skills loaded from legacy on-disk YAMLs (lazy-filled if asked).
    embedding: list[float] = field(default_factory=list)
    # Customer-facing lock: skills marked do_not_retire are exempt from
    # contribution-score retirement and bank-cap eviction. Use for
    # compliance / business-required skills the customer needs to keep
    # regardless of measured contribution. Default False keeps the
    # paper-experiment behavior unchanged.
    do_not_retire: bool = False
    created_at: datetime = field(default_factory=_now)
    updated_at: datetime = field(default_factory=_now)


@dataclass
class MetaSkill:
    """Authoring guidance for writing skills.

    MetaSkills are stored as Markdown documents with a YAML
    frontmatter header. ``body`` is the full Markdown text (including
    the ``# Meta-Skill: ...`` heading) that the Synthesizer injects
    into its prompt verbatim. Everything outside ``body`` is metadata.

    On disk, a meta-skill lives in ``meta_skills/<id>.md`` and looks
    like::

        ---
        id: default
        description: The canonical schema lock for writing skills.
        status: active
        ---
        # Meta-Skill: How to Write Skills
        ...

    Retirement never deletes the file or the row — a DEPRECATED
    meta-skill stays for audit.
    """

    id: str
    description: str
    # Which benchmark / skill-population this meta-skill advises. MBPP+
    # skills are pattern-level; SWE-bench skills are workflow-level;
    # they need different advice. Empty string means suite-agnostic
    # (legacy default). The single-active invariant is enforced per
    # suite: one ACTIVE meta-skill per suite bucket at any time.
    suite: str = ""
    body: str = ""
    status: SkillStatus = SkillStatus.ACTIVE
    created_at: datetime = field(default_factory=_now)


@dataclass
class Verdict:
    """Verbal critic output for a single task.

    Replaces the Verbal-RL paper's "verbal advantage" — a natural-language
    explanation of why the (skill, task) attempt succeeded or failed, so
    the Synthesizer/MetaSynthesizer get a rich signal rather than the
    scalar `#used / #success / #failed` counters.

    Four-way attribution + confidence: see ``Attribution`` and
    ``Confidence``. Keep ``helped`` as a derived tri-state for display
    code that hasn't migrated yet — callers that need fine-grained
    reasoning should read ``attribution`` directly.
    """

    id: str = field(default_factory=_uuid)
    task_id: Optional[str] = None
    skill_id: str = ""  # NO_SKILL_SENTINEL when no skill was applied
    round_idx: int = -1
    outcome: Outcome = Outcome.SKIPPED
    verdict_text: str = ""  # what the critic wrote
    attribution: Attribution = Attribution.UNKNOWN
    confidence: Confidence = Confidence.LOW
    pattern: str = ""  # short phrase summarising the pattern observed
    timestamp: datetime = field(default_factory=_now)

    @property
    def helped(self) -> Optional[bool]:
        """Derived tri-state for legacy display code.

        True  iff attribution == HELPED
        False iff attribution == HURT
        None  for NEUTRAL / INAPPLICABLE / UNKNOWN
        """
        if self.attribution == Attribution.HELPED:
            return True
        if self.attribution == Attribution.HURT:
            return False
        return None


@dataclass
class Capsule:
    id: str = field(default_factory=_uuid)
    skill_id: str = ""
    skill_version: str = ""
    task_id: Optional[str] = None
    context: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)
    outcome: Outcome = Outcome.SKIPPED
    output: Any = None
    error: Optional[str] = None
    validation_passed: Optional[bool] = None
    execution_time_ms: float = 0.0
    timestamp: datetime = field(default_factory=_now)
    metadata: dict = field(default_factory=dict)


@dataclass
class SkillStats:
    skill_id: str
    total_applications: int = 0
    success_count: int = 0
    fail_count: int = 0
    skip_count: int = 0
    recent_30d_success_rate: float = 0.0
    recent_7d_success_rate: float = 0.0
    avg_execution_time_ms: float = 0.0
    last_used: Optional[datetime] = None
    last_success: Optional[datetime] = None
    # Round index the skill was last applied to a task. -1 means never.
    # Used as an eviction tie-breaker when the bank is at capacity
    # (prefer evicting older unused skills over fresh ones).
    last_used_round: int = -1
    score: float = 0.5
    contexts_success: list[str] = field(default_factory=list)
    contexts_fail: list[str] = field(default_factory=list)


@dataclass
class ExecutionResult:
    outcome: Outcome
    output: Any = None
    error: Optional[str] = None
    execution_time_ms: float = 0.0
    validation_passed: Optional[bool] = None
