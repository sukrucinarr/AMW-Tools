#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Select a train/eval subset from a 5-run baseline JSONL.

Reads ``results/baselines/{mbpp,swebench}.jsonl`` (written by
``scripts/baseline_{mbpp,swebench}.py``), groups rows by task id,
and carves out a subset that's suitable for ``run_skill_loop.py``:

  * drop tasks the baseline already solves 5/5 — no room to improve
  * keep the rest of the "learnable" 0-4/5 band
  * if still over target size, random-drop from the **lowest-pass
    bucket first** (0/5 → 1/5 → 2/5 → 3/5 → 4/5). Preserves the
    high-signal middle band where skills can actually flip outcomes.
  * for SWE-Bench, balance drops across repos so no single repo
    dominates the learnable pool
  * stratified split into train / eval by pass-rate bucket so both
    sides see the same difficulty distribution

Two entrypoints:

  1. Presets (recommended):
         python scripts/select_hard_subset.py --preset mbpp
         python scripts/select_hard_subset.py --preset swebench
     mbpp → 100 tasks, 60 train / 40 eval.
     swebench → 150 tasks, 90 train / 60 eval, repo-balanced.

  2. Legacy filter-chain (custom / exploratory):
         python scripts/select_hard_subset.py \\
             --source results/baselines/mbpp.jsonl --suite mbpp \\
             --max-rate 0.8 --min-rate 0.01 --per-repo-max 25 \\
             --n-hard 80 --n-train 50 --n-eval 30
     Runs rank→max_rate→min_rate→per_repo_max→hardest-N→split
     instead of the preset's drop-to-target algorithm. Handy when
     you want to experiment with difficulty bands or specific repo
     caps.

Output (one JSON per invocation, written to
``results/subsets/<suite>_hard<N>_t<T>_e<E>_seed<S>.json``):

    {
      "dataset": "evalplus/mbppplus",
      "suite": "mbpp",
      "preset": "mbpp",              # present when --preset used
      "n_total": 378,
      "n_hard": 100, "n_train": 60, "n_eval": 40,
      "seed": 42, "balance_repos": False, "stratified": True,
      "cutoff_rate": 0.80,
      "per_repo_selected": {...},
      "stratification": {"0/5": {"size": 58, "train": 35, "eval": 23}, ...},
      "train_ids": [...], "eval_ids": [...],
      "per_task": {"749": {"passes": 0, "runs": 5, "rate": 0.0}, ...},
    }

Consume via ``run_skill_loop.py --subset <path>`` — the adapter
loads ``train_ids`` + ``eval_ids`` from this JSON in-place.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path


SUITE_ID_FIELD = {
    "mbpp": "task_id",
    "swebench": "instance_id",
}


def _load_rows(source: Path, id_field: str) -> dict[str, list[dict]]:
    """Group JSONL rows by task id. Drops malformed lines."""
    by_id: dict[str, list[dict]] = defaultdict(list)
    if not source.exists():
        raise FileNotFoundError(f"baseline file not found: {source}")
    for line in source.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        tid = row.get(id_field)
        if tid is None:
            continue
        by_id[str(tid)].append(row)
    return dict(by_id)


def _screen_baseline(
    by_id: dict[str, list[dict]], *, min_runs: int = 5
) -> list[dict]:
    """Normalise the raw baseline JSONL into one stats dict per task.

    Returns one entry per task id of the shape::

        {"id": str, "repo": str, "passes": int, "runs": int, "rate": float}

    Works for both MBPP+ and SWE-Bench. ``repo`` is pulled from the
    baseline row when present; tasks without a ``repo`` field (MBPP+)
    get ``repo == ""`` so per-repo code paths become no-ops on them.
    Tasks with fewer than ``min_runs`` baseline attempts are skipped
    with a warning — re-run the baseline to complete them.
    """
    skipped: list[tuple[str, int]] = []
    out: list[dict] = []
    for tid, runs_list in by_id.items():
        runs = len(runs_list)
        if runs < min_runs:
            skipped.append((tid, runs))
            continue
        passes = sum(1 for r in runs_list if r.get("passed"))
        # SWE-Bench rows carry ``repo``; MBPP+ rows don't. Falling
        # back to "" lets per-repo code treat MBPP+ as a single-repo
        # dataset (MBPP+ effectively is).
        repo = runs_list[0].get("repo", "") or ""
        out.append(
            {
                "id": tid,
                "repo": repo,
                "passes": passes,
                "runs": runs,
                "rate": passes / runs,
            }
        )
    if skipped:
        print(
            f"  warn: {len(skipped)} tasks have < {min_runs} runs; "
            f"excluded. Re-run the baseline to complete them.",
            file=sys.stderr,
        )
    return out


def _shrink_to_target(
    entries: list[dict],
    *,
    target: int,
    seed: int,
    balance_repos: bool = False,
) -> list[dict]:
    """Shrink the learnable pool to exactly ``target`` tasks.

    Algorithm:
      1. If already ≤ target, return as-is.
      2. Otherwise drop from the **lowest-pass bucket first** (0/5 →
         1/5 → 2/5 → 3/5 → 4/5). This preserves the tasks with the
         richest training signal (tasks that sometimes solve = the
         router can actually bias the outcome).
      3. Within a bucket, if ``balance_repos`` is True, drop
         proportionally from the most-overrepresented repos first
         (so no single repo gets wiped out). Otherwise drop uniformly
         at random.

    Caller is expected to have already applied ``--max-rate`` (drop
    5/5) before calling this; shrinking only touches the learnable
    (0/5 through 4/5) band.
    """
    if len(entries) <= target:
        return list(entries)

    rng = random.Random(seed)
    excess = len(entries) - target
    by_bucket: dict[int, list[dict]] = defaultdict(list)
    for e in entries:
        by_bucket[e["passes"]].append(e)

    # Drop from lowest-pass bucket upward.
    kept_buckets: dict[int, list[dict]] = {}
    for passes in sorted(by_bucket.keys()):
        bucket = list(by_bucket[passes])
        if excess <= 0:
            kept_buckets[passes] = bucket
            continue
        if excess >= len(bucket):
            # Drop the whole bucket. Repo balancing is moot — every
            # repo in this bucket loses all its tasks regardless.
            excess -= len(bucket)
            kept_buckets[passes] = []
            continue
        # Partial bucket drop: drop ``excess`` from this bucket. This
        # is the only branch where balance_repos actually changes
        # behaviour — whole-bucket drops above are repo-agnostic.
        if balance_repos:
            bucket = _drop_balancing_repos(bucket, n_to_drop=excess, rng=rng)
        else:
            rng.shuffle(bucket)
            bucket = bucket[excess:]
        kept_buckets[passes] = bucket
        excess = 0

    kept: list[dict] = []
    for passes in sorted(kept_buckets.keys()):
        kept.extend(kept_buckets[passes])
    return kept


def _drop_balancing_repos(
    bucket: list[dict], *, n_to_drop: int, rng: random.Random
) -> list[dict]:
    """Drop ``n_to_drop`` tasks from ``bucket``, preferring over-
    represented repos so the remainder is more evenly spread.

    Strategy: repeatedly pick the repo with the most tasks still in
    the bucket and drop one random task from it. Ties are broken by
    repo name so the output is deterministic for a given seed. Empty
    repos are removed from the candidate set as soon as they hit 0.
    """
    alive: dict[str, list[dict]] = defaultdict(list)
    for e in bucket:
        alive[e["repo"]].append(e)
    # Shuffle each per-repo list so "drop one" is random within repo.
    for lst in alive.values():
        rng.shuffle(lst)

    for _ in range(n_to_drop):
        if not alive:
            break
        # Largest remaining repo; tie-break on repo name. alive never
        # contains empty lists because we delete the key on the last
        # pop below, so len() is always >= 1 here.
        repo = max(alive, key=lambda r: (len(alive[r]), r))
        alive[repo].pop()
        if not alive[repo]:
            del alive[repo]

    out: list[dict] = []
    for lst in alive.values():
        out.extend(lst)
    return out


def _stratified_split(
    hardest: list[tuple[str, int, int]],
    *,
    n_train: int,
    n_eval: int,
    seed: int,
) -> tuple[list[str], list[str], dict[str, dict]]:
    """Split by baseline pass@1 bucket so train/eval match in difficulty.

    Buckets on (passes, runs) — each discrete rate (e.g. 0/5, 1/5, ...)
    gets its own bucket. For each bucket:
      * shuffle with the seeded RNG
      * allocate ``ceil(bucket_size * n_train / total)`` to train so no
        bucket contributes all of its items to eval
      * leftover goes to eval

    After the per-bucket pass, totals may be off by a few because each
    bucket rounds up independently. We correct by moving items from
    the largest train bucket to eval (or vice versa) until totals
    match exactly. This keeps stratification almost-exact while
    respecting the requested ``n_train``/``n_eval`` counts.
    """
    total = n_train + n_eval

    buckets: dict[tuple[int, int], list[str]] = {}
    for tid, passes, runs in hardest:
        buckets.setdefault((passes, runs), []).append(tid)

    rng = random.Random(seed)
    train_ids: list[str] = []
    eval_ids: list[str] = []
    diag: dict[str, dict] = {}

    for key in sorted(buckets.keys()):
        passes, runs = key
        ids = list(buckets[key])
        rng.shuffle(ids)
        size = len(ids)
        # Use round-half-up on the real-valued train share; the
        # post-hoc correction below fixes drift.
        ideal_train = size * n_train / total
        k = int(ideal_train + 0.5)
        # Guard: don't let a bucket with >=2 items go 0/all to eval.
        if size >= 2 and k == 0:
            k = 1
        if size >= 2 and k == size:
            k = size - 1
        train_part = ids[:k]
        eval_part = ids[k:]
        train_ids.extend(train_part)
        eval_ids.extend(eval_part)
        diag[f"{passes}/{runs}"] = {
            "size": size,
            "train": len(train_part),
            "eval": len(eval_part),
        }

    # Post-hoc correction: adjust by moving across buckets to hit the
    # exact requested counts. We move from/to the bucket with the
    # largest oversupply so the distribution stays as close to
    # stratified as possible.
    def _move(from_list: list[str], to_list: list[str], n: int) -> None:
        for _ in range(n):
            if not from_list:
                return
            to_list.append(from_list.pop())

    over = len(train_ids) - n_train
    if over > 0:
        # Too many in train (rounding drift across buckets). Shuffle
        # and pop from train → eval. A smarter fix would move from
        # the largest bucket, but drift is typically 0-2 items out of
        # 100+, so uniform random is close enough in practice.
        rng.shuffle(train_ids)
        _move(train_ids, eval_ids, over)
    elif over < 0:
        rng.shuffle(eval_ids)
        _move(eval_ids, train_ids, -over)

    assert len(train_ids) == n_train, (len(train_ids), n_train)
    assert len(eval_ids) == n_eval, (len(eval_ids), n_eval)

    # Recompute the diag from the POST-correction train/eval lists so
    # its per-bucket counts match the emitted split exactly. The
    # ``size`` field stays on the pre-correction bucket size.
    bucket_for: dict[str, tuple[int, int]] = {}
    for (passes, runs), ids in buckets.items():
        for tid in ids:
            bucket_for[tid] = (passes, runs)
    final_diag: dict[str, dict] = {}
    for key, meta in diag.items():
        final_diag[key] = {"size": meta["size"], "train": 0, "eval": 0}
    for tid in train_ids:
        key = f"{bucket_for[tid][0]}/{bucket_for[tid][1]}"
        final_diag[key]["train"] += 1
    for tid in eval_ids:
        key = f"{bucket_for[tid][0]}/{bucket_for[tid][1]}"
        final_diag[key]["eval"] += 1

    return train_ids, eval_ids, final_diag


def _cap_per_repo(
    ranked: list[tuple[str, int, int]],
    by_id: dict[str, list[dict]],
    per_repo_max: int,
) -> list[tuple[str, int, int]]:
    """Cap each repo's contribution to the ranked list.

    Keeps the hardest-first order within each repo. A repo with more
    than ``per_repo_max`` tasks loses its easiest entries (highest
    pass rate) — we prefer to keep the hardest learnable instances
    rather than the easiest.
    """
    counts: dict[str, int] = {}
    kept: list[tuple[str, int, int]] = []
    for tid, passes, runs in ranked:
        # ``by_id[tid]`` is a list of all 5 baseline-run rows for this
        # task; they all share the same repo, so inspect the first.
        repo = by_id[tid][0].get("repo", "<unknown>")
        if counts.get(repo, 0) >= per_repo_max:
            continue
        kept.append((tid, passes, runs))
        counts[repo] = counts.get(repo, 0) + 1
    return kept


def _rank_by_difficulty(
    by_id: dict[str, list[dict]], *, min_runs: int
) -> list[tuple[str, int, int]]:
    """Return [(task_id, passes, runs)] sorted hardest-first.

    Tie-break: lower pass_rate first; on ties, lower ``passes`` first
    (same rate from fewer samples = more evidence of difficulty); on
    remaining ties, id string ascending for determinism.
    """
    ranked: list[tuple[float, int, int, str]] = []
    skipped_incomplete: list[tuple[str, int]] = []
    for tid, rows in by_id.items():
        runs = len(rows)
        if runs < min_runs:
            skipped_incomplete.append((tid, runs))
            continue
        passes = sum(1 for r in rows if r.get("passed"))
        rate = passes / runs
        ranked.append((rate, passes, runs, tid))
    if skipped_incomplete:
        print(
            f"  warn: {len(skipped_incomplete)} tasks have < {min_runs} runs; "
            f"excluded from ranking. Re-run baseline to complete.",
            file=sys.stderr,
        )
    ranked.sort(key=lambda t: (t[0], t[1], t[3]))
    return [(tid, passes, runs) for (_rate, passes, runs, tid) in ranked]


_PRESET_DEFAULTS = {
    "mbpp": {
        "source": Path("results/baselines/mbpp.jsonl"),
        "suite": "mbpp",
        "n_hard": 100,
        "n_train": 60,
        "n_eval": 40,
        "balance_repos": False,
    },
    "swebench": {
        "source": Path("results/baselines/swebench.jsonl"),
        "suite": "swebench",
        "n_hard": 150,
        "n_train": 90,
        "n_eval": 60,
        "balance_repos": True,
    },
}


def _run_preset(args: argparse.Namespace) -> int:
    """Preset algorithm:

      1. Load the baseline JSONL for this dataset.
      2. Drop 5/5 tasks (no room to improve).
      3. If still > n_hard, random-drop from 0/5 bucket first, then
         1/5, etc. Preserves the highest-signal (middle-band) tasks.
         For SWE-Bench, balance drops across repos.
      4. Stratified split into train / eval by pass-rate bucket.

    Individual flags (--n-hard, --n-train, --n-eval, --source,
    --suite, --seed) override the preset's defaults.
    """
    defaults = _PRESET_DEFAULTS[args.preset]
    source = args.source or defaults["source"]
    suite = args.suite or defaults["suite"]
    # None sentinel means "user didn't pass this flag" — fall back
    # to the preset default. When one of n_train/n_eval is overridden
    # but not the other, recompute the other so they sum to n_hard
    # and the user's intent isn't silently overridden.
    n_hard = args.n_hard if args.n_hard is not None else defaults["n_hard"]
    n_train = args.n_train
    n_eval = args.n_eval
    if n_train is None and n_eval is None:
        n_train = defaults["n_train"]
        n_eval = defaults["n_eval"]
    elif n_train is None:
        n_train = n_hard - n_eval
    elif n_eval is None:
        n_eval = n_hard - n_train
    balance_repos = defaults["balance_repos"]

    if n_train <= 0 or n_eval <= 0:
        print(
            f"[fail] preset {args.preset}: invalid split "
            f"(n_train={n_train}, n_eval={n_eval}, n_hard={n_hard})",
            file=sys.stderr,
        )
        return 2
    if n_train + n_eval != n_hard:
        print(
            f"[fail] preset {args.preset}: n_train({n_train}) + "
            f"n_eval({n_eval}) != n_hard({n_hard}).\n"
            f"  Either match the preset's split (n_train={defaults['n_train']}, "
            f"n_eval={defaults['n_eval']}, n_hard={defaults['n_hard']}), "
            f"or override with at most ONE of --n-train/--n-eval so "
            f"the other is auto-computed to sum to --n-hard.",
            file=sys.stderr,
        )
        return 2

    id_field = SUITE_ID_FIELD[suite]
    print(f"reading {source} (id_field={id_field}, preset={args.preset})...")
    by_id = _load_rows(source, id_field)
    entries = _screen_baseline(by_id, min_runs=args.min_runs)
    print(f"  {len(entries)} tasks with complete ({args.min_runs}) baseline runs")

    # Stage 1: drop 5/5 (solved).
    before = len(entries)
    entries = [e for e in entries if e["passes"] < e["runs"]]
    dropped_solved = before - len(entries)
    if dropped_solved:
        print(f"  dropped {dropped_solved} tasks at 5/5 (already solved)")
    print(f"  {len(entries)} learnable tasks remain")

    if len(entries) < n_hard:
        print(
            f"[fail] only {len(entries)} learnable tasks but need "
            f"{n_hard}. Lower --n-hard or collect more baseline data.",
            file=sys.stderr,
        )
        return 1

    # Stage 2: shrink to n_hard by random-dropping lowest-pass first,
    # balancing across repos for SWE.
    if len(entries) > n_hard:
        before = len(entries)
        entries = _shrink_to_target(
            entries,
            target=n_hard,
            seed=args.seed,
            balance_repos=balance_repos,
        )
        print(
            f"  shrunk {before} -> {len(entries)} "
            f"({'repo-balanced' if balance_repos else 'uniform'} "
            f"random-drop, lowest-pass first)"
        )

    # Sort hardest-first for reporting; stratified splitter doesn't
    # care about order but the run dir name + cutoff_rate do.
    entries.sort(key=lambda e: (e["rate"], e["passes"], e["id"]))
    hardest = [(e["id"], e["passes"], e["runs"]) for e in entries]
    hardest_ids = [e["id"] for e in entries]
    cutoff_rate = entries[-1]["rate"]

    train_ids, eval_ids, strat_diag = _stratified_split(
        hardest, n_train=n_train, n_eval=n_eval, seed=args.seed
    )
    assert not (set(train_ids) & set(eval_ids)), "train/eval overlap"

    per_task = {
        e["id"]: {"passes": e["passes"], "runs": e["runs"], "rate": e["rate"]}
        for e in entries
    }
    from collections import Counter
    per_repo_selected = Counter(
        by_id[tid][0].get("repo", "") or "" for tid in hardest_ids
    )

    out_path = args.out
    if out_path is None:
        out_dir = Path("results/subsets")
        out_dir.mkdir(parents=True, exist_ok=True)
        name = (
            f"{suite}_hard{n_hard}_t{n_train}"
            f"_e{n_eval}_seed{args.seed}.json"
        )
        out_path = out_dir / name
    out_path.parent.mkdir(parents=True, exist_ok=True)

    any_row = next(iter(by_id.values()))[0]
    dataset = any_row.get("dataset", f"<{suite}>")
    report = {
        "dataset": dataset,
        "suite": suite,
        "source": str(source),
        "preset": args.preset,
        "n_total": len(by_id),
        "n_hard": n_hard,
        "n_train": n_train,
        "n_eval": n_eval,
        "seed": args.seed,
        "balance_repos": balance_repos,
        "stratified": True,
        "stratification": strat_diag,
        "cutoff_rate": cutoff_rate,
        "per_repo_selected": dict(per_repo_selected),
        "train_ids": train_ids,
        "eval_ids": eval_ids,
        "per_task": per_task,
    }
    out_path.write_text(json.dumps(report, indent=2))

    rates = [e["rate"] for e in entries]
    train_rates = [per_task[tid]["rate"] for tid in train_ids]
    eval_rates = [per_task[tid]["rate"] for tid in eval_ids]
    print(f"\nselected {len(hardest_ids)} tasks")
    print(
        f"  rate distribution: min={min(rates):.2f} max={max(rates):.2f} "
        f"mean={sum(rates)/len(rates):.2f}"
    )
    print(
        f"  stratified split (seed={args.seed}): "
        f"train={len(train_ids)} (mean {sum(train_rates)/len(train_rates):.2f}) "
        f"eval={len(eval_ids)} (mean {sum(eval_rates)/len(eval_rates):.2f})"
    )
    if strat_diag:
        per_bucket = "  ".join(
            f"{k}: {v['train']}/{v['eval']}" for k, v in sorted(strat_diag.items())
        )
        print(f"  per-bucket train/eval: {per_bucket}")
    if len(per_repo_selected) > 1:
        print("  per-repo selected:")
        for repo, n in per_repo_selected.most_common():
            print(f"    {repo:<32} {n}")
    print(f"\nwrote {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="select_hard_subset")
    p.add_argument(
        "--preset",
        choices=("mbpp", "swebench"),
        default=None,
        help=(
            "apply a dataset-specific preset with sensible defaults: "
            "drop 5/5, random-drop 0/5 if still over target, near-even "
            "train/eval split. ``mbpp``: 100 tasks, 60 train / 40 eval. "
            "``swebench``: 150 tasks, 90 train / 60 eval, balanced across "
            "repos. Individual flags (--n-hard, --n-train, etc.) override "
            "preset values. Omit --preset to use the legacy filter-chain."
        ),
    )
    p.add_argument(
        "--source",
        type=Path,
        default=None,
        help=(
            "baseline JSONL input. Defaults to "
            "results/baselines/<preset>.jsonl when --preset is set."
        ),
    )
    p.add_argument(
        "--suite",
        default=None,
        choices=sorted(SUITE_ID_FIELD.keys()),
        help="mbpp (task_id) or swebench (instance_id). Defaults from --preset.",
    )
    p.add_argument(
        "--n-hard",
        type=int,
        default=None,
        help=(
            "cap on the hardest subset. Under --preset, defaults come "
            "from _PRESET_DEFAULTS (mbpp=100, swebench=150). Without "
            "--preset, default is 250 (legacy filter-chain). The "
            "script FIRST drops every task with pass@1 == 1.0 (no "
            "room to improve), then caps to this value."
        ),
    )
    p.add_argument("--n-train", type=int, default=None)
    p.add_argument("--n-eval", type=int, default=None)
    p.add_argument(
        "--max-rate",
        type=float,
        default=1.0,
        help=(
            "drop tasks whose baseline pass@1 >= this threshold. Default "
            "1.0 keeps only tasks that failed at least once (real room "
            "to improve). Lower to be more selective (e.g. 0.8 drops "
            "near-solved tasks too)."
        ),
    )
    p.add_argument(
        "--min-rate",
        type=float,
        default=0.0,
        help=(
            "drop tasks whose baseline pass@1 <= this threshold. Default "
            "0.0 keeps every-failure tasks. A single-shot baseline fails "
            "outright on out-of-scope instances, and at 0.0 those are "
            "kept. Raise to 0.01 (or 0.19 for >=1/5) to drop "
            "unsolvable cases the skill bank can't flip."
        ),
    )
    p.add_argument(
        "--per-repo-max",
        type=int,
        default=0,
        help=(
            "cap the contribution of any single repo to N tasks. Only "
            "meaningful for SWE-Bench (MBPP+ has one repo). 0 = "
            "unlimited (default; preserves MBPP+ behaviour). On "
            "SWE-Bench a single repo can dominate the learnable pool; "
            "``--per-repo-max 25`` trims it to even out the eval."
        ),
    )
    p.add_argument(
        "--min-runs",
        type=int,
        default=5,
        help=(
            "drop tasks with fewer completed baseline runs. Default 5 "
            "matches the baseline_*.py default."
        ),
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--stratified",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "stratify the train/eval split by baseline pass@1 bucket so "
            "both sides see the same difficulty distribution. Default on. "
            "Pass --no-stratified for a flat random shuffle."
        ),
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help=(
            "output JSON path. Default: "
            "results/subsets/<suite>_hard<N>_t<NTRAIN>_e<NEVAL>_seed<SEED>.json"
        ),
    )
    args = p.parse_args(argv)

    # Preset path: dispatch to the target-shrink algorithm and return.
    # This is the recommended entrypoint for MBPP+ / SWE-Bench; the
    # legacy filter-chain below stays for custom runs.
    if args.preset is not None:
        return _run_preset(args)

    # Legacy filter-chain path: --source and --suite are required.
    if args.source is None or args.suite is None:
        print(
            "[fail] --source and --suite are required unless --preset is set",
            file=sys.stderr,
        )
        return 2
    # Legacy defaults (unchanged behaviour when user doesn't override).
    if args.n_hard is None:
        args.n_hard = 250
    if args.n_train is None:
        args.n_train = 150
    if args.n_eval is None:
        args.n_eval = 100
    if args.n_train + args.n_eval > args.n_hard:
        print(
            f"[fail] n_train({args.n_train}) + n_eval({args.n_eval}) > "
            f"n_hard({args.n_hard})",
            file=sys.stderr,
        )
        return 2

    id_field = SUITE_ID_FIELD[args.suite]
    print(f"reading {args.source} (id_field={id_field})...")
    by_id = _load_rows(args.source, id_field)
    print(f"  {len(by_id)} distinct tasks in baseline")

    ranked = _rank_by_difficulty(by_id, min_runs=args.min_runs)
    before_filter = len(ranked)

    # Stage 1: drop tasks the baseline already solves — no room to
    # improve.
    dropped_easy = [(tid, p, r) for (tid, p, r) in ranked if (p / r) >= args.max_rate]
    ranked = [(tid, p, r) for (tid, p, r) in ranked if (p / r) < args.max_rate]
    if dropped_easy:
        print(
            f"  dropped {len(dropped_easy)} tasks with pass@1 >= "
            f"{args.max_rate:.2f} (no room to improve)"
        )

    # Stage 2: drop tasks the baseline never solves — likely out of
    # scope for the single-shot LLM, can't be improved by skills
    # alone. Optional; off by default.
    if args.min_rate > 0.0:
        dropped_hard = [(tid, p, r) for (tid, p, r) in ranked if (p / r) <= args.min_rate]
        ranked = [(tid, p, r) for (tid, p, r) in ranked if (p / r) > args.min_rate]
        if dropped_hard:
            print(
                f"  dropped {len(dropped_hard)} tasks with pass@1 <= "
                f"{args.min_rate:.2f} (out-of-scope, can't flip 0→1)"
            )

    print(f"  {len(ranked)} tasks in the learnable band")

    # Stage 3: per-repo cap to prevent any single repo from swamping
    # the eval (SWE-Bench-specific; MBPP+ has one repo so this is a
    # no-op at default per_repo_max=0).
    if args.per_repo_max > 0:
        ranked = _cap_per_repo(ranked, by_id, args.per_repo_max)
        print(
            f"  {len(ranked)} tasks remain after per-repo cap "
            f"(max {args.per_repo_max}/repo)"
        )

    n_available = len(ranked)
    n_hard_effective = min(args.n_hard, n_available)
    if n_hard_effective < args.n_train + args.n_eval:
        print(
            f"[fail] only {n_hard_effective} usable hard tasks available "
            f"but n_train+n_eval = {args.n_train + args.n_eval}. "
            f"Either reduce --n-train/--n-eval, raise --max-rate (to "
            f"include easier tasks), or collect more baseline data.",
            file=sys.stderr,
        )
        return 1
    if n_hard_effective < args.n_hard:
        print(
            f"  note: requested --n-hard={args.n_hard} but only "
            f"{n_available} hard tasks available; capping at "
            f"{n_hard_effective}."
        )

    hardest = ranked[:n_hard_effective]
    hardest_ids = [tid for (tid, _p, _r) in hardest]
    cutoff_rate = hardest[-1][1] / hardest[-1][2]

    strat_diag: dict[str, dict] = {}
    if args.stratified:
        train_ids, eval_ids, strat_diag = _stratified_split(
            hardest,
            n_train=args.n_train,
            n_eval=args.n_eval,
            seed=args.seed,
        )
    else:
        rng = random.Random(args.seed)
        shuffled = list(hardest_ids)
        rng.shuffle(shuffled)
        train_ids = shuffled[: args.n_train]
        eval_ids = shuffled[args.n_train : args.n_train + args.n_eval]

    # Sanity: train and eval must not overlap.
    assert not set(train_ids) & set(eval_ids), "train/eval overlap (bug)"

    per_task = {
        tid: {"passes": passes, "runs": runs, "rate": passes / runs}
        for (tid, passes, runs) in hardest
    }

    out_path = args.out
    if out_path is None:
        out_dir = Path("results/subsets")
        out_dir.mkdir(parents=True, exist_ok=True)
        name = (
            f"{args.suite}_hard{args.n_hard}_t{args.n_train}"
            f"_e{args.n_eval}_seed{args.seed}.json"
        )
        out_path = out_dir / name
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Extract dataset name from any row (first row of first task).
    any_row = next(iter(by_id.values()))[0]
    dataset = any_row.get("dataset", f"<{args.suite}>")

    # Per-repo breakdown of the selected subset (SWE-relevant; noop on MBPP+)
    from collections import Counter
    per_repo_selected = Counter(by_id[tid][0].get("repo", "") for tid in hardest_ids)

    report = {
        "dataset": dataset,
        "suite": args.suite,
        "source": str(args.source),
        "n_total": len(by_id),
        "n_complete": before_filter,
        "n_hard_requested": args.n_hard,
        "n_hard_effective": len(hardest_ids),
        "max_rate": args.max_rate,
        "min_rate": args.min_rate,
        "per_repo_max": args.per_repo_max,
        "n_train": args.n_train,
        "n_eval": args.n_eval,
        "seed": args.seed,
        "stratified": args.stratified,
        "stratification": strat_diag,
        "cutoff_rate": cutoff_rate,
        "per_repo_selected": dict(per_repo_selected),
        "train_ids": train_ids,
        "eval_ids": eval_ids,
        "per_task": per_task,
    }
    out_path.write_text(json.dumps(report, indent=2))

    # Console summary
    rates = [p / r for (_, p, r) in hardest]
    n_zero = sum(1 for rt in rates if rt == 0.0)
    n_below_50 = sum(1 for rt in rates if rt < 0.5)
    print(f"\nselected {len(hardest_ids)} hardest tasks")
    print(f"  success-rate cutoff: {cutoff_rate:.2f}  "
          f"(all kept tasks have pass@1 <= {cutoff_rate:.2f})")
    print(f"  rate distribution: zero={n_zero}  <0.5={n_below_50}  "
          f"min={min(rates):.2f}  max={max(rates):.2f}  "
          f"mean={sum(rates)/len(rates):.2f}")
    split_mode = "stratified" if args.stratified else "flat"
    train_rates = [per_task[tid]["rate"] for tid in train_ids]
    eval_rates = [per_task[tid]["rate"] for tid in eval_ids]
    print(
        f"  split ({split_mode}, seed={args.seed}): "
        f"train={len(train_ids)} (mean rate={sum(train_rates)/len(train_rates):.2f})  "
        f"eval={len(eval_ids)} (mean rate={sum(eval_rates)/len(eval_rates):.2f})"
    )
    if strat_diag:
        per_bucket = "  ".join(
            f"{k}: {v['train']}/{v['eval']}" for k, v in sorted(strat_diag.items())
        )
        print(f"  per-bucket train/eval: {per_bucket}")
    if len(per_repo_selected) > 1:
        print("  per-repo selected:")
        for repo, n in per_repo_selected.most_common():
            print(f"    {repo:<32} {n}")
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
