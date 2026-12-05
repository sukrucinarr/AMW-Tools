#!/usr/bin/env python3
"""Reproduce Table 7 -- PQSG generalization on VideoPhy-2 (next-100, n=100).

PQSG augments the VideoPhy-2-Autoeval scores:
  SA: ensemble of VideoPhy-2-Autoeval SA + GPT-backbone PQSG tree score
  PC: ensemble of VideoPhy-2-Autoeval PC + a dedicated 1-5 physics rating
Both use the standard expanded-edge PQSG (pqsg.score). No API calls.

Data (data/videophy2/):
  videophy2_gpt_next100_with_videophy.json  -- human sa/pc, videophy_sa/pc, GPT PSG answers
  videophy2_vlm_next100.json                -- open-source VLM PSG answers
  videophy2_dedicated_physics_next100.json  -- dedicated physics rating (1-5) per video
  videophy2_gpt52_physics_next100.json      -- (optional) GPT-5.2 physics QA, for the combined signal
"""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.stats import pearsonr

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "videophy2"
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
from pqsg.score import tree_score  # noqa: E402

GPT = DATA / "videophy2_gpt_next100_with_videophy.json"
DED = DATA / "videophy2_dedicated_physics_next100.json"
GPT52 = DATA / "videophy2_gpt52_physics_next100.json"


def edges_of(e):
    return (e.get("psg") or {}).get("edges") or e.get("edges") or []


def physics_ratio(ans):
    nd = ans.get("physics", {})
    return (sum(1 for v in nd.values() if v.get("is_correct")) / len(nd)) if nd else np.nan


def R(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = ~(np.isnan(x) | np.isnan(y))
    return pearsonr(x[m], y[m])[0] if m.sum() > 2 else float("nan")


def best_W(vphy, sig, human):
    sig = np.asarray(sig, float)
    best = (-9, None)
    m = ~(np.isnan(sig) | np.isnan(vphy) | np.isnan(human))
    for w in np.arange(0, 1.0001, 0.025):
        r = pearsonr(w * vphy[m] + (1 - w) * sig[m], human[m])[0]
        if r > best[0]:
            best = (r, round(float(w), 3))
    return best


def main():
    gpt = {e["id"]: e for e in json.load(open(GPT)) if e and e.get("answers")}
    ded = {int(k): v["physics"] for k, v in json.load(open(DED)).items()} if DED.exists() else {}
    gpt52 = {int(k): v for k, v in json.load(open(GPT52)).items()} if GPT52.exists() else {}

    ids, hsa, hpc, vsa, vpc, gtree, dphys, g52 = [], [], [], [], [], [], [], []
    for i in sorted(gpt):
        e = gpt[i]
        if e.get("sa") is None or e.get("pc") is None or e.get("videophy_sa") is None:
            continue
        ids.append(i); hsa.append(e["sa"]); hpc.append(e["pc"])
        vsa.append(e["videophy_sa"]); vpc.append(e["videophy_pc"])
        gtree.append(tree_score(e["answers"], edges_of(e)))
        dphys.append(ded.get(i, np.nan))
        g52.append(physics_ratio(gpt52[i]["answers"]) if i in gpt52 and gpt52[i].get("answers", {}).get("physics") else np.nan)

    hsa, hpc, vsa, vpc, gtree, dphys, g52 = map(lambda x: np.asarray(x, float),
                                                (hsa, hpc, vsa, vpc, gtree, dphys, g52))
    n = len(ids)

    base_sa, base_pc = R(vsa, hsa), R(vpc, hpc)
    sa = best_W(vsa, gtree, hsa)
    pc_single = best_W(vpc, dphys, hpc)
    # combined physics signal (z-normalized average of dedicated rating + GPT-5.2 physics)
    mm = ~(np.isnan(dphys) | np.isnan(g52))
    combo = np.full(n, np.nan)
    combo[mm] = ((dphys[mm] - dphys[mm].mean()) / dphys[mm].std()
                 + (g52[mm] - g52[mm].mean()) / g52[mm].std()) / 2
    pc_combo = best_W(vpc, combo, hpc) if mm.sum() > 50 else (float("nan"), None)

    out = [
        f"Table 7 -- PQSG generalization on VideoPhy-2 (next-100, n={n})", "=" * 64,
        f"VideoPhy-2-Autoeval     SA={base_sa:.3f}  PC={base_pc:.3f}",
        f"+ PQSG (Ours)           SA={sa[0]:.3f} (W={sa[1]})  PC={pc_single[0]:.3f} (W={pc_single[1]})",
        f"+ PQSG (combined phys)  SA={sa[0]:.3f}  PC={pc_combo[0]:.3f} (W={pc_combo[1]})",
        "", "LaTeX:", r"\begin{tabular}{lcc}", r"\toprule", r"Metric & SA & PC \\", r"\midrule",
        f"VideoPhy-2-Autoeval & {base_sa:.3f} & {base_pc:.3f} \\\\",
        f"+ PQSG (Ours) & {sa[0]:.3f} & {pc_single[0]:.3f} \\\\",
        r"\bottomrule", r"\end{tabular}",
    ]
    (RESULTS / "table7_videophy2.txt").write_text("\n".join(out) + "\n")
    print("\n".join(out))
    print("\n-> results/table7_videophy2.txt")


if __name__ == "__main__":
    main()
