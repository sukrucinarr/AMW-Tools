# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Central prompt library.

Every prompt lives here so versioning is one file to diff.
"""

from __future__ import annotations

PROMPTS: dict[str, dict[str, str]] = {
    # ------------------------------------------------------------------
    # Router: pick 0 or 1 skill for the incoming task. Called before
    # the solver; its output is routed into the solver prompt as the
    # skill guidance slot (or left empty on NONE).
    # ------------------------------------------------------------------
    "select_skill": {
        "system": (
            "Route one coding task. Pick the skill whose applies_when "
            "most plausibly overlaps the task — even partial overlap "
            "is fine. A wrong pick gets logged and the curator retires "
            "unhelpful skills automatically, so bias toward picking. "
            "Answer NONE only when the shortlist is clearly off-topic "
            "for this task (e.g. a patch-workflow skill on an MBPP+ "
            "math task). "
            "Output ONE line only: either the exact skill id, or the "
            "literal word NONE. No prose, no quotes, no fences."
        ),
        "user": (
            "Task description:\n{task_text}\n\n"
            "Candidate skills ({n_candidates}):\n{candidates}\n\n"
            "Answer with a single line: the skill id, or NONE."
        ),
    },
    # ------------------------------------------------------------------
    # Runtime: task solver (always called; skill guidance optional when
    # a skill matches, omitted when it doesn't).
    # ------------------------------------------------------------------
    "solve_code": {
        "system": (
            "Solve one MBPP+ task. Output ONLY valid Python 3.10+ "
            "source for the requested function — no prose, no fences, "
            "no prints, no tests, no example calls. Match the exact "
            "function name and argument order implied by the example "
            "assert. Handle edge cases the assert hints at (empty "
            "input, negatives, off-by-one)."
        ),
        "user": (
            "Problem:\n{prompt}\n\n"
            "Example assert (format only, not grading):\n{example_assert}\n\n"
            "Skill guidance (may be empty):\n{guidance}\n\n"
            "Return the full Python source."
        ),
    },
    "solve_patch": {
        "system": (
            "Solve one SWE-bench Verified instance. Output ONLY a "
            "minimal unified diff — no prose, no fences. Use "
            "a/<path> and b/<path> headers. Keep the change as small "
            "as possible, only touch files relevant to the issue, do "
            "not modify tests, and do not change public API "
            "signatures. Preserve existing style and imports."
        ),
        "user": (
            "Repo: {repo}\nInstance: {instance_id}\n\n"
            "Problem statement:\n{problem_statement}\n\n"
            "Hints (optional):\n{hints}\n\n"
            "Skill guidance (may be empty):\n{guidance}\n\n"
            "Produce the unified diff."
        ),
    },
    # ------------------------------------------------------------------
    # Critic: per-task verbal verdict. Reads the rendered solver prompt,
    # the emitted code/patch, and the grader outcome; writes a short
    # natural-language explanation that feeds the evidence log and the
    # synthesizer.
    # ------------------------------------------------------------------
    "critic_verdict": {
        "system": (
            "A skill was injected into this task; you see the task, the "
            "skill guidance, the code or patch the agent produced, and "
            "the grader's outcome. Judge the SKILL on its own merits, "
            "independent of whether the task passed.\n"
            "\n"
            "Pick ONE attribution:\n"
            "- helped: guidance measurably steered the output toward a "
            "correct approach (even if execution later slipped).\n"
            "- hurt: guidance pushed the solver away from a viable "
            "approach it would otherwise have taken.\n"
            "- neutral: skill was applied, but the success/failure was "
            "driven by factors UNRELATED to the guidance (spec "
            "ambiguity, library bug, unrelated edit). Use this when a "
            "FAIL was caused by something the skill had no opinion on.\n"
            "- inapplicable: the router chose this skill, but the task "
            "doesn't actually match the skill's applies_when. This is "
            "a routing problem, not a skill-text problem.\n"
            "\n"
            "Prefer neutral/inapplicable over hurt when the evidence "
            "doesn't clearly show the guidance moved the output.\n"
            "\n"
            "Set confidence on your own judgment: high (evidence is "
            "unambiguous), medium (reasonable inference), low (guessing "
            "from thin signal).\n"
            "\n"
            "Output ONLY valid YAML with fields: "
            "attribution (helped|hurt|neutral|inapplicable), "
            "confidence (high|medium|low), "
            "pattern (short phrase — a generalisable lesson, not the "
            "specific error), "
            "reason (1-3 concrete sentences)."
        ),
        "user": (
            "Task prompt:\n{task_prompt}\n\n"
            "Skill guidance:\n{guidance}\n\n"
            "Agent output:\n{emitted}\n\n"
            "Grader outcome: {outcome}\n"
            "Grader error (empty on success):\n{error}\n\n"
            "Return the YAML verdict."
        ),
    },
    # ------------------------------------------------------------------
    # Synth: produce a new guidance skill from a failure cluster.
    # The LLM writes structured YAML whose `guidance` subfields augment
    # future prompts. MetaSkill authoring guidance is injected so the
    # Synthesizer follows the domain-specific rules the MetaSynthesizer
    # has distilled.
    # ------------------------------------------------------------------
    "synthesize_skill": {
        "system": (
            "Write ONE new guidance skill from the failure cluster "
            "below. The skill is not executed — its text will be "
            "injected into a future LLM prompt before that LLM "
            "re-attempts a similar task. "
            "Output ONLY valid YAML (no !!python/* tags) under "
            "{char_budget} chars. "
            "Rules: "
            "(1) Describe a class of tasks, not the specific ones in "
            "the trace; no task-id or instance-id lookups. "
            "(2) signals_match = 2-4 abstract task-shape words that "
            "fit dozens of future tasks. Not the specific math / "
            "domain / callable words from the trace. Never benchmark "
            "or language names, never generic words. "
            "(3) Populate at least applies_when + one of "
            "key_insight / common_pitfalls. "
            "(4) Do not duplicate any skill in the active bank below "
            "— an embedding check will reject near-duplicates. "
            "(5) Follow the active meta-skill's authoring advice. "
            "(6) No embedded quotes inside scalar values — "
            "rephrase rather than quoting a word mid-sentence."
        ),
        "user": (
            "Active meta-skill authoring guidance (schema lock; follow "
            "exactly):\n{authoring_guidance}\n\n"
            "Representative error logs from the failure cluster "
            "(includes task inputs / requirements, full traces):\n"
            "{trace}\n\n"
            "Failure capsules (inputs + outputs + errors):\n"
            "{capsule_summary}\n\n"
            "Current ACTIVE skill bank (do NOT duplicate):\n"
            "{active_bank}\n\n"
            "Prior-attempt feedback (FIX BEFORE SUBMITTING AGAIN):\n"
            "{prior_issues}\n\n"
            "Budget: keep the full YAML under {char_budget} chars. "
            "Required fields: id, name, version, description, intent, "
            "signals_match, tags, status='active', author, guidance. "
            "`guidance` is a mapping with sub-fields: applies_when, "
            "key_insight, common_pitfalls (list), "
            "verify_before_returning."
        ),
    },
    "bootstrap_skill": {
        "system": (
            "Write ONE guidance skill from a single cold-miss task "
            "(no failure cluster yet). Output ONLY valid YAML. "
            "Rules: "
            "(1) signals_match = 2-4 task-shape words. Never benchmark "
            "names (mbpp, swebench), language names (python), or "
            "generic words (function, code, assert, def). "
            "(2) applies_when + key_insight describe the class of "
            "tasks this shape represents, not this exact task. "
            "(3) Populate at least applies_when + one of "
            "key_insight / common_pitfalls. "
            "(4) No embedded quotes inside scalar values."
        ),
        "user": (
            "Task description:\n{description}\n\n"
            "Task inputs (keys only):\n{input_keys}\n\n"
            "Task triggers / tags:\n{triggers}\n\n"
            "Return a YAML skill with fields: id, name, version, "
            "description, intent, io_schema, signals_match, tags, "
            "status='candidate', author, guidance. "
            "`guidance` sub-fields: applies_when, key_insight, "
            "common_pitfalls (list), verify_before_returning."
        ),
    },
    # ------------------------------------------------------------------
    # MetaSynth: produce ONE meta-skill for a specific suite. Output
    # is the exact contents of a single ``<id>.md`` file — Markdown
    # with a ``---``-fenced metadata header on top.
    #
    # The meta-skill body is AUTHORING ADVICE only: what tends to make
    # a good skill in this suite, what to avoid. It is NOT the Skill
    # schema — the schema is fixed in the ``synthesize_skill`` prompt.
    # Write rules, not documentation about what a meta-skill is.
    # ------------------------------------------------------------------
    "synthesize_metaskill": {
        "system": (
            "Write authoring advice (a meta-skill) that the Skill "
            "Synthesizer will follow next time it writes new skills "
            "for the ``{suite}`` suite. "
            "Output ONLY the contents of a ``<id>.md`` file — a "
            "Markdown document whose first block is a ``---``-fenced "
            "metadata header, then the advice body. No surrounding "
            "code fences. Shape:\n\n"
            "---\n"
            "id: <kebab-case id>\n"
            "description: <one-line summary>\n"
            "suite: {suite}\n"
            "status: candidate\n"
            "---\n"
            "<advice body>\n\n"
            "Rules: "
            "(1) Body ≤ {char_budget} chars. "
            "(2) Body is pure advice — short ## Do / ## Don't "
            "bullets. Do NOT explain what a meta-skill is, restate "
            "the Skill schema, or describe your own role. "
            "(3) Prefer negative constraints ('don't X') over "
            "positive directives. "
            "(4) Advice must be grounded in the verdict evidence "
            "below — no generic best-practice platitudes. "
            "(5) No routing rules, no skill-name pairs, no "
            "references to other benchmarks or languages."
        ),
        "user": (
            "Target suite: {suite}\n\n"
            "Prior active meta-skill for this suite — treat it as a "
            "starting draft. Keep rules the verdict evidence still "
            "supports; revise or drop rules the evidence contradicts; "
            "add NEW rules only when a pattern below repeats across "
            "skills:\n{prior_metaskill}\n\n"
            "Recent verdicts from the critic, grouped by pattern. Each "
            "block includes helped/hurt counts, sample verdict text, "
            "and the guidance of every skill cited — that skill text "
            "is what your advice must critique:\n{verdict_summary}\n\n"
            "Current ACTIVE skill bank (sample):\n{skill_sample}\n\n"
            "Return the exact contents of the .md file."
        ),
    },
}
