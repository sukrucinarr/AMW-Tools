"""Near-duplicate filter: every new state against the 402 states of experiments 03 + 04 and against the other new states.

Measure: Jaccard similarity of character 5-gram sets of the normalised state (lower case, digits mapped to 0,
whitespace collapsed), so a copy with a changed name or number still scores high. Flag >= FLAG; the pairs are listed
in similarity_report.md for review. Standard library only.

usage: python3 similarity.py
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
FLAG = 0.45
N = 5


def norm(s):
    s = re.sub(r"\d", "0", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def shingles(s):
    s = norm(s)
    return {s[i:i + N] for i in range(max(1, len(s) - N + 1))}


def jac(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def read(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def main():
    old = read(EXP / "03-extended-set" / "decisions.jsonl") + read(EXP / "04-multi-domain" / "decisions.jsonl")
    new = read(HERE / "items.jsonl")
    so = [(o["id"], shingles(o["state"]), o["state"]) for o in old]
    sn = [(n["id"], shingles(n["state"]), n["state"]) for n in new]
    best_old, best_new, flagged = [], [], []
    for i, (nid, sh, st) in enumerate(sn):
        bo = max(((jac(sh, s2), oid, st2) for oid, s2, st2 in so), key=lambda t: t[0])
        best_old.append(bo[0])
        if bo[0] >= FLAG:
            flagged.append((bo[0], nid, bo[1], st, bo[2]))
        for j in range(i + 1, len(sn)):
            v = jac(sh, sn[j][1])
            if v >= FLAG:
                flagged.append((v, nid, sn[j][0], st, sn[j][2]))
        bn = max((jac(sh, sn[j][1]) for j in range(len(sn)) if j != i), default=0.0)
        best_new.append(bn)

    def q(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(p * len(xs)))]

    lines = ["# Near-duplicate check (experiment 09)", "",
             f"Character {N}-gram Jaccard on normalised states (lower case, digits -> 0). "
             f"{len(new)} new states vs {len(old)} existing (experiments 03 + 04) and vs each other. Flag >= {FLAG}.",
             "", "| comparison | median of per-item max | p95 | max |", "|---|---|---|---|",
             f"| new vs existing 402 | {q(best_old, .5):.3f} | {q(best_old, .95):.3f} | {max(best_old):.3f} |",
             f"| new vs other new | {q(best_new, .5):.3f} | {q(best_new, .95):.3f} | {max(best_new):.3f} |", "",
             f"Flagged pairs: {len(flagged)}", ""]
    for v, a, b, sa, sb in sorted(flagged, reverse=True):
        lines += [f"## {a} ~ {b}: {v:.3f}", "", f"- {a}: {sa}", f"- {b}: {sb}", ""]
    (HERE / "similarity_report.md").write_text("\n".join(lines))
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    main()
