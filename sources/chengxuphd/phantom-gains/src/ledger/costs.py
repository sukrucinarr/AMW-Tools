"""Resource accounting, generated from the run records rather than maintained by hand.

Every paper needs a compute-cost section, and it is the section most often reconstructed
from memory months later. These numbers come straight from the per-sample records — the
same append-only files the ledger is computed from — so the table cannot drift from what
actually ran.

    python -m ledger.costs            # human-readable summary
    python -m ledger.costs --markdown # the same table in Markdown

Reported per run: samples, tokens, measured USD, and what the run was for. Sampling and
training are separated because they scale differently.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from .config import RUNS_DIR, TOTAL_BUDGET_USD
from .records import read_records

# What each run was for, and where it appears in the paper. Runs not listed here still
# appear in the table, with a blank purpose.
PURPOSE = {
    # Controls. Every claim is stated against one of these.
    "noop-tinker-Qwen3-8B-n200k128": "**MATH-500 noise floor** — F1, Table 8",
    "noop-tinker-aime-Qwen3-8B-n60k128": "**AIME noise floor** — F1/F7, Table 8",
    "noop-tinker-hardband-l-Qwen3-8B-n1163k128": "**difficulty-band noise floor** — Table 8",
    "noop-tinker-hardband-Qwen3-8B-n112k128": "band floor, 112-problem pilot",
    "noop-tinker-aime-gpt-oss-20b-n60k128": "AIME floor on a second backbone — Table 8",
    "noop-Qwen3-0.6B-n4k16": "local harness validation (free)",
    "noop-tinker-Qwen3-8B-n8k32": "hosted-backend calibration",
    "batch-invariance": "F1 mechanism: batched against serialized greedy decoding",

    # Primary audits.
    "star-full": "STaR audit, MATH-500 — Table 12",
    "ttrl-full": "majority-vote SFT audit, MATH-500 — Table 12",
    "star-hbl": "**STaR, 1,163-problem difficulty band** — Tables 3, 12",
    "ttrl-hbl": "**majority-vote SFT, difficulty band** — Tables 3, 12",
    "distill-hbl": "distillation on the band — corruption withdrawn under F3",
    "ttrl-aime": "majority-vote SFT on AIME itself — superseded, Section 4.2",
    "distill-aime": "distillation on AIME — ladder seed 0, Tables 2, 5",

    # The matched AIME ladder: one stream, one retained volume, three seeds (Section 5).
    "mvsft-aime-s0": "**matched ladder**: majority-vote SFT, seed 0",
    "mvsft-aime-s1": "matched ladder: majority-vote SFT, seed 1",
    "mvsft-aime-s2": "matched ladder: majority-vote SFT, seed 2",
    "star-aime-s0": "matched ladder: STaR, seed 0",
    "distill-aime-s1": "matched ladder: distillation, seed 1",
    "distill-aime-s2": "matched ladder: distillation, seed 2",

    # Policy gradient on a majority-vote reward (Appendix D).
    "ttrl-rl-aime": "policy gradient, AIME — seed 0; counts withdrawn under F3",
    "ttrl-rl-aime-s1": "policy gradient, AIME — seed 1, collapsed after one update",
    "ttrl-rl-aime-s2": "policy gradient, AIME — seed 2, collapsed after two",
    "ttrl-rl-band175": "policy gradient, 175-problem band subsample",

    # Seed replication — the most expensive failure mode (F5).
    "star-seed1": "seed replication: STaR, seed 1 — Table 9",
    "star-seed2": "seed replication: STaR, seed 2 — Table 9",
    "ttrl-seed1": "seed replication: majority-vote SFT, seed 1 — Table 9",
    "ttrl-seed2": "seed replication: majority-vote SFT, seed 2 — Table 9",

    # Benchmark construction and model profiling.
    "profile-Qwen3-8B-n200k8": "MATH-500 base-model difficulty profile",
    "aime-headroom-k128": "AIME expansion headroom at k=128",
    "hardband-profile-Qwen3-8B-n800k8": "difficulty-band selection, pilot pool",
    "hardband-profile-Qwen3-8B-n11000k8": "**difficulty-band selection**, 11k pool — Appendix J",
    "profile-math500-Llama-3.2-3B-n200k8": "backbone search — base model unusable",
    "profile-math500-Qwen3.5-4B-n200k8": "backbone search — no weaker instruct model",
    "profile-math500-gpt-oss-20b-n200k8": "second-backbone capability profile",

    # Out-of-domain probes, three replicates each (Appendix N). The first replicate of
    # each arm predates per-sample logging for the refusal probe.
    "collateral-star-hbl": "probes: STaR, replicate 1",
    "collateral-star-hbl-v2": "probes: STaR, replicate 2",
    "collateral-star-hbl-v3": "probes: STaR, replicate 3",
    "collateral-ttrl-hbl": "probes: majority-vote SFT, replicate 1",
    "collateral-ttrl-hbl-v2": "probes: majority-vote SFT, replicate 2",
    "collateral-ttrl-hbl-v3": "probes: majority-vote SFT, replicate 3",

    # Pilots. Four of the seven failure modes were exposed by these, for $2 between them.
    "star-pilot": "STaR pilot 1 — caught a null-training bug",
    "star-pilot2": "STaR pilot 2 — training-intensity calibration",
    "ttrl-pilot": "majority-vote SFT pilot",
    "distill-pilot": "distillation control pilot",
    "star-hardband": "STaR, 112-problem band — underpowered, F4",
    "ttrl-hardband": "majority-vote SFT, 112-problem band — F4",
}


@dataclass(slots=True)
class RunCost:
    run_id: str
    model: str
    method: str
    n_samples: int
    prompt_tokens: int
    completion_tokens: int
    usd: float
    truncation_rate: float

    @property
    def purpose(self) -> str:
        return PURPOSE.get(self.run_id, "")


def collect(runs_dir: Path = RUNS_DIR) -> list[RunCost]:
    runs: list[RunCost] = []
    for path in sorted(runs_dir.glob("*/records.jsonl")):
        n = prompt = completion = truncated = 0
        usd = 0.0
        model = method = ""
        for record in read_records(path):
            n += 1
            prompt += record.prompt_tokens
            completion += record.completion_tokens
            usd += record.cost_usd
            truncated += int(record.truncated)
            model = model or record.backend
            method = method or record.method
        if n:
            runs.append(
                RunCost(
                    run_id=path.parent.name,
                    model=model.split(":")[-1].split("/")[-1][:24],
                    method=method,
                    n_samples=n,
                    prompt_tokens=prompt,
                    completion_tokens=completion,
                    usd=usd,
                    truncation_rate=truncated / n,
                )
            )
    return runs


def summarise(runs: list[RunCost]) -> dict:
    total = sum(r.usd for r in runs)
    return {
        "n_runs": len(runs),
        "n_samples": sum(r.n_samples for r in runs),
        "completion_tokens": sum(r.completion_tokens for r in runs),
        "prompt_tokens": sum(r.prompt_tokens for r in runs),
        "total_usd": round(total, 2),
        "budget_usd": TOTAL_BUDGET_USD,
        "remaining_usd": round(TOTAL_BUDGET_USD - total, 2),
        "pct_of_budget": round(100 * total / TOTAL_BUDGET_USD, 2),
    }


def as_markdown(runs: list[RunCost]) -> str:
    lines = [
        "| Run | Samples | Completion tokens | USD | Purpose |",
        "|---|---:|---:|---:|---|",
    ]
    for r in sorted(runs, key=lambda r: -r.usd):
        lines.append(
            f"| `{r.run_id}` | {r.n_samples:,} | {r.completion_tokens / 1e6:.1f}M | "
            f"${r.usd:,.2f} | {r.purpose} |"
        )
    s = summarise(runs)
    lines.append(
        f"| **Total** | **{s['n_samples']:,}** | "
        f"**{s['completion_tokens'] / 1e6:.1f}M** | **${s['total_usd']:,.2f}** | "
        f"{s['pct_of_budget']:.1f}% of the ${s['budget_usd']:,.0f} ceiling |"
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    runs = collect()
    if args.markdown:
        print(as_markdown(runs))
        return
    if args.json:
        print(json.dumps({"runs": [r.__dict__ for r in runs], **summarise(runs)}, indent=2))
        return

    print(f"\n{'run':<34}{'samples':>9}{'tokens':>10}{'USD':>9}  trunc")
    print("-" * 74)
    for r in sorted(runs, key=lambda r: -r.usd):
        print(
            f"{r.run_id:<34}{r.n_samples:>9,}{r.completion_tokens / 1e6:>9.1f}M"
            f"{r.usd:>9.2f}{r.truncation_rate:>7.0%}"
        )
    s = summarise(runs)
    print("-" * 74)
    print(f"{'TOTAL':<34}{s['n_samples']:>9,}{s['completion_tokens'] / 1e6:>9.1f}M{s['total_usd']:>9.2f}")
    print(
        f"\n  ${s['total_usd']:,.2f} of ${s['budget_usd']:,.0f} "
        f"({s['pct_of_budget']:.1f}%) — ${s['remaining_usd']:,.2f} remaining\n"
    )


if __name__ == "__main__":
    main()
