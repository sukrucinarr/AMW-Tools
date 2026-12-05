"""Build the success-count cache the figure and table scripts read.

Every figure in the paper is generated from `results/<id>/records.jsonl`. This reduces
those files once to the only statistics any figure needs --- samples drawn, samples
correct, the greedy verdict, truncations and generations, per (checkpoint, problem) ---
so that a figure does not re-read every run.

    python analysis/cache_build.py

Writes `analysis/cache/successes.json` (~2 MB). The cache is committed, so this only needs
running if you re-derive `results/` from per-sample records of your own.
"""

from __future__ import annotations

import collections
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RUNS = REPO / "results"
CACHE = Path(__file__).resolve().parent / "cache" / "successes.json"

RUN_IDS = [
    "star-hbl", "ttrl-hbl", "distill-hbl",
    "star-full", "ttrl-full",
    "ttrl-aime", "distill-aime",
    "star-seed1", "star-seed2", "ttrl-seed1", "ttrl-seed2",
    # The matched AIME ladder: one stream, one retained volume, three seeds, only the
    # source of the correctness filter varying. Supersedes ttrl-aime vs distill-aime,
    # which differed in stream and by 4.9x in training volume.
    "mvsft-aime-s0", "mvsft-aime-s1", "mvsft-aime-s2",
    "star-aime-s0", "distill-aime-s1", "distill-aime-s2",
    # Policy gradient rather than SFT on the majority vote.
    "ttrl-rl-aime", "ttrl-rl-band175",
    "noop-tinker-hardband-l-Qwen3-8B-n1163k128",
    "noop-tinker-aime-Qwen3-8B-n60k128",
    "noop-tinker-Qwen3-8B-n200k128",
    "noop-tinker-hardband-Qwen3-8B-n112k128",
    "hardband-profile-Qwen3-8B-n11000k8",
    # The two policy-gradient seeds that were stopped after collapsing.
    "ttrl-rl-aime-s1", "ttrl-rl-aime-s2",
]


def reduce_run(path: Path) -> dict[str, list[int]]:
    """[n_sampled, n_correct_sampled, greedy_correct (-1 if none), n_truncated, n_gen]."""
    counts: dict[tuple[int, str], list[int]] = collections.defaultdict(
        lambda: [0, 0, -1, 0, 0])
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            entry = counts[(row["t"], row["problem_id"])]
            entry[4] += row["n"]
            entry[3] += row.get("truncated", 0)
            if row["mode"] == "sampled":
                entry[0] += row["n"]
                entry[1] += row["correct"]
            else:
                # One greedy draw per problem per checkpoint; the ledger's single-decode
                # protocol is the verdict itself, not a rate.
                entry[2] = int(row["correct"] > 0)
    return {f"{t}|{pid}": v for (t, pid), v in counts.items()}


def main() -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    cache = {}
    for run_id in RUN_IDS:
        cache[run_id] = reduce_run(RUNS / run_id / "records.jsonl")
        print(f"  {run_id}: {len(cache[run_id])} (checkpoint, problem) cells")
    CACHE.write_text(json.dumps(cache))
    print(f"wrote {CACHE.relative_to(REPO)}")


if __name__ == "__main__":
    main()
