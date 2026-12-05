#!/usr/bin/env python3
"""Render the figures of the web page into web/img/.

    python web/make_figures.py
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import kicad_splitplane as sp  # noqa: E402
import stress_board  # noqa: E402

IMG = os.path.join(HERE, "img")


def side_by_side(path, panels, size=(12, 4.8)):
    fig, axes = plt.subplots(1, len(panels), figsize=size)
    for ax, (result, title) in zip(axes, panels):
        sp.draw(result, ax, title)
        ax.legend(loc="upper right", fontsize=8, framealpha=0.9)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    print("wrote", os.path.relpath(path, ROOT))


def main():
    os.makedirs(IMG, exist_ok=True)
    demo = open(os.path.join(ROOT, "examples", "demo_board.kicad_pcb"), encoding="utf-8").read()
    nets = ["+5V", "+3V3", "+1V8"]
    side_by_side(os.path.join(IMG, "comparison.png"), [
        (sp.compute(demo, "In2.Cu", nets, plain=True), "Plain Voronoi: nets break into islands"),
        (sp.compute(demo, "In2.Cu", nets), "kicad-splitplane: one zone per net"),
    ])

    board = stress_board.board_text()
    side_by_side(os.path.join(IMG, "obstacles.png"), [
        (sp.compute(board, "In2.Cu", stress_board.NETS, smooth=False), "Raw grid outlines"),
        (sp.compute(board, "In2.Cu", stress_board.NETS), "Smoothed: 0°/45°/90° edges"),
    ])

    keepouts(demo, nets)
    open_problem()


def open_problem():
    """A board with mixed nets where the tool's best attempt cuts a via off, and
    nobody can tell whether a split exists (bench/splitbench.py: clustered,
    3 nets with 10 vias each, seed 17)."""
    sys.path.insert(0, os.path.join(ROOT, "bench"))
    import splitbench

    inst = splitbench.make("clustered", {"k": 3, "m": 10, "n_obs": 0}, 17)
    found = sp.compute(inst["text"], "In2.Cu", inst["nets"])
    path = os.path.join(IMG, "open-problem.png")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]                                         # the question: only the board and its vias
    ax.plot(*found.outline.exterior.xy, color="#222", lw=1.5)
    for i, net in enumerate(sorted(found.regions)):
        pts = [(x, y) for x, y, n in found.seeds if n == net]
        ax.plot(*zip(*pts), "o", color=sp.PALETTE[i], mec="#222", ms=5.5, label=net)
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.set_title("Three supplies, 30 vias: is there a split at 1 mm?")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.legend(loc="lower left", fontsize=8, framealpha=0.9)
    sp.draw(found, axes[1], "kicad-splitplane: one V3 via stays cut off")
    axes[1].legend(loc="lower left", fontsize=8, framealpha=0.9)
    for region in found.regions.values():                # mark the pieces that are cut off
        for piece in sorted(sp._parts(region), key=lambda q: -q.area)[1:]:
            c = piece.centroid
            axes[1].plot(c.x, c.y, "o", ms=30, mfc="none", mec="#d62728", mew=2.2, zorder=9)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    print("wrote", os.path.relpath(path, ROOT))
    print("\n".join(line for line in found.log if line.startswith("!")))


KEEPOUTS = """
	(zone (net 0) (net_name "") (layer "In2.Cu") (uuid "00000000-0000-0000-0000-0000000000a1")
		(name "keepout") (keepout (tracks allowed) (vias allowed) (pads allowed) (copperpour not_allowed) (footprints allowed))
		(polygon (pts (xy 100 88) (xy 123 88) (xy 123 91) (xy 100 91))))
	(zone (net 0) (net_name "") (layer "In2.Cu") (uuid "00000000-0000-0000-0000-0000000000a2")
		(name "antenna") (keepout (tracks not_allowed) (vias not_allowed) (pads allowed) (copperpour not_allowed) (footprints allowed))
		(polygon (pts (xy 163 60) (xy 180 60) (xy 180 80) (xy 163 80))))
"""


def keepouts(demo, nets):
    """The demo board with two keepout areas, planned without and with --keepouts."""
    end = demo.rstrip().rfind(")")
    board = demo[:end] + KEEPOUTS + ")\n"
    without = sp.compute(board, "In2.Cu", nets)
    without.keepouts = sp.keepout_areas(sp.parse_sexpr(board), "In2.Cu")  # only drawn
    side_by_side(os.path.join(IMG, "keepouts.png"), [
        (without, "Without --keepouts: zones run through them"),
        (sp.compute(board, "In2.Cu", nets, keepouts=True), "With --keepouts: zones go around them"),
    ])


if __name__ == "__main__":
    main()
