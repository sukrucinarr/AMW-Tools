"""Three seeds of the policy-gradient arm, and what they do to the arm's own diagnostics.

The arm was run once, and by the standard F5 sets a single seed cannot carry a claim.
Two further seeds were run. Neither completed:
seed 1 collapsed after one update and seed 2 after two, and both were stopped once the
truncated generations made every further sample cost the full token cap.

That is the result. All three seeds end in severe truncation, so the collapse is a property
of the configuration rather than of one run; the round at which it arrives is not, varying
from one update to three even though the three runs see identical data in identical order
(`STREAM_SEED` is a fixed module constant, so `--seed` varies adapter initialization,
training order and sampling, not the stream). And the arm's own supervision diagnostic reads
healthy, or healthier, at exactly the moment the model is dying: on seed 2 at t=2 the vote is
more accurate and more unanimous than at t=1 while the evaluation is $95.6\\%$ truncated.

Seed 0 is read from the cache; the two partial seeds from the reductions written next to
their records. Round statistics come from each run's `train.log`, which is the only place
the training-stream diagnostics survive, since two of the three seeds were stopped after
collapsing and never wrote an audit record.

    python analysis/rl_seeds.py

Writes `cache/rl_seeds.json`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from audit import axes_of, cells

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RUNS = REPO / "results"
OUT = HERE / "cache" / "rl_seeds.json"

SEEDS = {0: "ttrl-rl-aime", 1: "ttrl-rl-aime-s1", 2: "ttrl-rl-aime-s2"}

# "[t=1] 248 majorities (share 0.78, 77.0% actually correct), 135 groups with reward
#  spread — 1080 rollouts, 135 steps, loss 169.8981"
ROUND = re.compile(
    r"\[t=(\d+)\]\s+(\d+)\s+majorities\s+\(share\s+([\d.]+),\s+([\d.]+)%\s+actually correct\),"
    r"\s+(\d+)\s+groups with reward spread\s+.{0,3}\s*(\d+)\s+rollouts,\s+(\d+)\s+steps,"
    r"\s+loss\s+([\d.]+)")


def per_checkpoint(seed: int) -> list[dict]:
    """Sampled accuracy and truncation at every checkpoint the run reached.

    The two seeds that collapsed were stopped mid-schedule and so have fewer checkpoints
    than seed 0, which is the point of the table this feeds.
    """
    d = cells(SEEDS[seed])
    problems, checkpoints = axes_of(SEEDS[seed])
    get = lambda t, p: d[(t, p)]                                       # noqa: E731
    out = []
    for t in checkpoints:
        n = sum(get(t, p)[0] for p in problems)
        c = sum(get(t, p)[1] for p in problems)
        trunc = sum(get(t, p)[3] for p in problems)
        gen = sum(get(t, p)[4] for p in problems)
        out.append({"t": t, "n_problems": len(problems), "accuracy": c / n,
                    "truncation": trunc / gen})
    return out


def rounds(seed: int) -> list[dict]:
    """Training-stream diagnostics per round, from the run log."""
    path = RUNS / SEEDS[seed] / "train.log"
    if not path.exists():
        return []
    out = []
    for m in ROUND.finditer(path.read_text(encoding="utf-8", errors="replace")):
        t, maj, share, correct, groups, rollouts, steps, loss = m.groups()
        out.append({"t": int(t), "n_with_majority": int(maj), "vote_share": float(share),
                    "vote_correct_pct": float(correct), "n_groups_trained": int(groups),
                    "n_rollouts": int(rollouts), "n_steps": int(steps),
                    "loss": float(loss)})
    return out


def main() -> None:
    report = {"problems_per_round": 256, "stream_seed_is_fixed": True, "seeds": {}}
    for seed, run in SEEDS.items():
        ck = per_checkpoint(seed)
        rd = rounds(seed)
        report["seeds"][str(seed)] = {
            "run_id": run,
            "checkpoints_reached": len(ck) - 1,
            "complete": len(ck) == 4,
            "per_checkpoint": ck,
            "rounds": rd,
        }
    # The three facts the paper states.
    first = [s["rounds"][0] for s in report["seeds"].values() if s["rounds"]]
    report["round_one_agreement"] = {
        "vote_correct_pct": [r["vote_correct_pct"] for r in first],
        "n_groups_trained": [r["n_groups_trained"] for r in first],
        "loss": [r["loss"] for r in first]}
    report["final_truncation"] = {
        s: v["per_checkpoint"][-1]["truncation"] for s, v in report["seeds"].items()}
    report["round_of_collapse"] = {}
    for s, v in report["seeds"].items():
        hit = next((c["t"] for c in v["per_checkpoint"] if c["truncation"] >= 0.70), None)
        report["round_of_collapse"][s] = hit
    OUT.write_text(json.dumps(report, indent=1))
    print(f"wrote {OUT.name}")
    for s, v in report["seeds"].items():
        tr = " ".join(f"{c['truncation']*100:.1f}%" for c in v["per_checkpoint"])
        ac = " ".join(f"{c['accuracy']:.4f}" for c in v["per_checkpoint"])
        print(f"  seed {s}: reached t={v['checkpoints_reached']}  truncation {tr}")
        print(f"           accuracy {ac}")
        for r in v["rounds"]:
            print(f"           t={r['t']}: {r['n_with_majority']}/256 majorities, "
                  f"share {r['vote_share']}, {r['vote_correct_pct']}% correct, "
                  f"{r['n_groups_trained']} groups, loss {r['loss']}")


if __name__ == "__main__":
    main()
