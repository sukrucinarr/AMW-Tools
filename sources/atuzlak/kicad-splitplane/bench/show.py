#!/usr/bin/env python3
"""Draw one benchmark board: the planted split (if there is one) next to what
kicad-splitplane computes, with the spots the check complains about. Where the
second attempt (width first) was the better one, the first attempt is shown too.

    python bench/show.py out.png planted 6 --pitch 2.5 --style maze --density 0.5 --k 3
    python bench/show.py out.png walled 3 --pitch 3 --style maze --density 0.2 --k 6 --walls 0.5
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.ops import unary_union

import kicad_splitplane as sp
import splitbench as b


def necks(result, min_neck):
    """Where the copper of a net is thinner than min_neck: what opening by
    min_neck / 2 removes between the pieces it leaves."""
    spots = []
    for net, r in result.regions.items():
        copper = unary_union(sp.simulate_fill(r, net, result.holes, result.params["gap"] / 2,
                                              seeds=result.seeds))
        if copper.is_empty:
            continue
        opened = copper.buffer(-min_neck / 2).buffer(min_neck / 2)
        if len(sp._parts(opened)) > len(sp._parts(copper)):
            thin = copper.difference(opened.buffer(0.01))
            spots += [p for p in sp._parts(thin) if sum(p.distance(q) < 0.05 for q in sp._parts(opened)) >= 2]
    return spots


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("family", choices=list(b.PARAMS))
    ap.add_argument("seed", type=int)
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--pitch", type=float, default=3.0)
    ap.add_argument("--style", default="maze")
    ap.add_argument("--density", type=float, default=0.5)
    ap.add_argument("--walls", type=float, default=0.5)
    ap.add_argument("--m", type=int, default=6)
    ap.add_argument("--n_obs", type=int, default=0)
    ap.add_argument("--res", type=float, default=0.5)
    a = ap.parse_args()
    params = {p: getattr(a, p) for p in b.PARAMS[a.family]}
    inst = b.make(a.family, params, a.seed)
    result = sp.compute(inst["text"], b.LAYER, inst["nets"], res=a.res)
    panels = [("kicad-splitplane: " + ("solved" if result.ok else "not solved"), result)]
    if any("width first" in line for line in result.log):       # also what the first attempt gave
        first = sp.compute(inst["text"], b.LAYER, inst["nets"], res=a.res, retry=False)
        panels = [("halfway borders: " + ("solved" if first.ok else "not solved"), first),
                  ("width first: " + ("solved" if result.ok else "not solved"), result)]
    if inst["planted"]:
        planted = sp.Result(None, inst["planted"], result.seeds, result.outline, b.LAYER, True, [],
                            result.holes, result.params)
        panels.insert(0, ("a valid split (planted)", planted))
    fig, axes = plt.subplots(1, len(panels), figsize=(7.5 * len(panels), 5.6), squeeze=False)
    for ax, (title, r) in zip(axes[0], panels):
        sp.draw(r, ax, title)
        for p in necks(r, b.MIN_NECK):
            c = p.centroid
            ax.plot(c.x, c.y, "o", ms=22, mfc="none", mec="red", mew=2, zorder=9)
        ax.get_legend().remove()
    fig.tight_layout()
    fig.savefig(a.out, dpi=110)
    print("\n".join(result.log))


if __name__ == "__main__":
    main()
