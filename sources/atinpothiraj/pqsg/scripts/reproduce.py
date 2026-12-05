#!/usr/bin/env python3
"""
Reproduce the main PQSG tables from cached PSGs and QA answers.

  python scripts/reproduce.py

Reads:
  data/cached_psgs.json      -- arxiv-prompt PSGs for all 195 videos (Gemini-generated)
  data/cached_qa_gemini.json -- Gemini-2.5-Flash QA answers for all 195 videos
  data/cached_qa_gpt5.json   -- GPT-5 QA answers for all 195 videos
  data/human_likert_scores.csv -- per-video human Likert scores

Writes:
  results/table1_overall_correlation.txt
  results/table4_model_comparison.txt
"""

import json
import os
import sys
from pathlib import Path
from collections import defaultdict

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)

sys.path.insert(0, str(ROOT))
from pqsg.score import tree_score, category_scores  # noqa: E402

QA_GEMINI = DATA / "cached_qa_gemini.json"          # Gemini-2.5-Flash (original paper backend)
QA_GEMINI_PRO = DATA / "cached_qa_gemini_pro.json"  # Gemini-2.5-Pro
QA_GPT5 = DATA / "cached_qa_gpt5.json"               # GPT-5 (original paper backend)
QA_GPT54 = DATA / "cached_qa_gpt54.json"             # GPT-5.4
QA_GPT55 = DATA / "cached_qa_gpt55.json"             # GPT-5.5 (strongest, recommended)
QA_GPT55_REFVIDEO = DATA / "cached_qa_gpt55_refvideo.json"      # Table 11 ablation
QA_GPT55_DIFFPROMPTS = DATA / "cached_qa_gpt55_diffprompts.json"  # Table 11 ablation
HUMAN_CSV = DATA / "human_likert_scores.csv"

MODEL_LABELS = {"sora": "Sora 2", "veo": "Veo 3", "wan": "Wan 2.1"}
MODEL_ORDER = ["sora", "veo", "wan"]


def load_qa(path):
    with open(path) as f:
        return [e for e in json.load(f) if e and e.get("answers")]


def load_human():
    import pandas as pd
    df = pd.read_csv(HUMAN_CSV)
    df["overall"] = df[["object_avg", "action_avg", "physics_avg"]].mean(axis=1)
    return df


# ----------------------------------------------------------
# Table 1: overall correlation with human Likert
# ----------------------------------------------------------
def table1():
    from scipy.stats import pearsonr, kendalltau, spearmanr
    human = load_human()
    rows = ["=" * 70,
            "TABLE 1: PQSG vs human overall Likert (mean of object/action/physics)",
            "=" * 70,
            "",
            f"{'QA Method':<22} {'Pearson r':>10} {'Kendall t':>10} {'Spearman r':>11} {'N':>4}",
            "-" * 70]
    latex_rows = []
    for label, path in [("Gemini-2.5-Flash", QA_GEMINI),
                         ("Gemini-2.5-Pro",   QA_GEMINI_PRO),
                         ("GPT-5",            QA_GPT5),
                         ("GPT-5.4",          QA_GPT54),
                         ("GPT-5.5",          QA_GPT55)]:
        if not path.exists():
            rows.append(f"{label:<22} {'(no data)':>10}")
            continue
        qa = load_qa(path)
        pairs = []
        for entry in qa:
            edges = entry.get("psg", {}).get("edges", [])
            score = tree_score(entry["answers"], edges)
            h = human[human["id"] == entry["id"]]
            if h.empty:
                continue
            ho = h.iloc[0]["overall"]
            if ho == ho:  # not nan
                pairs.append((score, ho))
        if len(pairs) < 3:
            continue
        a, b = zip(*pairs)
        rp, _ = pearsonr(a, b)
        rk, _ = kendalltau(a, b)
        rs, _ = spearmanr(a, b)
        rows.append(f"{label:<22} {rp:>10.3f} {rk:>10.3f} {rs:>11.3f} {len(pairs):>4}")
        latex_rows.append((label, rp, rk, rs))

    rows += ["", "LATEX:"]
    for label, rp, rk, rs in latex_rows:
        rows.append(f"w/ {label} & {rp:.3f} & {rk:.3f} & {rs:.3f} \\\\")
    out = "\n".join(rows)
    print(out)
    (RESULTS / "table1_overall_correlation.txt").write_text(out)


# ----------------------------------------------------------
# Table 4: model comparison
# ----------------------------------------------------------
def table4():
    rows = ["", "=" * 70,
            "TABLE 4: Video generation model comparison (PQSG, GPT-5.5 QA)",
            "=" * 70,
            "",
            f"{'Model':<12} {'Object':>8} {'Action':>8} {'Physics':>8} {'Overall':>8}",
            "-" * 50]
    qa = load_qa(QA_GPT55)
    by_model = defaultdict(list)
    for e in qa:
        by_model[e.get("model")].append(e)

    from pqsg.score import _is_valid_edge  # type: ignore

    table_vals = []
    for m in MODEL_ORDER:
        cat_totals = {"object": [0, 0], "action": [0, 0], "physics": [0, 0]}
        overall_totals = [0, 0]
        for e in by_model.get(m, []):
            edges = e.get("psg", {}).get("edges", [])
            valid = [ed for ed in edges if _is_valid_edge(ed.get("from", []), ed.get("to", ""))]
            parents = defaultdict(list)
            for ed in valid:
                for fn in ed["from"]:
                    parents[ed["to"]].append(fn)
            correct = {nid: nd.get("is_correct", False)
                       for cat_key in ("object_existence", "action_verification", "physics")
                       for nid, nd in e["answers"].get(cat_key, {}).items()}

            def is_correct_with_parents(nid, memo={}):
                if nid in memo: return memo[nid]
                if not correct.get(nid, False):
                    memo[nid] = False; return False
                for p in parents.get(nid, []):
                    if not is_correct_with_parents(p, memo):
                        memo[nid] = False; return False
                memo[nid] = True; return True

            # Per-question: count it correct only if it AND all its parents are correct.
            # Total = all questions in the category.
            for cat_label, cat_key in (("object", "object_existence"),
                                       ("action", "action_verification"),
                                       ("physics", "physics")):
                memo: dict = {}
                for nid in e["answers"].get(cat_key, {}):
                    cat_totals[cat_label][1] += 1
                    overall_totals[1] += 1
                    if is_correct_with_parents(nid, memo):
                        cat_totals[cat_label][0] += 1
                        overall_totals[0] += 1

        if overall_totals[1] == 0:
            continue
        o = cat_totals["object"][0] / cat_totals["object"][1] if cat_totals["object"][1] else 0
        a = cat_totals["action"][0] / cat_totals["action"][1] if cat_totals["action"][1] else 0
        p = cat_totals["physics"][0] / cat_totals["physics"][1] if cat_totals["physics"][1] else 0
        ov = overall_totals[0] / overall_totals[1]
        rows.append(f"{MODEL_LABELS[m]:<12} {o:>8.2f} {a:>8.2f} {p:>8.2f} {ov:>8.2f}")
        table_vals.append((MODEL_LABELS[m], o, a, p, ov))

    if table_vals:
        avg_o = sum(v[1] for v in table_vals) / len(table_vals)
        avg_a = sum(v[2] for v in table_vals) / len(table_vals)
        avg_p = sum(v[3] for v in table_vals) / len(table_vals)
        avg_v = sum(v[4] for v in table_vals) / len(table_vals)
        rows.append("-" * 50)
        rows.append(f"{'Average':<12} {avg_o:>8.2f} {avg_a:>8.2f} {avg_p:>8.2f} {avg_v:>8.2f}")
        rows += ["", "LATEX:"]
        for name, o, a, p, ov in table_vals:
            rows.append(f"{name} & {o:.2f} & {a:.2f} & {p:.2f} & {ov:.2f} \\\\")
        rows.append(f"\\midrule\nAverage & {avg_o:.2f} & {avg_a:.2f} & {avg_p:.2f} & {avg_v:.2f} \\\\")

    out = "\n".join(rows)
    print(out)
    (RESULTS / "table4_model_comparison.txt").write_text(out)


# Expected Table 1 values (computed from cached data, frozen on 2026-05-02).
# `--verify` asserts the recomputed values match these to within VERIFY_TOL.
EXPECTED_TABLE1 = {
    "Gemini-2.5-Flash": (0.417, 0.259, 0.354),
    "Gemini-2.5-Pro":   (0.467, 0.306, 0.406),
    "GPT-5":            (0.430, 0.263, 0.366),
    "GPT-5.4":          (0.429, 0.274, 0.369),
    "GPT-5.5":          (0.478, 0.336, 0.456),
}
VERIFY_TOL = 0.001  # tolerance for any single Pearson/Kendall/Spearman cell


def verify():
    """Recompute Table 1 from cached data and compare against frozen expected values.
    Exits non-zero if any cell drifts by more than VERIFY_TOL."""
    from scipy.stats import pearsonr, kendalltau, spearmanr
    human = load_human()
    print("Verifying Table 1 against frozen expected values...\n")
    print(f"{'QA Method':<22} {'P (got|exp)':>17} {'K (got|exp)':>17} {'S (got|exp)':>17}")
    print("-" * 76)
    drifted = []
    for label, path in [("Gemini-2.5-Flash", QA_GEMINI),
                        ("Gemini-2.5-Pro",   QA_GEMINI_PRO),
                        ("GPT-5",            QA_GPT5),
                        ("GPT-5.4",          QA_GPT54),
                        ("GPT-5.5",          QA_GPT55)]:
        if not path.exists():
            continue
        qa = load_qa(path)
        pairs = []
        for entry in qa:
            edges = entry.get("psg", {}).get("edges", [])
            score = tree_score(entry["answers"], edges)
            h = human[human["id"] == entry["id"]]
            if h.empty:
                continue
            ho = h.iloc[0]["overall"]
            if ho == ho:
                pairs.append((score, ho))
        a, b = zip(*pairs)
        rp, _ = pearsonr(a, b)
        rk, _ = kendalltau(a, b)
        rs, _ = spearmanr(a, b)
        ep, ek, es = EXPECTED_TABLE1[label]
        ok = max(abs(rp - ep), abs(rk - ek), abs(rs - es)) <= VERIFY_TOL
        flag = "  OK " if ok else " FAIL"
        print(f"{label:<22} {rp:.3f}|{ep:.3f}     {rk:.3f}|{ek:.3f}     {rs:.3f}|{es:.3f}  {flag}")
        if not ok:
            drifted.append((label, (rp, rk, rs), (ep, ek, es)))
    if drifted:
        print(f"\nFAIL: {len(drifted)} row(s) drifted by more than {VERIFY_TOL}:")
        for lbl, got, exp in drifted:
            print(f"  {lbl}: got={got} expected={exp}")
        sys.exit(1)
    print("\nOK: all rows within tolerance of expected values.")


def table11():
    """Additional ablations on QG choices (paper Table 11)."""
    from scipy.stats import pearsonr
    human = load_human()
    rows = ["", "=" * 70,
            "TABLE 11: Additional QG ablations (Pearson r, GPT-5.5 QA)",
            "=" * 70,
            "",
            f"{'Variant':<45} {'Pearson r':>10} {'N':>4}",
            "-" * 65]
    latex = []
    for label, path in [
        ("PQSG (Ours; arxiv prompt)",                QA_GPT55),
        ("W/ Ref. Video as input to QG",             QA_GPT55_REFVIDEO),
        ("W/ Diff. Physics & Action Prompts",        QA_GPT55_DIFFPROMPTS),
    ]:
        if not path.exists():
            rows.append(f"{label:<45} {'(no data)':>10}")
            continue
        qa = load_qa(path)
        pairs = []
        for entry in qa:
            if not entry.get("psg", {}).get("nodes"):
                continue
            edges = entry.get("psg", {}).get("edges", [])
            score = tree_score(entry["answers"], edges)
            h = human[human["id"] == entry["id"]]
            if h.empty:
                continue
            ho = h.iloc[0]["overall"]
            if ho == ho:
                pairs.append((score, ho))
        if len(pairs) < 5:
            continue
        a, b = zip(*pairs)
        r, _ = pearsonr(a, b)
        rows.append(f"{label:<45} {r:>+10.3f} {len(pairs):>4}")
        latex.append((label, r))
    rows += ["", "LATEX:"]
    for label, r in latex:
        rows.append(f"{label} & {r:.3f} \\\\")
    out = "\n".join(rows)
    print(out)
    (RESULTS / "table11_ablations.txt").write_text(out)


def main():
    if "--verify" in sys.argv:
        if not QA_GPT5.exists() or not QA_GEMINI.exists() or not QA_GEMINI_PRO.exists():
            print(f"ERROR: missing cached data under {DATA}/. See data/README.md.")
            sys.exit(1)
        verify()
        return
    if not QA_GPT5.exists() or not QA_GEMINI.exists():
        print(f"ERROR: missing cached data under {DATA}/. See data/README.md.")
        sys.exit(1)
    table1()
    table4()
    table11()
    print(f"\nResults saved to {RESULTS}/")


if __name__ == "__main__":
    main()
