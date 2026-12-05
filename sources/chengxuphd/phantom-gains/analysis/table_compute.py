"""Regenerate the compute table (Appendix H) from the released records.

Groups the released runs into the experiment classes the paper reports, rather than
listing internal run identifiers. Verifies that the grouping is exhaustive --- an ungrouped
run would silently drop from the totals, which is the failure mode this check exists for,
and did catch: the two policy-gradient seeds were missing from an earlier grouping.

    python analysis/table_compute.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledger.costs import collect  # noqa: E402

GROUPS: list[tuple[str, list[str]]] = [
    ("Primary audits, difficulty band ($n{=}1{,}163$)",
     ["star-hbl", "ttrl-hbl", "distill-hbl"]),
    ("Primary audits, MATH-500 and AIME",
     ["star-full", "ttrl-full", "ttrl-aime", "distill-aime"]),
    ("Matched AIME ladder, 3 arms $\\times$ seeds (revision)",
     ["mvsft-aime-s0", "mvsft-aime-s1", "mvsft-aime-s2", "star-aime-s0",
      "distill-aime-s1", "distill-aime-s2"]),
    ("Policy-gradient arms (revision)",
     ["ttrl-rl-aime", "ttrl-rl-aime-s1", "ttrl-rl-aime-s2", "ttrl-rl-band175"]),
    ("Seed replication (2 methods $\\times$ 2 seeds)",
     ["star-seed1", "star-seed2", "ttrl-seed1", "ttrl-seed2"]),
    ("Noise floors (4 benchmarks)",
     ["noop-tinker-hardband-l-Qwen3-8B-n1163k128",
      "noop-tinker-aime-gpt-oss-20b-n60k128",
      "noop-tinker-aime-Qwen3-8B-n60k128",
      "noop-tinker-Qwen3-8B-n200k128",
      "noop-tinker-hardband-Qwen3-8B-n112k128",
      "noop-tinker-Qwen3-8B-n8k32",
      "noop-Qwen3-0.6B-n4k16"]),
    ("Benchmark construction and model profiling",
     ["hardband-profile-Qwen3-8B-n11000k8", "aime-headroom-k128",
      "hardband-profile-Qwen3-8B-n800k8", "profile-math500-Qwen3.5-4B-n200k8",
      "profile-math500-Llama-3.2-3B-n200k8", "profile-math500-gpt-oss-20b-n200k8",
      "profile-Qwen3-8B-n200k8"]),
    ("Out-of-domain probes (3 replicates each)",
     ["collateral-star-hbl", "collateral-ttrl-hbl",
      "collateral-star-hbl-v2", "collateral-ttrl-hbl-v2",
      "collateral-star-hbl-v3", "collateral-ttrl-hbl-v3"]),
    ("Batch-invariance test (F1 mechanism)",
     ["batch-invariance", "batch-invariance-smoke"]),
    ("Pilot audits, 112-problem band", ["star-hardband", "ttrl-hardband"]),
    ("Method pilots and calibration",
     ["distill-pilot", "star-pilot", "star-pilot2", "ttrl-pilot"]),
]


def main() -> None:
    runs = {r.run_id: r for r in collect()}
    grouped: set[str] = set()
    rows, totals = [], [0, 0, 0.0]

    for label, ids in GROUPS:
        present = [i for i in ids if i in runs]
        grouped |= set(present)
        n = sum(runs[i].n_samples for i in present)
        t = sum(runs[i].completion_tokens for i in present)
        c = sum(runs[i].usd for i in present)
        totals[0] += n; totals[1] += t; totals[2] += c
        rows.append((label, len(present), n, t, c))

    missing = set(runs) - grouped
    if missing:
        raise SystemExit(f"ungrouped runs would vanish from the totals: {sorted(missing)}")

    def fmt(n: int, t: int, c: float) -> str:
        ns = f"{n / 1e6:.2f}" if n >= 5_000 else "$<0.01$"
        cs = f"{c:,.0f}" if c >= 1 else "$<1$"
        return f"{ns} & {t / 1e6:,.0f} & {cs}"

    for label, k, n, t, c in rows:
        print(f"{label} & {k} & {fmt(n, t, c)} \\\\")
    print(f"\\textbf{{Total}} & \\textbf{{{len(grouped)}}} & "
          f"\\textbf{{{totals[0] / 1e6:.2f}}} & \\textbf{{{totals[1] / 1e6:,.0f}}} & "
          f"\\textbf{{{totals[2]:,.0f}}} \\\\")


if __name__ == "__main__":
    main()
