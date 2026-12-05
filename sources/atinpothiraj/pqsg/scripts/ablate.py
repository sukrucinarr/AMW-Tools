#!/usr/bin/env python3
"""Ablation grid for PQSG scoring choices.

Reproduces Table 1 (overall correlation) under a grid of (edge filter, scoring
formula, human target) choices so you can see exactly what each design
decision buys you. Useful for spot-checking that your reproduction matches
the paper.

  python scripts/ablate.py
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from scipy.stats import kendalltau, pearsonr, spearmanr

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
sys.path.insert(0, str(ROOT))


def _node_category(nid):
    return nid[0] if nid else "?"


EDGE_VARIANTS = {
    "strict_paper":   {("O", "A"), ("A", "P")},
    "forward_full":   {("O", "A"), ("O", "P"), ("A", "A"), ("A", "P"), ("P", "P")},
    "all_edges":      {("O", "A"), ("O", "P"), ("A", "A"), ("A", "O"), ("A", "P"),
                       ("P", "O"), ("P", "A"), ("P", "P"), ("O", "O")},
}


def make_validator(allowed):
    def v(fr, to):
        tc = _node_category(to)
        return all((_node_category(fn), tc) in allowed for fn in fr)
    return v


def tree_propagate(answers, edges, validator):
    valid = [e for e in edges if validator(e.get("from", []), e.get("to", ""))]
    children = defaultdict(list)
    for e in valid:
        for fn in e["from"]:
            children[fn].append(e["to"])
    yesno = {}
    for cat, qs in answers.items():
        for qid, qd in qs.items():
            yesno[qid] = (qd.get("final_answer") == "yes", cat)
    nos = {q for q, (y, _) in yesno.items() if not y}
    propagated = set(nos)
    stack = list(nos)
    while stack:
        n = stack.pop()
        for ch in children.get(n, []):
            if ch not in propagated:
                propagated.add(ch)
                stack.append(ch)
    return yesno, propagated


def score_uniform(answers, edges, validator):
    yesno, prop = tree_propagate(answers, edges, validator)
    total = len(yesno)
    return (total - len(prop)) / total if total else 0


def score_simple_yes_ratio(answers, edges, validator):
    """No tree propagation - just count yes."""
    yes = total = 0
    for cat, qs in answers.items():
        for _, qd in qs.items():
            total += 1
            if qd.get("final_answer") == "yes":
                yes += 1
    return yes / total if total else 0


def score_phys_only(answers, edges, validator):
    yesno, prop = tree_propagate(answers, edges, validator)
    yes = total = 0
    for qid, (y, c) in yesno.items():
        if c == "physics":
            total += 1
            if y and qid not in prop:
                yes += 1
    return yes / total if total else 0


def main():
    human = pd.read_csv(DATA / "human_likert_scores.csv")
    human["overall_avg"] = human[["object_avg", "action_avg", "physics_avg"]].mean(axis=1)

    qa_files = {
        "Gemini-2.5-Flash": DATA / "cached_qa_gemini.json",
        "Gemini-2.5-Pro":   DATA / "cached_qa_gemini_pro.json",
        "GPT-5":            DATA / "cached_qa_gpt5.json",
        "GPT-5.4":          DATA / "cached_qa_gpt54.json",
        "GPT-5.5":          DATA / "cached_qa_gpt55.json",
    }
    paper = {  # Table 1 PQSG row, latest paper version
        "Gemini-2.5-Flash": (0.395, 0.291, 0.380),
        "Gemini-2.5-Pro":   (0.395, 0.291, 0.380),  # paper baseline (Flash); Pro is bonus
        "GPT-5":            (0.435, 0.265, 0.375),
        "GPT-5.4":          (0.435, 0.265, 0.375),  # paper baseline (GPT-5); 5.4 is bonus
        "GPT-5.5":          (0.435, 0.265, 0.375),  # paper baseline (GPT-5); 5.5 is bonus
    }

    print(f"{'QA Method':<18} {'edges':<14} {'scoring':<22} {'human':<14}  "
          f"{'P':>7} {'K':>7} {'S':>7}   vs paper")
    print("-" * 110)

    for qa_label, path in qa_files.items():
        if not path.exists():
            continue
        qa = [e for e in json.load(open(path)) if e and e.get("answers")]
        for edge_label, allowed in EDGE_VARIANTS.items():
            v = make_validator(allowed)
            for s_label, s_fn in [
                ("tree-uniform-yesratio", score_uniform),
                ("simple-yes-ratio",      score_simple_yes_ratio),
                ("physics-only",          score_phys_only),
            ]:
                for h_label, h_col in [("avg(O,A,P)", "overall_avg"),
                                       ("personal_judge", "personal_judgement_avg")]:
                    pairs = []
                    for ent in qa:
                        s = s_fn(ent["answers"], ent["psg"]["edges"], v)
                        h = human[human["id"] == ent["id"]]
                        if h.empty:
                            continue
                        hv = h.iloc[0][h_col]
                        if hv != hv:
                            continue
                        pairs.append((s, hv))
                    if len(pairs) < 5:
                        continue
                    a, b = zip(*pairs)
                    rp, _ = pearsonr(a, b)
                    rk, _ = kendalltau(a, b)
                    rs, _ = spearmanr(a, b)
                    pp, pk, ps = paper[qa_label]
                    delta = f"P{rp-pp:+.3f} K{rk-pk:+.3f} S{rs-ps:+.3f}"
                    print(f"{qa_label:<18} {edge_label:<14} {s_label:<22} {h_label:<14}  "
                          f"{rp:>+7.3f} {rk:>+7.3f} {rs:>+7.3f}   {delta}")
        print()


if __name__ == "__main__":
    main()
