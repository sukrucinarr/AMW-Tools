#!/usr/bin/env python3
"""Reproduce all FinePhyEval tables from cached data (no API calls).

Computes, using pqsg.score (standard expanded-edge PQSG):
  Table 1 / Table 10  -- overall correlation vs human Likert, every QA backbone
  Table 4             -- video-generation model comparison
  Table 6             -- QA accuracy vs 30 human-annotated videos
  Table 11            -- QG ablations (ref-video, diff-prompts)

Writes per-table .txt files to results/.
"""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from scipy.stats import kendalltau, pearsonr, spearmanr

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
RESULTS.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
from pqsg.score import tree_score, category_scores, _is_valid_edge  # noqa: E402

QA = {
    "Gemini-2.5-Flash": DATA / "cached_qa_gemini.json",
    "Gemini-2.5-Pro":   DATA / "cached_qa_gemini_pro.json",
    "GPT-5":            DATA / "cached_qa_gpt5.json",
    "GPT-5.4":          DATA / "cached_qa_gpt54.json",
    "GPT-5.5":          DATA / "cached_qa_gpt55.json",
}
HUMAN_CSV = DATA / "human_likert_scores.csv"
HUMAN_QA = DATA / "human_qa_annotated_30.json"


def load_qa(p):
    if not p.exists():
        return None
    return [e for e in json.load(open(p)) if e and e.get("answers")]


def edges_of(e):
    return (e.get("psg") or {}).get("edges") or e.get("edges") or []


def load_human():
    rows = list(csv.DictReader(open(HUMAN_CSV)))
    h = {}
    for r in rows:
        i = int(r["id"])
        o, a, p = _f(r["object_avg"]), _f(r["action_avg"]), _f(r["physics_avg"])
        h[i] = {"object": o, "action": a, "physics": p,
                "overall": (o + a + p) / 3 if None not in (o, a, p) else None,
                "model": r["model"]}
    return h


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _pearson(xs, ys):
    pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None
             and x == x and y == y]
    a, b = zip(*pairs)
    return pearsonr(a, b)[0], kendalltau(a, b)[0], spearmanr(a, b)[0], len(pairs)


def write(name, lines):
    (RESULTS / name).write_text("\n".join(lines) + "\n")
    print(f"  -> results/{name}")


def table1_10(human):
    out = ["Table 1 / Table 10 -- PQSG vs human overall Likert (N=195)", "=" * 60,
           f"{'QA backbone':<20}{'Pearson':>9}{'Kendall':>9}{'Spearman':>9}"]
    latex = []
    for label, path in QA.items():
        qa = load_qa(path)
        if qa is None:
            continue
        xs = [tree_score(e["answers"], edges_of(e)) for e in qa]
        ys = [human.get(e["id"], {}).get("overall") for e in qa]
        p, k, s, n = _pearson(xs, ys)
        out.append(f"{label:<20}{p:>9.3f}{k:>9.3f}{s:>9.3f}")
        latex.append(f"PQSG w/ {label} & {p:.3f} & {k:.3f} & {s:.3f} \\\\")
    out += ["", "LaTeX:"] + latex
    write("table1_10_overall_correlation.txt", out)


def table4():
    out = ["Table 4 -- video generation model comparison (PQSG)", "=" * 60]
    name = {"sora": "Sora 2", "veo": "Veo 3", "wan": "Wan 2.1",
            "sora2": "Sora 2", "veo3": "Veo 3", "wan2.1": "Wan 2.1"}
    for label, path in QA.items():
        qa = load_qa(path)
        if qa is None:
            continue
        by = defaultdict(list)
        for e in qa:
            by[name.get(e.get("model"), e.get("model"))].append(e)
        out.append(f"\n--- {label} QA ---")
        out.append(f"{'Model':<10}{'Object':>8}{'Action':>8}{'Physics':>8}{'Overall':>8}")
        rows = []
        for m in ("Sora 2", "Veo 3", "Wan 2.1"):
            es = by.get(m, [])
            if not es:
                continue
            o = a = p = ov = 0.0
            for e in es:
                cs = category_scores(e["answers"], edges_of(e))
                o += cs["object"]; a += cs["action"]; p += cs["physics"]
                ov += tree_score(e["answers"], edges_of(e))
            k = len(es)
            rows.append((m, o / k, a / k, p / k, ov / k))
        if rows:
            avg = ("Average", *[sum(r[i] for r in rows) / len(rows) for i in range(1, 5)])
            rows.append(avg)
        for nm, o, a, p, ov in rows:
            out.append(f"{nm:<10}{o:>8.2f}{a:>8.2f}{p:>8.2f}{ov:>8.2f}")
        out.append("LaTeX:")
        for nm, o, a, p, ov in rows:
            out.append(f"{nm} & {o:.2f} & {a:.2f} & {p:.2f} & {ov:.2f} \\\\")
    write("table4_model_comparison.txt", out)


def table6():
    if not HUMAN_QA.exists():
        return
    gt = {e["id"]: e for e in json.load(open(HUMAN_QA)) if e and e.get("answers")}
    out = ["Table 6 -- QA accuracy on 30 human-annotated videos (%)", "=" * 60,
           f"{'QA backbone':<20}{'Object':>9}{'Action':>9}{'Physics':>9}"]
    latex = []
    for label, path in QA.items():
        qa = load_qa(path)
        if qa is None:
            continue
        m = {e["id"]: e for e in qa}
        stat = defaultdict(lambda: [0, 0])
        for vid, ge in gt.items():
            if vid not in m:
                continue
            for cat in ("object_existence", "action_verification", "physics"):
                for qid, qd in ge.get("answers", {}).get(cat, {}).items():
                    g = (qd.get("final_answer") or "").lower()
                    mq = m[vid].get("answers", {}).get(cat, {}).get(qid)
                    if g not in ("yes", "no") or not mq:
                        continue
                    ma = (mq.get("final_answer") or "").lower()
                    if ma not in ("yes", "no"):
                        continue
                    stat[cat][1] += 1
                    if g == ma:
                        stat[cat][0] += 1
        def pct(c):
            s = stat[c]
            return 100 * s[0] / s[1] if s[1] else 0.0
        po, pa, pp = pct("object_existence"), pct("action_verification"), pct("physics")
        out.append(f"{label:<20}{po:>9.1f}{pa:>9.1f}{pp:>9.1f}")
        latex.append(f"{label} & {po:.1f} & {pa:.1f} & {pp:.1f} \\\\")
    out += ["", "LaTeX:"] + latex
    write("table6_qa_accuracy.txt", out)


def table11(human):
    out = ["Table 11 -- QG ablations (Pearson r, GPT-5.5 QA)", "=" * 60]
    variants = [("PQSG (Ours)", DATA / "cached_qa_gpt55.json"),
                ("W/ Ref. Video as input to QG", DATA / "cached_qa_gpt55_refvideo.json"),
                ("W/ Diff. Physics & Action Prompts", DATA / "cached_qa_gpt55_diffprompts.json")]
    latex = []
    for label, path in variants:
        qa = load_qa(path)
        if qa is None:
            continue
        xs = [tree_score(e["answers"], edges_of(e)) for e in qa]
        ys = [human.get(e["id"], {}).get("overall") for e in qa]
        r = _pearson(xs, ys)[0]
        out.append(f"{label:<38}{r:.3f}")
        latex.append(f"{label} & {r:.3f} \\\\")
    out += ["", "LaTeX:"] + latex
    write("table11_qg_ablations.txt", out)


def main():
    human = load_human()
    print("Reproducing FinePhyEval tables -> results/")
    table1_10(human)
    table4()
    table6()
    table11(human)
    print("Done. (Table 10 = Table 1 across all backbones.)")


if __name__ == "__main__":
    main()
