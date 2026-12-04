# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Compute operational metrics for all MBPP+ conditions.

Reads loop.json and history.db from each run; outputs a summary table
to stdout and saves a JSON to results/figures/operational_metrics.json.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
MBPP = REPO_ROOT / "results" / "mbpp"
OUT_DIR = REPO_ROOT / "results" / "figures"

CONDITIONS = [
    ("Default", "*_v6_s*"),
    ("A1 no skills", "*_a1_no_skills_s*"),
    ("A2 retrieval-only", "*_a2_retrieval_only_s*"),
    ("A3 no meta-skill", "*_a3_no_meta_s*"),
    ("A4 harsh retirement", "*_a4_harsh_retire_s*"),
    ("A5 no canonicalisation", "*_a5_no_canon_s*"),
    ("A6 no cover-guard", "*_a6_no_guard_s*"),
    ("A7 bank cap=100", "*_a7_bank100_s*"),
    ("A8 meta-synth refresh", "*_a8_metasynth_s*"),
]


def _compute_one_run(d: Path) -> dict | None:
    lp = d / "loop.json"
    if not lp.exists():
        return None
    data = json.loads(lp.read_text())
    rounds = data.get("rounds") or []
    if not rounds:
        return None
    n = len(rounds)

    wall_s = sum(r.get("wall_time_s", 0) for r in rounds)

    phase_totals = {"eval": 0, "train": 0, "critic": 0, "synth_skills": 0, "curate": 0}
    for r in rounds:
        pt = r.get("phase_timings_s", {})
        for k in phase_totals:
            phase_totals[k] += pt.get(k, 0)
    total_phase = sum(phase_totals.values()) or 1
    phase_pct = {k: v / total_phase * 100 for k, v in phase_totals.items()}

    skills_born = sum(len(r.get("skills_synthesised", [])) for r in rounds)
    skills_dep = rounds[-1].get("bank_deprecated_after_curate", 0)
    active_fin = rounds[-1].get("bank_active_after_curate", 0)
    verdicts = sum(r.get("verdicts_written", 0) for r in rounds)

    capsules = 0
    capsules_with_skill = 0
    db_train_with_skill = 0
    db_eval_with_skill = 0
    db_train_total = 0
    db_eval_total = 0
    db = d / "history.db"
    if db.exists():
        try:
            conn = sqlite3.connect(str(db))
            capsules = conn.execute("SELECT COUNT(*) FROM capsules").fetchone()[0]
            capsules_with_skill = conn.execute(
                "SELECT COUNT(*) FROM capsules WHERE skill_id != '(none)'"
            ).fetchone()[0]
            train_ids_file = d / "train_ids.json"
            eval_ids_file = d / "eval_ids.json"
            if train_ids_file.exists() and eval_ids_file.exists():
                t_ids = json.loads(train_ids_file.read_text())
                e_ids = json.loads(eval_ids_file.read_text())
                suite_prefix = d.name.split("_")[0] + "-"
                train_set = {f"{suite_prefix}{tid}" for tid in t_ids}
                eval_set = {f"{suite_prefix}{tid}" for tid in e_ids}
                rows = conn.execute(
                    "SELECT task_id, skill_id FROM capsules"
                ).fetchall()
                for tid, sid in rows:
                    if tid in train_set:
                        db_train_total += 1
                        if sid != "(none)":
                            db_train_with_skill += 1
                    elif tid in eval_set:
                        db_eval_total += 1
                        if sid != "(none)":
                            db_eval_with_skill += 1
            conn.close()
        except Exception:
            capsules = n * 100

    # Router engagement: parse from log (both eval and train)
    eval_router_picked = 0
    eval_router_total = 0
    train_router_picked = 0
    train_router_total = 0
    log_file = d / "run.log"
    if log_file.exists():
        for line in log_file.read_text().splitlines():
            if "eval router: picked skill on" in line:
                parts = line.split("picked skill on ")[1].split(" ")[0]
                num, denom = parts.split("/")
                eval_router_picked += int(num)
                eval_router_total += int(denom)
            elif "train router: picked skill on" in line:
                parts = line.split("picked skill on ")[1].split(" ")[0]
                num, denom = parts.split("/")
                train_router_picked += int(num)
                train_router_total += int(denom)

    # If run.log is incomplete (e.g. truncated by resume), fall back to DB.
    log_rounds = eval_router_total // 40 if eval_router_total > 0 else 0
    if log_rounds < n and db_eval_total > 0:
        eval_router_picked = db_eval_with_skill
        eval_router_total = db_eval_total
        train_router_picked = db_train_with_skill
        train_router_total = db_train_total

    router_pct = (eval_router_picked / eval_router_total * 100) if eval_router_total > 0 else 0.0

    # LLM call estimate:
    # solver: 100 calls/round (60 train + 40 eval) — always fires
    # critic: 1 LLM call per train capsule that had a skill routed
    #         (when skill=None, critic returns bookkeeping row without LLM)
    # synth: 1 LLM call per skill born
    llm_solver = n * 100
    llm_critic = train_router_picked
    llm_synth = skills_born
    llm_total = llm_solver + llm_critic + llm_synth

    return {
        "rounds": n,
        "wall_hours": wall_s / 3600,
        "phase_pct": phase_pct,
        "skills_born": skills_born,
        "skills_deprecated": skills_dep,
        "active_final": active_fin,
        "verdicts": verdicts,
        "capsules": capsules,
        "router_engagement_pct": router_pct,
        "train_router_picked": train_router_picked,
        "llm_solver_calls": llm_solver,
        "llm_critic_calls": llm_critic,
        "llm_synth_calls": llm_synth,
        "llm_total_calls": llm_total,
    }


def main() -> None:
    results = []

    header = (
        f"{'Condition':<22} {'Rounds':>6} {'Wall (h)':>8} "
        f"{'Eval %':>6} {'Train %':>7} {'Critic %':>8} {'Synth %':>7} {'Curate %':>8} "
        f"{'Skills Born':>11} {'Deprecated':>10} {'Active':>6} "
        f"{'Verdicts':>8} {'Capsules':>8} "
        f"{'Router %':>8} {'LLM Total':>9}"
    )
    print(header)
    print("-" * len(header))

    for name, pattern in CONDITIONS:
        run_dirs = sorted(
            d for d in MBPP.glob(pattern)
            if d.is_dir() and (d / "loop.json").exists()
        )
        if not run_dirs:
            print(f"{name:<22} — no data")
            continue

        metrics = [_compute_one_run(d) for d in run_dirs]
        metrics = [m for m in metrics if m is not None]
        if not metrics:
            continue

        n_seeds = len(metrics)

        def avg(key):
            return np.mean([m[key] for m in metrics])

        def avg_phase(key):
            return np.mean([m["phase_pct"][key] for m in metrics])

        row = {
            "condition": name,
            "seeds": n_seeds,
            "rounds": int(avg("rounds")),
            "wall_hours_mean": round(avg("wall_hours"), 1),
            "phase_eval_pct": round(avg_phase("eval"), 1),
            "phase_train_pct": round(avg_phase("train"), 1),
            "phase_critic_pct": round(avg_phase("critic"), 1),
            "phase_synth_pct": round(avg_phase("synth_skills"), 1),
            "phase_curate_pct": round(avg_phase("curate"), 1),
            "skills_born_mean": int(avg("skills_born")),
            "skills_deprecated_mean": int(avg("skills_deprecated")),
            "active_final_mean": int(avg("active_final")),
            "verdicts_mean": int(avg("verdicts")),
            "capsules_mean": int(avg("capsules")),
            "router_engagement_pct": round(avg("router_engagement_pct"), 1),
            "llm_total_calls_mean": int(avg("llm_total_calls")),
            "llm_solver_calls_mean": int(avg("llm_solver_calls")),
            "llm_critic_calls_mean": int(avg("llm_critic_calls")),
            "llm_synth_calls_mean": int(avg("llm_synth_calls")),
        }
        results.append(row)

        print(
            f"{name:<22} {row['rounds']:>6} {row['wall_hours_mean']:>8.1f} "
            f"{row['phase_eval_pct']:>5.1f}% {row['phase_train_pct']:>6.1f}% "
            f"{row['phase_critic_pct']:>7.1f}% {row['phase_synth_pct']:>6.1f}% "
            f"{row['phase_curate_pct']:>7.1f}% "
            f"{row['skills_born_mean']:>11} {row['skills_deprecated_mean']:>10} "
            f"{row['active_final_mean']:>6} "
            f"{row['verdicts_mean']:>8} {row['capsules_mean']:>8} "
            f"{row['router_engagement_pct']:>7.1f}% {row['llm_total_calls_mean']:>9}"
        )

    # Print LLM cost comparison table
    if results:
        full = next((r for r in results if r["condition"] == "Default"), None)
        if full:
            print("\n\n=== LLM Call Comparison (vs Default) ===")
            print(f"{'Condition':<22} {'Solver':>7} {'Critic':>7} {'Synth':>6} "
                  f"{'Total':>7} {'Δ vs Full':>9}")
            print("-" * 70)
            for row in results:
                delta = row["llm_total_calls_mean"] - full["llm_total_calls_mean"]
                sign = "+" if delta >= 0 else ""
                print(f"{row['condition']:<22} "
                      f"{row['llm_solver_calls_mean']:>7} "
                      f"{row['llm_critic_calls_mean']:>7} "
                      f"{row['llm_synth_calls_mean']:>6} "
                      f"{row['llm_total_calls_mean']:>7} "
                      f"{sign}{delta:>8}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "operational_metrics.json"
    out_path.write_text(json.dumps(results, indent=2))
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
