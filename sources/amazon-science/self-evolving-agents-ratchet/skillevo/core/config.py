# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Global configuration.

Every runtime artifact lives under ``results/`` at the repo root:
the skill bank, the meta-skill bank, per-dataset SQLite files, the
solver cache, round checkpoints, and per-run loop output dirs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@dataclass
class Config:
    # ---------------- Paths ----------------
    repo_root: Path = field(default_factory=_repo_root)
    results_dir: Path = field(default_factory=lambda: _repo_root() / "results")
    skills_dir: Path = field(
        default_factory=lambda: _repo_root() / "results" / "skills"
    )
    meta_skills_dir: Path = field(
        default_factory=lambda: _repo_root() / "results" / "meta-skills"
    )
    # Current working DB. ``run_skill_loop.py`` assigns the suite-
    # scoped path (``results/<suite>/history.db``) into this field at
    # the start of each run; downstream modules (CheckpointManager,
    # capsule pruner) read it from there.
    # Suite-agnostic CLI commands (``skillevo skill list``, etc.)
    # fall back to the default ``bank.db`` — which only holds the
    # skill / meta-skill tables, never capsules or verdicts.
    db_path: Path = field(
        default_factory=lambda: _repo_root() / "results" / "bank.db"
    )

    # ---------------- Skill bank ----------------
    # Nothing is ever deleted. Skills retire (marked DEPRECATED) but
    # stay in the DB with their full evidence log. Skills ship
    # ACTIVE on creation; the active meta-skill is the schema gate.

    # Hard cap on ACTIVE skills. When full and a new skill is being
    # added, the lowest-scoring ACTIVE is demoted to DEPRECATED.
    skill_bank_max: int = 100

    # YAML length budget for a single skill. Oversized output triggers
    # re-synthesis up to skill_synth_max_retries attempts. Set generously
    # enough that synthesis rarely spends its budget on retry loops, while
    # staying within the router's full-bank injection budget
    # (router_full_bank_max × skill_max_chars).
    skill_max_chars: int = 1500
    skill_synth_max_retries: int = 10

    # Max cosine similarity (Cohere embed-v4 over full YAML) allowed
    # between a newly-synthesised skill and any ACTIVE skill. >= this
    # threshold → treated as a duplicate, the Synthesizer re-asks
    # with the duplicate's id as feedback.
    #
    # A tight threshold keeps the bank diverse. When near-duplicates
    # survive, they compete for the same retrieval slot and the router
    # is more likely to select an over-general skill, so synthesis is
    # instead pushed to find genuinely new angles.
    skill_dup_similarity_threshold: float = 0.85

    # Pattern canonicalization (synthesizer.pattern_canon): groups
    # near-duplicate critic-generated pattern labels into one
    # equivalence class before the Synthesizer clusters by pattern.
    # Same cosine threshold as the skill dedup above, by default, so
    # the "are these the same concept?" bar matches across both checks.
    # Without it, free-text labels fragment and few clusters reach
    # min_cluster_size.
    pattern_canon_threshold: float = 0.85
    # Skip synth on a cluster whose canonical pattern is already
    # well-covered by an existing ACTIVE skill (cosine ≥ this vs.
    # the skill's ``applies_when``). Saves LLM cost and stops the
    # bank from accumulating near-duplicate skills addressing the
    # same concept. Set to ``>=1.0`` to disable.
    pattern_canon_already_covered_threshold: float = 0.85

    # Retirement:
    #     contribution = (successes - failures) / total_tasks_since_added
    # Retire when total_tasks_since_added ≥ skill_retire_min_tasks AND
    # contribution ≤ skill_retire_contribution_threshold.
    #
    # Both values guard against premature retirement. A low min_tasks
    # decides on thin evidence, and a threshold at exactly break-even
    # culls marginally-positive skills on unlucky early draws, so
    # min_tasks is set high enough to accumulate evidence and the
    # threshold tolerates a small negative contribution.
    skill_retire_min_tasks: int = 100
    skill_retire_contribution_threshold: float = -0.10

    # ---------------- Meta-skill bank ----------------
    # At most ONE ACTIVE meta-skill per suite. Creating a new one
    # retires the same-suite prior; nothing is deleted.

    metaskill_max_chars: int = 1000
    metaskill_synth_max_retries: int = 10
    # Cadence: refresh when EITHER threshold is crossed since the
    # current active meta-skill for this suite was installed.
    #
    # Pinned to effectively-never by default: automatic refresh costs a
    # substantial share of a run's wall time for little measured gain.
    # The shipped default meta-skills stay ACTIVE; MetaSynthesizer.run()
    # can still be triggered via the ``skillevo synth metaskills`` CLI
    # or by passing ``--meta-every N`` to run_skill_loop.py.
    metaskill_refresh_every_rounds: int = 1_000_000
    metaskill_refresh_every_tasks: int = 10_000_000

    # ---------------- Evidence windows ----------------
    # Both synthesisers look at a bounded slice of recent history so
    # the LLM context stays stable: early rounds don't starve, later
    # rounds don't overflow. Windows are expressed in ROUNDS (not days)
    # because a round is the only meaningful tick.
    #
    # Synthesizer (reads failure capsules): last W training rounds.
    # Same error + same skill across rounds is a genuinely hotter
    # cluster, so cross-round aggregation is desirable. W must be wide
    # enough that patterns reach min_cluster_size within the window;
    # too narrow a window starves evidence-driven synthesis without
    # relaxing the quality gate.
    synth_lookback_rounds: int = 6
    # MetaSynthesizer (reads verdicts): last W rounds of critic
    # output. Matches the refresh cadence by default so evidence and
    # cadence scale together.
    metasynth_lookback_rounds: int = 5
    # Per-skill verdict cap inside _summarise_verdicts. Stops a hot
    # skill from dominating; the remainder is rolled into a one-line
    # tail summary (N more, helped=H hurt=K).
    metasynth_max_verdicts_per_skill: int = 20

    # ---------------- Scoring ----------------
    # Wilson-LB + recency weighted score for the SkillStats materialised
    # from capsule outcomes.
    score_wilson_weight: float = 0.8
    score_recency_weight: float = 0.2
    recency_half_life_days: int = 30

    # ---------------- Router ----------------
    # Skill selection is LLM-decided with a two-stage fan-in:
    #   * Bank ≤ router_full_bank_max: every skill goes into the LLM
    #     prompt and it picks 0 or 1.
    #   * Otherwise pre-filter to the union of tf-idf top-K and embed
    #     top-K (deduped), then hand the shortlist to the LLM.
    router_full_bank_max: int = 20
    router_tfidf_top_k: int = 10
    router_embed_top_k: int = 10

    # Inline skill bootstrap (online cold-miss path). Off by default.
    inline_bootstrap: bool = field(
        default_factory=lambda: os.environ.get(
            "SKILLEVO_INLINE_BOOTSTRAP", "0"
        ).lower()
        in ("1", "true", "yes")
    )

    # ---------------- Ablation switches ----------------
    # Mutually-orthogonal knobs set by the ablation runner to disable
    # individual Ratchet components for A/B analysis. Defaults = full
    # system; set via CLI flags on ``run_skill_loop.py``.
    #
    # A1 (NO-SKILLS): Router always returns no skill → pure base LLM
    #   with solver cache / retry / round structure but zero bank use.
    #   Measures the ceiling without learned skills.
    # A2 (RETRIEVAL-ONLY): Router picks top-1 retrieval (tf-idf ∪ embed
    #   shortlist, rank-0) WITHOUT the ``select_skill`` LLM gate.
    #   Measures the LLM-as-gate contribution.
    # A3 (NO-META): Synthesizer runs with empty ``authoring_guidance``
    #   (the schema-lock + priors that the active meta-skill injects).
    #   Measures whether meta-skills add signal over the base prompt.
    force_no_skill: bool = False
    retrieval_only: bool = False
    no_meta_injection: bool = False

    # ---------------- Per-call-site LLM temperatures ----------------
    # Bedrock Converse omits temperature by default, which leaves the
    # model at its own default. Variance is useful for training and
    # synthesis but not for eval or classification, so each call site
    # sets its own value:
    #   * Router ``select_skill``: classification, no benefit from
    #     variance.
    #   * Solver eval pass: measurement; just enough to avoid mode
    #     collapse on near-duplicate tasks.
    #   * Solver train pass: keep variance so synthesis sees diverse
    #     failures.
    #   * Critic ``critic_verdict``: stable across reruns of the same
    #     (task, skill) pair.
    #   * Synthesizer / MetaSynthesizer: modest creativity for prose.
    #
    # Some models reject ``temperature`` outright.
    # ``skillevo.llm.client._model_accepts_sampling`` guards this: the
    # values below are dropped for those models and the effective
    # temperature is the model's own default. Extend that guard list as
    # needed.
    temp_router: float = 0.0
    temp_solver_eval: float = 0.2
    temp_solver_train: float = 0.7
    temp_critic: float = 0.2
    temp_synth_skill: float = 0.7
    temp_synth_metaskill: float = 0.5
    temp_bootstrap: float = 0.7

    # ---------------- Bedrock LLM + embeddings ----------------
    # Single backend. Tests inject canned LLMClient / Embedder
    # objects directly via DI.
    bedrock_region: str = field(
        default_factory=lambda: os.environ.get("AWS_REGION", "us-east-1")
    )
    bedrock_llm_model_id: str = field(
        default_factory=lambda: os.environ.get(
            "SKILLEVO_BEDROCK_MODEL_ID", "global.anthropic.claude-opus-4-7"
        )
    )
    bedrock_embed_model_id: str = field(
        default_factory=lambda: os.environ.get(
            "SKILLEVO_BEDROCK_EMBED_MODEL_ID", "global.cohere.embed-v4:0"
        )
    )
    bedrock_max_tokens: int = field(
        default_factory=lambda: int(os.environ.get("SKILLEVO_BEDROCK_MAX_TOKENS", "8192"))
    )
    bedrock_fallback_model_id: str = field(
        default_factory=lambda: os.environ.get(
            "SKILLEVO_BEDROCK_FALLBACK_MODEL_ID",
            "global.anthropic.claude-sonnet-4-6",
        )
    )
    bedrock_max_retries: int = field(
        default_factory=lambda: int(os.environ.get("SKILLEVO_BEDROCK_MAX_RETRIES", "3"))
    )
    bedrock_retry_base_delay_s: float = field(
        default_factory=lambda: float(
            os.environ.get("SKILLEVO_BEDROCK_RETRY_BASE_DELAY_S", "0.5")
        )
    )
    bedrock_retry_max_delay_s: float = field(
        default_factory=lambda: float(
            os.environ.get("SKILLEVO_BEDROCK_RETRY_MAX_DELAY_S", "8.0")
        )
    )


_config: Config | None = None


def _ensure_dirs(cfg: Config) -> None:
    cfg.results_dir.mkdir(parents=True, exist_ok=True)
    cfg.skills_dir.mkdir(parents=True, exist_ok=True)
    cfg.meta_skills_dir.mkdir(parents=True, exist_ok=True)


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
        _ensure_dirs(_config)
    return _config


def set_config(cfg: Config) -> None:
    global _config
    _config = cfg
    _ensure_dirs(cfg)
