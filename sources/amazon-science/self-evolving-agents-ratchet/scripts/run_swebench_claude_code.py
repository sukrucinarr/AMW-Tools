# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""SWE-bench skill-loop with Claude Code CLI as the solver.

This script runs the full Ratchet self-evolving loop on SWE-bench tasks
but uses Claude Code CLI (with file browsing, code execution, iterative
refinement) instead of a single blind LLM call.

Skills are injected as CLAUDE.md in the repo checkout before each task.
The rest of the loop (router, critic, synthesizer, curator) runs unchanged.

Usage:
    python scripts/run_swebench_claude_code.py [--rounds 30] [--seed 42]
    python scripts/run_swebench_claude_code.py --condition a1_no_injection --seed 42

Architecture:
    1. Load SWE-bench subset (train/eval split)
    2. For each round:
       a. EVAL: Route → inject CLAUDE.md → Claude Code CLI → git diff → Docker eval
       b. TRAIN: Same pipeline, but with temperature/exploration
       c. CRITIC: LLM-based verdict (helped/hurt/neutral) per capsule
       d. SYNTH: Create new skills from failure clusters
       e. CURATE: Retire under-performers, enforce cap
    3. Save loop.json, capsules, skills for analysis
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from skillevo.core.types import (
    Attribution,
    Capsule,
    Confidence,
    ExecutionResult,
    Guidance,
    Outcome,
    Skill,
    Verdict,
)
from skillevo.engine.critic import Critic
from skillevo.engine.solver_claude_code import ClaudeCodeSolver
from skillevo.evaluator.datasets.swebench import (
    SWEBenchTask,
    checkout_repo,
    evaluate_patch_docker,
    get_agent_patch,
    load_swebench_dataset,
    select_tasks,
)
from skillevo.llm.client import get_llm_client
from skillevo.llm.prompts import PROMPTS
from skillevo.observability.logger import get_logger

logger = get_logger("run_swebench_cc")

RESULTS_DIR = REPO_ROOT / "results" / "swebench_cc"
DEFAULT_SUBSET = REPO_ROOT / "results" / "subsets" / "swebench_hard150_t90_e60_seed42.json"


def load_subset(subset_path: Path) -> tuple[list[SWEBenchTask], list[str], list[str]]:
    """Load the pre-selected train/eval split."""
    with open(subset_path) as f:
        meta = json.load(f)
    train_ids = meta["train_ids"]
    eval_ids = meta["eval_ids"]

    all_tasks = load_swebench_dataset()
    by_id = {t.instance_id: t for t in all_tasks}

    train_tasks = [by_id[tid] for tid in train_ids if tid in by_id]
    eval_tasks = [by_id[tid] for tid in eval_ids if tid in by_id]
    return train_tasks + eval_tasks, train_ids, eval_ids


def _render_guidance_md(skill: Skill) -> str:
    """Render skill guidance as CLAUDE.md content."""
    g = skill.guidance
    lines = [
        "# Skill Guidance",
        "",
        f"**Skill:** `{skill.id}` (v{skill.version})",
        "",
    ]
    if g.applies_when:
        lines += ["## When This Applies", g.applies_when, ""]
    if g.key_insight:
        lines += ["## Key Insight", g.key_insight, ""]
    if g.common_pitfalls:
        lines += ["## Common Pitfalls"]
        for p in g.common_pitfalls:
            lines.append(f"- {p}")
        lines.append("")
    if g.verify_before_returning:
        lines += ["## Verify Before Returning", g.verify_before_returning, ""]
    return "\n".join(lines)


class SWEBenchClaudeCodeLoop:
    """The self-evolving loop using Claude Code CLI."""

    def __init__(
        self,
        *,
        run_id: str,
        train_tasks: list[SWEBenchTask],
        eval_tasks: list[SWEBenchTask],
        rounds: int = 30,
        seed: int = 42,
        timeout: int = 600,
        skill_bank_max: int = 50,
        retire_min_tasks: int = 30,
        retire_threshold: float = -0.10,
        no_injection: bool = False,
        work_dir: Path | None = None,
        parallel: int = 8,
        synth_lookback_rounds: int = 5,
        synth_min_cluster: int = 3,
        synth_max_per_round: int = 2,
        skill_max_chars: int = 1200,
        min_rounds: int = 20,
        min_delta: float = 0.0,
        rollback_threshold: float = 0.10,
        rollback_consecutive: int = 5,
    ):
        self.run_id = run_id
        self.train_tasks = train_tasks
        self.eval_tasks = eval_tasks
        self.rounds = rounds
        self.seed = seed
        self.timeout = timeout
        self.skill_bank_max = skill_bank_max
        self.retire_min_tasks = retire_min_tasks
        self.retire_threshold = retire_threshold
        self.no_injection = no_injection
        self.parallel = parallel
        self.synth_lookback_rounds = synth_lookback_rounds
        self.synth_min_cluster = synth_min_cluster
        self.synth_max_per_round = synth_max_per_round
        self.skill_max_chars = skill_max_chars
        self.min_rounds = min_rounds
        self.min_delta = min_delta
        self.rollback_threshold = rollback_threshold
        self.rollback_consecutive = rollback_consecutive

        self.run_dir = RESULTS_DIR / run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.skills_dir = self.run_dir / "skills"
        self.skills_dir.mkdir(exist_ok=True)
        self.work_dir = work_dir or Path(tempfile.mkdtemp(prefix="skillevo_cc_repos_"))
        self.work_dir.mkdir(parents=True, exist_ok=True)

        self.solver = ClaudeCodeSolver(
            timeout=timeout,
            work_dir=self.work_dir,
        )
        self.critic = Critic()
        self._llm = None

        self.skills: dict[str, Skill] = {}
        self.capsules: list[dict] = []
        self.verdicts: list[Verdict] = []
        self._synthesised_signatures: set[str] = set()
        self.loop_state: dict = {
            "run_id": run_id,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "config": {
                "rounds": rounds,
                "seed": seed,
                "timeout": timeout,
                "skill_bank_max": skill_bank_max,
                "retire_min_tasks": retire_min_tasks,
                "retire_threshold": retire_threshold,
                "no_injection": no_injection,
                "solver": "claude-code-cli",
                "n_train": len(train_tasks),
                "n_eval": len(eval_tasks),
                "synth_lookback_rounds": synth_lookback_rounds,
                "synth_min_cluster": synth_min_cluster,
                "synth_max_per_round": synth_max_per_round,
                "min_rounds": min_rounds,
                "min_delta": min_delta,
                "rollback_threshold": rollback_threshold,
                "rollback_consecutive": rollback_consecutive,
            },
            "rounds": [],
            "early_stopped": False,
            "early_stop_reason": None,
        }

        self._best_pass: float = -1.0
        self._best_round: int = -1
        self._consecutive_regressions: int = 0
        self._last_eval_pass: float | None = None

        self._load_existing_skills()
        self._load_existing_state()
        self._save_config()

    @property
    def llm(self):
        if self._llm is None:
            self._llm = get_llm_client()
        return self._llm

    def _load_existing_state(self):
        """Resume: reload loop.json, capsules, and verdicts from prior rounds."""
        loop_path = self.run_dir / "loop.json"
        if not loop_path.exists():
            return
        try:
            data = json.loads(loop_path.read_text())
        except Exception:
            return
        prior_rounds = data.get("rounds", [])
        if not prior_rounds:
            return
        self.loop_state["rounds"] = prior_rounds

        for round_idx in range(len(prior_rounds)):
            round_dir = self.run_dir / f"round_{round_idx:02d}"
            for jsonl_name in ("eval_capsules.jsonl", "train_capsules.jsonl"):
                path = round_dir / jsonl_name
                if path.exists():
                    for line in path.read_text().splitlines():
                        if line.strip():
                            self.capsules.append(json.loads(line))
            verdicts_path = round_dir / "verdicts.jsonl"
            if verdicts_path.exists():
                for line in verdicts_path.read_text().splitlines():
                    if not line.strip():
                        continue
                    vd = json.loads(line)
                    self.verdicts.append(Verdict(
                        task_id=vd.get("task_id"),
                        skill_id=vd.get("skill_id", ""),
                        round_idx=round_idx,
                        attribution=Attribution(vd["attribution"]),
                        confidence=Confidence(vd["confidence"]),
                        pattern=vd.get("pattern", ""),
                        verdict_text=vd.get("verdict_text", ""),
                    ))

        for r in prior_rounds:
            ep = r.get("eval_pass_at_1", 0)
            if ep > self._best_pass:
                self._best_pass = ep
                self._best_round = r.get("round_idx", -1)
            self._last_eval_pass = ep

        logger.info(
            "Resumed from round %d (%d capsules, %d verdicts, %d skills, best=%.3f@r%d)",
            len(prior_rounds), len(self.capsules), len(self.verdicts),
            len(self.skills), self._best_pass, self._best_round,
        )

    def _load_existing_skills(self):
        """Resume: load any skills already in the skills dir."""
        import yaml
        for f in self.skills_dir.glob("*.yaml"):
            try:
                with open(f) as fh:
                    data = yaml.safe_load(fh)
                if data and data.get("status") == "active":
                    skill = self._dict_to_skill(data)
                    self.skills[skill.id] = skill
            except Exception:
                pass
        if self.skills:
            logger.info("Resumed with %d active skills", len(self.skills))

    def _dict_to_skill(self, data: dict) -> Skill:
        from skillevo.core.types import Guidance
        g = data.get("guidance", {})
        return Skill(
            id=data["id"],
            name=data.get("name", ""),
            version=data.get("version", "1"),
            description=data.get("description", ""),
            signals_match=data.get("signals_match", []),
            preconditions=data.get("preconditions", []),
            tags=data.get("tags", []),
            status=data.get("status", "active"),
            author=data.get("author", "auto"),
            intent=data.get("intent", ""),
            io_schema=data.get("io_schema", {}),
            guidance=Guidance(
                applies_when=g.get("applies_when", ""),
                key_insight=g.get("key_insight", ""),
                common_pitfalls=g.get("common_pitfalls", []),
                verify_before_returning=g.get("verify_before_returning", ""),
            ),
            embedding=data.get("embedding", []),
        )

    def _save_config(self):
        cfg_path = self.run_dir / "config.json"
        with open(cfg_path, "w") as f:
            json.dump(self.loop_state["config"], f, indent=2)

    def _save_loop_state(self):
        with open(self.run_dir / "loop.json", "w") as f:
            json.dump(self.loop_state, f, indent=2)

    def _route_task(self, task: SWEBenchTask) -> Skill | None:
        """LLM-based routing: same select_skill prompt as the original loop.

        Matches the original Router._llm_pick() path so the only
        experimental difference is the solver (CLI vs single LLM call).
        """
        if self.no_injection or not self.skills:
            return None

        shortlist = list(self.skills.values())
        if not shortlist:
            return None

        tpl = PROMPTS["select_skill"]
        candidates_text = "\n".join(
            f"- id={s.id}  applies_when: {s.guidance.applies_when[:120]}"
            for s in shortlist[:20]
        )
        task_text = task.problem_statement[:2000]
        user = tpl["user"].format(
            task_text=task_text,
            n_candidates=len(shortlist),
            candidates=candidates_text,
        )
        try:
            resp = self.llm.complete(user, system=tpl["system"], temperature=0.0)
            picked_id = resp.text.strip().split("\n")[0].strip().strip('"').strip("'")
            if picked_id.upper() == "NONE":
                return None
            by_id = {s.id: s for s in shortlist}
            return by_id.get(picked_id)
        except Exception as exc:
            logger.warning("router LLM failed: %s", exc)
            return None

    def _run_task(
        self, task: SWEBenchTask, *, is_eval: bool
    ) -> dict:
        """Run a single task through the solver, return capsule dict."""
        skill = self._route_task(task)
        agent_task = task.to_agent_task()

        t0 = time.time()
        result = self.solver.run(agent_task, skill=skill)
        wall_sec = time.time() - t0

        patch = (result.output or {}).get("patch", "")
        passed = False

        if patch.strip():
            try:
                eval_result = evaluate_patch_docker(
                    instance_id=task.instance_id,
                    agent_patch=patch,
                    run_id=self.run_id,
                )
                passed = eval_result.get("passed", False)
            except Exception as exc:
                logger.warning("docker eval failed %s: %s", task.instance_id, exc)

        capsule = {
            "task_id": task.instance_id,
            "skill_id": skill.id if skill else None,
            "outcome": "success" if passed else "fail",
            "is_eval": is_eval,
            "patch_bytes": len(patch),
            "wall_sec": wall_sec,
            "cost_usd": (result.output or {}).get("cost_usd", 0),
            "num_turns": (result.output or {}).get("num_turns", 0),
            "files_edited": (result.output or {}).get("files_edited", []),
            "error": result.error,
        }
        return capsule

    def _run_tasks_parallel(
        self,
        tasks: list[SWEBenchTask],
        *,
        is_eval: bool,
        round_idx: int,
    ) -> list[dict]:
        """Run tasks in parallel using a thread pool."""
        if self.parallel <= 1:
            caps = []
            for task in tasks:
                cap = self._run_task(task, is_eval=is_eval)
                cap["round_idx"] = round_idx
                caps.append(cap)
            return caps

        results: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=self.parallel) as executor:
            future_to_id = {
                executor.submit(self._run_task, task, is_eval=is_eval): task.instance_id
                for task in tasks
            }
            for future in as_completed(future_to_id):
                tid = future_to_id[future]
                try:
                    cap = future.result()
                    cap["round_idx"] = round_idx
                except Exception as exc:
                    logger.error("task %s raised: %s", tid, exc)
                    cap = {
                        "task_id": tid,
                        "skill_id": None,
                        "outcome": "fail",
                        "is_eval": is_eval,
                        "patch_bytes": 0,
                        "wall_sec": 0,
                        "cost_usd": 0,
                        "num_turns": 0,
                        "files_edited": [],
                        "error": str(exc),
                        "round_idx": round_idx,
                    }
                results[tid] = cap

        return [results[t.instance_id] for t in tasks]

    def _compute_skill_stats(self) -> dict[str, dict]:
        """Compute per-skill contribution from verdicts (preferred) and capsules.

        Verdict-based scoring: HELPED=+1, HURT=-1, NEUTRAL/UNKNOWN=0.
        Falls back to capsule success/fail if no verdicts available.
        """
        stats: dict[str, dict] = {}

        verdict_counts: dict[str, dict] = defaultdict(
            lambda: {"helped": 0, "hurt": 0, "neutral": 0, "trials": 0}
        )
        for v in self.verdicts:
            if not v.skill_id or v.skill_id == "NO_SKILL":
                continue
            vc = verdict_counts[v.skill_id]
            vc["trials"] += 1
            if v.attribution == Attribution.HELPED:
                vc["helped"] += 1
            elif v.attribution == Attribution.HURT:
                vc["hurt"] += 1
            else:
                vc["neutral"] += 1

        for sid, vc in verdict_counts.items():
            if vc["trials"] > 0:
                stats[sid] = {
                    "trials": vc["trials"],
                    "successes": vc["helped"],
                    "failures": vc["hurt"],
                    "contribution": (vc["helped"] - vc["hurt"]) / vc["trials"],
                }

        for cap in self.capsules:
            sid = cap.get("skill_id")
            if not sid or sid in stats:
                continue
            if sid not in stats:
                stats[sid] = {"successes": 0, "failures": 0, "trials": 0}
            stats[sid]["trials"] += 1
            if cap["outcome"] == "success":
                stats[sid]["successes"] += 1
            else:
                stats[sid]["failures"] += 1
        for sid, s in stats.items():
            if "contribution" not in s:
                s["contribution"] = (
                    (s["successes"] - s["failures"]) / s["trials"]
                    if s["trials"] > 0
                    else 0.0
                )
        return stats

    def _retire_skills(self):
        """Retire under-performing skills based on contribution scores."""
        stats = self._compute_skill_stats()
        retired = []
        for sid, s in stats.items():
            if sid not in self.skills:
                continue
            if (
                s["trials"] >= self.retire_min_tasks
                and s["contribution"] <= self.retire_threshold
            ):
                del self.skills[sid]
                retired.append(sid)
                logger.info(
                    "Retired %s (c=%.3f, n=%d)", sid, s["contribution"], s["trials"]
                )
        return retired

    def _enforce_cap(self):
        """If over cap, evict lowest-contribution skills."""
        if len(self.skills) <= self.skill_bank_max:
            return []
        stats = self._compute_skill_stats()
        ranked = sorted(
            self.skills.keys(),
            key=lambda sid: stats.get(sid, {}).get("contribution", 0),
        )
        evicted = []
        while len(self.skills) > self.skill_bank_max and ranked:
            sid = ranked.pop(0)
            del self.skills[sid]
            evicted.append(sid)
        return evicted

    # ---------------------------------------------------------------- Critic

    def _run_critic(
        self, capsule_dicts: list[dict], round_idx: int
    ) -> list[Verdict]:
        """Run the LLM critic on each train capsule that had a skill."""
        verdicts = []
        for cap in capsule_dicts:
            skill_id = cap.get("skill_id")
            skill = self.skills.get(skill_id) if skill_id else None

            typed_capsule = Capsule(
                task_id=cap["task_id"],
                skill_id=skill_id or "",
                outcome=Outcome(cap["outcome"]),
                inputs={"problem_statement": cap.get("problem_statement", "")},
                output={"patch": "(patch)" if cap.get("patch_bytes", 0) > 0 else ""},
                error=cap.get("error") or None,
                context={"tags": ["swe-bench"]},
            )

            verdict = self.critic.judge(
                typed_capsule, skill=skill, round_idx=round_idx
            )
            verdicts.append(verdict)
            self.verdicts.append(verdict)
            logger.debug(
                "  critic %s → %s (conf=%s pattern=%s)",
                cap["task_id"],
                verdict.attribution.value,
                verdict.confidence.value,
                verdict.pattern,
            )
        return verdicts

    # ---------------------------------------------------------------- Synthesizer

    def _run_synthesizer(self, round_idx: int) -> list[str]:
        """Create new skills from failure clusters using critic verdicts.

        Two-pass clustering (mirrors the original Synthesizer):
        1. Evidence pass: cluster verdicts by critic pattern (excludes
           noise labels and HELPED/INAPPLICABLE).
        2. Error-head backfill: FAIL capsules not covered by pass 1 get
           clustered by error text. This is how the loop bootstraps at
           round 0 when the bank is empty and all verdicts are "no-skill".
        """
        min_round = max(0, round_idx - self.synth_lookback_rounds + 1)

        # All verdicts in the lookback window (for attribution filter).
        all_window_verdicts = [
            v for v in self.verdicts
            if v.round_idx >= min_round
            and v.attribution in (Attribution.HURT, Attribution.NEUTRAL, Attribution.UNKNOWN)
        ]

        # Pass 1: verdict-pattern clusters (skip noise labels).
        pattern_verdicts = [
            v for v in all_window_verdicts
            if v.pattern not in ("no-skill", "critic-unavailable", "parse-error", "unlabeled")
        ]

        clusters: dict[str, list[Verdict]] = defaultdict(list)
        covered_task_ids: set[str] = set()
        for v in pattern_verdicts:
            clusters[v.pattern].append(v)
            covered_task_ids.add(v.task_id)

        # Pass 2: error-head backfill for FAIL capsules without a
        # usable verdict pattern (bootstrap path).
        window_capsules = [
            c for c in self.capsules
            if c.get("round_idx", -1) >= min_round
            and c.get("outcome") == "fail"
            and not c.get("is_eval")
            and c["task_id"] not in covered_task_ids
        ]
        if window_capsules:
            err_clusters: dict[str, list[dict]] = defaultdict(list)
            for c in window_capsules:
                err_head = (c.get("error") or "unknown")[:80].strip()
                err_clusters[err_head].append(c)
            for err_head, caps in err_clusters.items():
                if len(caps) >= self.synth_min_cluster:
                    sig = f"err::{err_head}"
                    fake_verdicts = [
                        Verdict(
                            task_id=c["task_id"],
                            skill_id=c.get("skill_id") or "NO_SKILL",
                            round_idx=c.get("round_idx", round_idx),
                            outcome=Outcome.FAIL,
                            verdict_text=f"no skill applied; error: {err_head}",
                            attribution=Attribution.UNKNOWN,
                            confidence=Confidence.LOW,
                            pattern=sig,
                        )
                        for c in caps
                    ]
                    clusters[sig] = fake_verdicts

        if not clusters:
            return []

        ordered = sorted(clusters.items(), key=lambda kv: -len(kv[1]))
        created: list[str] = []

        for sig, cluster_verdicts in ordered:
            if len(cluster_verdicts) < self.synth_min_cluster:
                continue
            if len(created) >= self.synth_max_per_round:
                break
            if sig in self._synthesised_signatures:
                continue

            skill = self._synthesize_skill(sig, cluster_verdicts)
            if skill:
                self.skills[skill.id] = skill
                self._save_skill(skill)
                created.append(skill.id)
                self._synthesised_signatures.add(sig)
                logger.info(
                    "  synthesized skill %s from pattern '%s' (cluster=%d)",
                    skill.id, sig, len(cluster_verdicts),
                )

        return created

    def _synthesize_skill(
        self, pattern: str, cluster_verdicts: list[Verdict]
    ) -> Skill | None:
        """Call LLM to create a skill from a failure cluster."""
        capsule_summary = self._build_capsule_summary(cluster_verdicts)
        active_bank = self._build_active_bank_summary()

        tpl = PROMPTS["synthesize_skill"]
        user_prompt = tpl["user"].format(
            authoring_guidance=(
                "Target: SWE-bench workflow skills. Focus on debugging strategy, "
                "code navigation patterns, and test-driven verification — not output "
                "formatting. The skill guides a Claude Code agent that can read files, "
                "run tests, and iterate."
            ),
            trace=f"Failure pattern: {pattern}\n\nCluster size: {len(cluster_verdicts)}",
            capsule_summary=capsule_summary,
            active_bank=active_bank,
            prior_issues="(none)",
            char_budget=str(self.skill_max_chars),
        )
        system_prompt = tpl["system"].format(char_budget=self.skill_max_chars)

        try:
            resp = self.llm.complete(user_prompt, system=system_prompt, temperature=0.7)
            skill = self._parse_skill_yaml(resp.text)
            return skill
        except Exception as exc:
            logger.warning("skill synthesis failed for pattern '%s': %s", pattern, exc)
            return None

    def _build_capsule_summary(self, cluster_verdicts: list[Verdict]) -> str:
        lines = []
        for v in cluster_verdicts[:10]:
            task_capsules = [
                c for c in self.capsules
                if c["task_id"] == v.task_id and c.get("round_idx") == v.round_idx
            ]
            cap = task_capsules[0] if task_capsules else None
            entry = f"- task={v.task_id} outcome={v.outcome.value}"
            if cap:
                entry += f" skill={cap.get('skill_id', 'none')}"
                if cap.get("error"):
                    entry += f" error={cap['error'][:200]}"
            entry += f" verdict={v.verdict_text[:150]}"
            lines.append(entry)
        return "\n".join(lines) or "(no capsule data)"

    def _build_active_bank_summary(self) -> str:
        if not self.skills:
            return "(empty bank)"
        lines = []
        for s in list(self.skills.values())[:20]:
            lines.append(
                f"- {s.id}: {s.guidance.applies_when[:100]}"
            )
        return "\n".join(lines)

    def _parse_skill_yaml(self, text: str) -> Skill | None:
        """Parse LLM YAML output into a Skill object."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            elif "```" in cleaned:
                cleaned = cleaned[:cleaned.rfind("```")]

        data = yaml.safe_load(cleaned)
        if not isinstance(data, dict):
            return None
        if not data.get("guidance", {}).get("applies_when"):
            return None

        skill_id = data.get("id") or f"cc_synth_{uuid.uuid4().hex[:8]}"
        g = data.get("guidance", {})
        return Skill(
            id=skill_id,
            name=data.get("name", ""),
            version=data.get("version", "1"),
            description=data.get("description", ""),
            signals_match=data.get("signals_match", []),
            preconditions=data.get("preconditions", []),
            tags=data.get("tags", []) + ["swe-bench", "claude-code"],
            status="active",
            author="synthesizer",
            intent=data.get("intent", ""),
            io_schema=data.get("io_schema", {}),
            guidance=Guidance(
                applies_when=g.get("applies_when", ""),
                key_insight=g.get("key_insight", ""),
                common_pitfalls=g.get("common_pitfalls", []),
                verify_before_returning=g.get("verify_before_returning", ""),
            ),
        )

    def _save_skill(self, skill: Skill):
        """Persist skill to YAML file."""
        data = {
            "id": skill.id,
            "name": skill.name,
            "version": skill.version,
            "description": skill.description,
            "intent": skill.intent,
            "signals_match": skill.signals_match,
            "tags": skill.tags,
            "status": "active",
            "author": skill.author,
            "guidance": {
                "applies_when": skill.guidance.applies_when,
                "key_insight": skill.guidance.key_insight,
                "common_pitfalls": skill.guidance.common_pitfalls,
                "verify_before_returning": skill.guidance.verify_before_returning,
            },
        }
        path = self.skills_dir / f"{skill.id}.yaml"
        with open(path, "w") as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)

    # ---------------------------------------------------------------- Helpers

    def _router_pick_rate(self, capsules: list[dict]) -> tuple[int, int, float]:
        total = len(capsules)
        if total == 0:
            return 0, 0, 0.0
        picked = sum(1 for c in capsules if c.get("skill_id"))
        return picked, total, picked / total

    def _snapshot_bank(self, round_dir: Path):
        """Dump active skill bank for this round."""
        entries = []
        for s in self.skills.values():
            entries.append({
                "id": s.id,
                "name": s.name,
                "applies_when": s.guidance.applies_when[:200],
                "signals_match": s.signals_match,
                "tags": s.tags,
            })
        with open(round_dir / "bank_skills.json", "w") as f:
            json.dump({"active": len(entries), "skills": entries}, f, indent=2)

    def _rollback(self, round_idx: int):
        """Rollback: restore skills from the best round's bank snapshot."""
        best_dir = self.run_dir / f"round_{self._best_round:02d}"
        bank_path = best_dir / "bank_skills.json"
        if not bank_path.exists():
            logger.warning("rollback: no bank snapshot at round %d", self._best_round)
            return
        try:
            data = json.loads(bank_path.read_text())
            self.skills.clear()
            for entry in data.get("skills", []):
                skill_path = self.skills_dir / f"{entry['id']}.yaml"
                if skill_path.exists():
                    with open(skill_path) as f:
                        skill = self._dict_to_skill(yaml.safe_load(f))
                        self.skills[skill.id] = skill
            logger.info(
                "  ROLLBACK to round %d: restored %d skills",
                self._best_round, len(self.skills),
            )
        except Exception as exc:
            logger.error("rollback failed: %s", exc)

    # ---------------------------------------------------------------- Main loop

    def run(self):
        """Execute the full loop."""
        start_round = len(self.loop_state["rounds"])
        logger.info(
            "Starting loop: %d rounds, %d train, %d eval, starting at round %d",
            self.rounds, len(self.train_tasks), len(self.eval_tasks), start_round,
        )

        for round_idx in range(start_round, self.rounds):
            round_t0 = time.time()
            phase_t: dict[str, float] = {}
            logger.info("=== Round %d ===", round_idx)

            # --- EVAL ---
            _t = time.time()
            eval_capsules = self._run_tasks_parallel(
                self.eval_tasks, is_eval=True, round_idx=round_idx
            )
            phase_t["eval"] = time.time() - _t
            for cap in eval_capsules:
                self.capsules.append(cap)

            eval_resolved = sum(1 for c in eval_capsules if c["outcome"] == "success")
            eval_total = len(eval_capsules)
            eval_pass_at_1 = eval_resolved / eval_total if eval_total else 0

            picked, _, pick_rate = self._router_pick_rate(eval_capsules)
            logger.info(
                "  eval pass@1=%.3f (%d/%d) router_pick=%.0f%%",
                eval_pass_at_1, eval_resolved, eval_total, pick_rate * 100,
            )

            # Baseline is round 0's eval
            baseline_pass = (
                self.loop_state["rounds"][0]["eval_pass_at_1"]
                if self.loop_state["rounds"]
                else eval_pass_at_1
            )

            # --- REGRESSION CHECK ---
            regressed = (
                self.rollback_threshold > 0
                and self._best_pass >= 0
                and eval_pass_at_1 < self._best_pass - self.rollback_threshold
            )
            if regressed:
                self._consecutive_regressions += 1
            else:
                self._consecutive_regressions = 0

            if regressed and self._consecutive_regressions >= self.rollback_consecutive:
                logger.warning(
                    "  ROLLBACK: eval %.3f regressed >%.3f below best %.3f "
                    "(round %d) for %d consecutive rounds",
                    eval_pass_at_1, self.rollback_threshold, self._best_pass,
                    self._best_round, self._consecutive_regressions,
                )
                self._rollback(round_idx)
                self._consecutive_regressions = 0

            # --- TRAIN ---
            _t = time.time()
            train_capsules = self._run_tasks_parallel(
                self.train_tasks, is_eval=False, round_idx=round_idx
            )
            phase_t["train"] = time.time() - _t
            for i, cap in enumerate(train_capsules):
                cap["problem_statement"] = self.train_tasks[i].problem_statement[:2000]
                self.capsules.append(cap)

            train_resolved = sum(1 for c in train_capsules if c["outcome"] == "success")
            train_total = len(train_capsules)
            train_pass_at_1 = train_resolved / train_total if train_total else 0

            picked, _, pick_rate = self._router_pick_rate(train_capsules)
            logger.info(
                "  train pass@1=%.3f (%d/%d) router_pick=%.0f%%",
                train_pass_at_1, train_resolved, train_total, pick_rate * 100,
            )

            # --- CRITIC ---
            _t = time.time()
            round_verdicts = self._run_critic(train_capsules, round_idx)
            phase_t["critic"] = time.time() - _t
            n_helped = sum(1 for v in round_verdicts if v.attribution == Attribution.HELPED)
            n_hurt = sum(1 for v in round_verdicts if v.attribution == Attribution.HURT)

            # --- SYNTHESIZER ---
            _t = time.time()
            new_skills = self._run_synthesizer(round_idx)
            phase_t["synth"] = time.time() - _t

            # --- CURATE ---
            _t = time.time()
            retired = self._retire_skills()
            evicted = self._enforce_cap()
            phase_t["curate"] = time.time() - _t

            # --- SAVE ROUND ---
            round_wall = time.time() - round_t0
            round_record = {
                "round_idx": round_idx,
                "eval_pass_at_1": eval_pass_at_1,
                "eval_resolved": eval_resolved,
                "eval_total": eval_total,
                "eval_baseline_pass_at_1": baseline_pass,
                "eval_delta_over_baseline": eval_pass_at_1 - baseline_pass,
                "train_pass_at_1": train_pass_at_1,
                "train_resolved": train_resolved,
                "train_total": train_total,
                "skills_active": len(self.skills),
                "skills_created": new_skills,
                "skills_retired": retired,
                "skills_evicted": evicted,
                "verdicts_helped": n_helped,
                "verdicts_hurt": n_hurt,
                "wall_time_s": round_wall,
                "phase_timings_s": phase_t,
                "eval_cost_usd": sum(c.get("cost_usd", 0) for c in eval_capsules),
                "train_cost_usd": sum(c.get("cost_usd", 0) for c in train_capsules),
            }
            self.loop_state["rounds"].append(round_record)
            self._save_loop_state()

            # Save capsules, verdicts, and bank per round
            round_dir = self.run_dir / f"round_{round_idx:02d}"
            round_dir.mkdir(exist_ok=True)
            with open(round_dir / "eval_capsules.jsonl", "w") as f:
                for c in eval_capsules:
                    f.write(json.dumps(c) + "\n")
            with open(round_dir / "train_capsules.jsonl", "w") as f:
                for c in train_capsules:
                    f.write(json.dumps(c) + "\n")
            with open(round_dir / "verdicts.jsonl", "w") as f:
                for v in round_verdicts:
                    f.write(json.dumps({
                        "task_id": v.task_id,
                        "skill_id": v.skill_id,
                        "attribution": v.attribution.value,
                        "confidence": v.confidence.value,
                        "pattern": v.pattern,
                        "verdict_text": v.verdict_text,
                    }) + "\n")
            with open(round_dir / "eval.json", "w") as f:
                json.dump(
                    {"total": eval_total, "resolved": eval_resolved, "pass_at_1": eval_pass_at_1},
                    f,
                )
            self._snapshot_bank(round_dir)

            # Track best
            if eval_pass_at_1 > self._best_pass:
                self._best_pass = eval_pass_at_1
                self._best_round = round_idx

            timing_str = " ".join(f"{k}={v:.0f}s" for k, v in phase_t.items())
            logger.info(
                "  Round %d done: eval=%.3f (Δ%+.3f) train=%.3f "
                "skills=%d new=%d helped=%d hurt=%d wall=%.0fs [%s]",
                round_idx,
                eval_pass_at_1, eval_pass_at_1 - baseline_pass,
                train_pass_at_1,
                len(self.skills), len(new_skills), n_helped, n_hurt,
                round_wall, timing_str,
            )

            # --- EARLY STOPPING ---
            if (
                round_idx + 1 >= self.min_rounds
                and self._last_eval_pass is not None
                and self.min_delta > 0
                and abs(eval_pass_at_1 - self._last_eval_pass) < self.min_delta
            ):
                reason = (
                    f"|Δpass@1| < {self.min_delta:.3f} after round {round_idx}"
                )
                self.loop_state["early_stopped"] = True
                self.loop_state["early_stop_reason"] = reason
                self._save_loop_state()
                logger.info("  EARLY STOP: %s", reason)
                break

            self._last_eval_pass = eval_pass_at_1

        logger.info("Loop complete: %d rounds", len(self.loop_state["rounds"]))


def main():
    parser = argparse.ArgumentParser(description="SWE-bench skill loop with Claude Code CLI")
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--subset", type=Path, default=DEFAULT_SUBSET)
    parser.add_argument("--skill-bank-max", type=int, default=50)
    parser.add_argument("--parallel", type=int, default=8)
    parser.add_argument("--min-rounds", type=int, default=20)
    parser.add_argument("--min-delta", type=float, default=0.0)
    parser.add_argument("--rollback-threshold", type=float, default=0.10)
    parser.add_argument("--rollback-consecutive", type=int, default=5)
    parser.add_argument("--condition", choices=["full", "a1_no_injection"], default="full")
    parser.add_argument("--work-dir", type=Path, default=None)
    parser.add_argument("--tag", type=str, default=None)
    parser.add_argument("--out", type=Path, default=None, help="Resume from existing run dir")
    args = parser.parse_args()

    if args.out and args.out.exists():
        run_id = args.out.name
    else:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        tag = args.tag or f"{args.condition}_s{args.seed}"
        run_id = f"cc_r{args.rounds}_s{args.seed}_{ts}_{tag}"

    all_tasks, train_ids, eval_ids = load_subset(args.subset)
    by_id = {t.instance_id: t for t in all_tasks}
    train_tasks = [by_id[tid] for tid in train_ids if tid in by_id]
    eval_tasks = [by_id[tid] for tid in eval_ids if tid in by_id]

    logger.info(
        "Loaded %d train, %d eval tasks from %s",
        len(train_tasks), len(eval_tasks), args.subset,
    )

    loop = SWEBenchClaudeCodeLoop(
        run_id=run_id,
        train_tasks=train_tasks,
        eval_tasks=eval_tasks,
        rounds=args.rounds,
        seed=args.seed,
        timeout=args.timeout,
        skill_bank_max=args.skill_bank_max,
        parallel=args.parallel,
        min_rounds=args.min_rounds,
        min_delta=args.min_delta,
        rollback_threshold=args.rollback_threshold,
        rollback_consecutive=args.rollback_consecutive,
        no_injection=(args.condition == "a1_no_injection"),
        work_dir=args.work_dir,
    )
    loop.run()


if __name__ == "__main__":
    main()
