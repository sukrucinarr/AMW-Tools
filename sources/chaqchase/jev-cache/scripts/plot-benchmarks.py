"""Render the README benchmark figures from the committed run.

All four figures share one layout grammar and one dark palette.
Requires matplotlib==3.10.8.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch, Patch

ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "bench/results/workloads.json").read_text())
OUT = ROOT / "docs/benchmarks"
OUT.mkdir(parents=True, exist_ok=True)

PROFILES = [
    ("exact-heavy", "Exact-heavy"),
    ("paraphrases", "Paraphrases"),
    ("long-answers", "Long answers"),
    ("unique", "Unique requests"),
    ("freshness-and-isolation", "Freshness & isolation"),
]
STRATEGIES = ["exact-only", "embedding-only", "jev-verified"]
STRATEGY_LABELS = {
    "exact-only": "Exact only",
    "embedding-only": "Embedding only",
    "jev-verified": "JevCache",
}

# Categorical slots 1-3 and the diverging red pole, stepped for the dark surface.
# Validated with the dataviz palette validator against #1a1a19:
# worst adjacent CVD dE 9.4, worst adjacent normal-vision dE 26.5, all >= 3:1.
THEMES = {
    "dark": {
        "surface": "#1a1a19",
        "ink": "#ffffff",
        "ink_secondary": "#c3c2b7",
        "muted": "#898781",
        "grid": "#2c2c2a",
        "axis": "#383835",
        "negative_wash": "#212120",
        "series": ["#3987e5", "#d95926", "#199e70"],
        "correct": "#3987e5",
        "incorrect": "#d03b3b",
        "avoided": "#199e70",
        "embedding": "#3987e5",
        "verifier": "#d95926",
        "on_fill": "#ffffff",
    },
}

# One layout grammar, shared by all figures.
WIDTH = 12.0
LEFT, RIGHT = 0.185, 0.965
TITLE_X = 0.042
TITLE_SIZE, SUBTITLE_SIZE, NOTE_SIZE, LABEL_SIZE = 19, 11.5, 9.5, 10.5


def value(profile, strategy):
    return next(
        r["netSavingsPercent"]
        for r in REPORT["results"]
        if r["profile"] == profile and r["strategy"] == strategy
    )


def apply_theme(t):
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "text.color": t["ink"],
        "axes.labelcolor": t["ink_secondary"],
        "xtick.color": t["muted"],
        "ytick.color": t["ink"],
        "axes.edgecolor": t["axis"],
        "figure.facecolor": t["surface"],
        "axes.facecolor": t["surface"],
        "savefig.facecolor": t["surface"],
        "svg.hashsalt": "jev-cache-benchmark",
    })


def rounded(ax, patches, radius_px=3):
    """Swap plain bar rectangles for ones with rounded data-ends.

    Corner radius is specified in points and converted per axis so the corners
    stay circular regardless of the data ranges.
    """
    fig = ax.figure
    bbox = ax.get_window_extent()
    xlo, xhi = ax.get_xlim()
    ylo, yhi = ax.get_ylim()
    px = radius_px * fig.dpi / 72
    rx = abs(xhi - xlo) * px / bbox.width
    ry = abs(yhi - ylo) * px / bbox.height

    for patch in patches:
        x, y = patch.get_xy()
        w, h = patch.get_width(), patch.get_height()
        if w == 0:
            continue
        color = patch.get_facecolor()
        patch.remove()
        # Degenerate bars (shorter than the radius) fall back to square ends.
        r = min(rx, abs(w) / 2)
        box = FancyBboxPatch(
            (min(x, x + w) + r, y + r * ry / rx),
            abs(w) - 2 * r,
            h - 2 * r * ry / rx,
            boxstyle=f"round,pad={r},rounding_size={r}",
            mutation_aspect=ry / rx,
            linewidth=0,
            facecolor=color,
            clip_on=False,
        )
        ax.add_patch(box)


def frame(ax, t):
    ax.grid(axis="x", color=t["grid"], linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ["top", "right", "left", "bottom"]:
        ax.spines[side].set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=LABEL_SIZE)
    ax.tick_params(axis="x", length=0, labelsize=10)


def heading(fig, t, title, subtitle, y_title, y_subtitle):
    fig.text(TITLE_X, y_title, title, fontsize=TITLE_SIZE, weight="bold", color=t["ink"])
    fig.text(TITLE_X, y_subtitle, subtitle, fontsize=SUBTITLE_SIZE, color=t["ink_secondary"])


def notes(fig, t, lines, y, step=0.042):
    for index, line in enumerate(lines):
        fig.text(TITLE_X, y - index * step, line, fontsize=NOTE_SIZE, color=t["muted"])


def save(fig, name):
    fig.savefig(OUT / f"{name}.png", dpi=200, facecolor=fig.get_facecolor())
    fig.savefig(OUT / f"{name}.svg", facecolor=fig.get_facecolor(), metadata={"Date": None})
    svg = OUT / f"{name}.svg"
    svg.write_text("\n".join(line.rstrip() for line in svg.read_text().splitlines()) + "\n")
    plt.close(fig)


def net_savings(name="net-token-savings", title="Net token savings after provider overhead", subtitle="24 synthetic requests per workload · provider overhead included · experimental threshold 0.5"):
    t = THEMES["dark"]
    apply_theme(t)
    fig, ax = plt.subplots(figsize=(WIDTH, 7.6))
    fig.subplots_adjust(left=LEFT, right=RIGHT, top=0.815, bottom=0.175)
    heading(
        fig, t,
        title,
        subtitle,
        0.945, 0.892,
    )

    minimum = min(value(profile, strategy) for profile, _ in PROFILES for strategy in STRATEGIES)
    xmin = -430 if minimum < -150 else -130 if minimum < -50 else -25
    ax.set_xlim(xmin, 132)
    ax.set_ylim(len(PROFILES) - 0.5, -0.5)
    # The negative half is the "cache cost more than it saved" region.
    ax.axvspan(xmin, 0, color=t["negative_wash"], zorder=0)

    for index, strategy in enumerate(STRATEGIES):
        values = [value(profile, strategy) for profile, _ in PROFILES]
        y = np.arange(len(PROFILES)) + (index - 1) * 0.235
        bars = ax.barh(
            y, values, height=0.185, color=t["series"][index],
            label=STRATEGY_LABELS[strategy], zorder=3,
        )
        rounded(ax, bars.patches)
        for ypos, v in zip(y, values):
            # A zero bar has no width, so mark the baseline in the series colour;
            # otherwise the reader cannot tell which strategy the 0% belongs to.
            if not v:
                ax.plot(
                    [0, 0], [ypos - 0.0925, ypos + 0.0925],
                    color=t["series"][index], linewidth=3.2,
                    solid_capstyle="round", zorder=3,
                )
            ax.text(
                v + (7 if v >= 0 else -7), ypos,
                f"{v:+.1f}%".replace("-", "−") if v else "0%",
                va="center", ha="left" if v >= 0 else "right",
                fontsize=9.5, color=t["ink_secondary"], zorder=4,
            )

    ax.set_yticks(np.arange(len(PROFILES)), [label for _, label in PROFILES])
    ax.axvline(0, color=t["axis"], linewidth=1.2, zorder=2)
    ticks = [-400, -300, -200, -100, 0, 100] if xmin < -150 else [-100, -50, 0, 50, 100] if xmin < -50 else [0, 25, 50, 75, 100]
    ax.set_xticks(ticks, [f"{v:+}%".replace("-", "−") if v else "0%" for v in ticks])
    ax.set_xlabel(
        "Net tokens avoided / no-cache upstream token estimate",
        fontsize=10.5, color=t["ink_secondary"], labelpad=10,
    )
    frame(ax, t)
    ax.legend(
        loc="lower left", bbox_to_anchor=(0, 1.02), ncol=3, frameon=False,
        handlelength=0.9, handleheight=0.9, borderpad=0, columnspacing=1.6,
        fontsize=10.5, labelcolor=t["ink_secondary"],
    )
    notes(fig, t, [
        "No-cache baseline = 0%. Shaded region: provider overhead exceeded the tokens avoided.",
        "Gross reuse includes incorrect hits — read with the quality chart. "
        "Token totals across models are not dollar savings.",
    ], 0.075)
    save(fig, name)


def reuse_quality():
    t = THEMES["dark"]
    apply_theme(t)
    fig, ax = plt.subplots(figsize=(WIDTH, 5.2))
    fig.subplots_adjust(left=LEFT, right=RIGHT, top=0.745, bottom=0.265)
    heading(
        fig, t,
        "Calls avoided — and whether reuse was correct",
        "120 requests per strategy across five workloads · authored response-applicability labels",
        0.935, 0.862,
    )

    ax.set_xlim(0, 120)
    ax.set_ylim(len(STRATEGIES) - 0.5, -0.5)

    for index, strategy in enumerate(STRATEGIES):
        rows = [r for r in REPORT["results"] if r["strategy"] == strategy]
        wrong = sum(r["falseHits"] for r in rows)
        correct = sum(r["hits"] - r["falseHits"] for r in rows)
        # 0.7 data-unit gap keeps the two segments from fusing into one bar.
        bars = ax.barh(
            index, correct, height=0.3, color=t["correct"], zorder=3,
            label="Correct reuse" if index == 0 else None,
        )
        rounded(ax, bars.patches)
        if wrong:
            bars = ax.barh(
                index, wrong - 0.7, left=correct + 0.7, height=0.3, color=t["incorrect"],
                zorder=3, label="Incorrect reuse" if index == 0 else None,
            )
            rounded(ax, bars.patches)
        elif index == 0:
            ax.barh(index, 0, left=0, height=0.3, color=t["incorrect"], label="Incorrect reuse")

        ax.text(
            correct / 2, index, str(correct), ha="center", va="center",
            color=t["on_fill"], weight="bold", fontsize=10.5, zorder=4,
        )
        if wrong:
            ax.text(
                correct + 0.7 + (wrong - 0.7) / 2, index, str(wrong), ha="center", va="center",
                color=t["on_fill"], weight="bold", fontsize=10.5, zorder=4,
            )
        ax.text(
            correct + wrong + 3, index,
            f"{correct + wrong} of 120 served · {wrong} incorrect",
            va="center", fontsize=9.5, color=t["ink_secondary"], zorder=4,
        )

    ax.set_yticks(range(len(STRATEGIES)), [STRATEGY_LABELS[s] for s in STRATEGIES])
    ax.set_xticks([0, 20, 40, 60, 80, 100, 120])
    ax.set_xlabel(
        "Requests served from cache", fontsize=10.5, color=t["ink_secondary"], labelpad=10,
    )
    frame(ax, t)
    ax.legend(
        loc="lower left", bbox_to_anchor=(0, 1.035), ncol=2, frameon=False,
        handlelength=0.9, handleheight=0.9, borderpad=0, columnspacing=1.6,
        fontsize=10.5, labelcolor=t["ink_secondary"],
    )
    notes(fig, t, [
        f"Experimental threshold: {REPORT['threshold']}. Jev recorded {sum(r['semanticHits'] for r in REPORT['results'] if r['strategy'] == 'jev-verified')} semantic hits; short answers use exact caching.",
        "Zero incorrect hits in a small synthetic sample does not establish production accuracy.",
    ], 0.105, step=0.058)
    save(fig, "reuse-quality")


def token_budget():
    """Why a strategy lands where it does: avoided tokens against what it spent."""
    t = THEMES["dark"]
    apply_theme(t)
    fig, ax = plt.subplots(figsize=(WIDTH, 5.4))
    fig.subplots_adjust(left=LEFT, right=RIGHT, top=0.745, bottom=0.265)
    heading(
        fig, t,
        "Where the tokens go",
        "All five workloads combined · tokens avoided by reuse against tokens spent to decide",
        0.935, 0.862,
    )

    totals = []
    for strategy in STRATEGIES:
        rows = [r for r in REPORT["results"] if r["strategy"] == strategy]
        total = lambda key: sum(r.get(key) or 0 for r in rows)  # noqa: E731
        totals.append({
            "avoided": total("grossAvoidedTokens"),
            "embedding": total("embeddingTokens"),
            "verifier": total("jevInputTokens") + total("jevOutputTokens"),
            "net": total("netAvoidedTokens"),
        })

    span = max(max(v["avoided"], v["embedding"] + v["verifier"]) for v in totals)
    ax.set_xlim(-span * 1.18, span * 1.18)
    ax.set_ylim(len(STRATEGIES) - 0.5, -0.5)

    for index, row in enumerate(totals):
        bars = ax.barh(index, row["avoided"], height=0.3, color=t["avoided"], zorder=3)
        rounded(ax, bars.patches)
        left = 0
        for key in ["embedding", "verifier"]:
            if not row[key]:
                continue
            bars = ax.barh(index, -row[key], left=left, height=0.3, color=t[key], zorder=3)
            rounded(ax, bars.patches)
            left -= row[key]
        ax.text(
            row["avoided"] + span * 0.02, index, f"{row['avoided']:,}",
            va="center", ha="left", fontsize=9.5, color=t["ink_secondary"], zorder=4,
        )
        if left:
            ax.text(
                left - span * 0.02, index, f"{-left:,}",
                va="center", ha="right", fontsize=9.5, color=t["ink_secondary"], zorder=4,
            )
        ax.text(
            0, index + 0.25, f"net {row['net']:+,}".replace("-", "−"),
            va="top", ha="center", fontsize=9.5, weight="bold",
            color=t["ink"], zorder=4,
        )

    ax.set_yticks(range(len(STRATEGIES)), [STRATEGY_LABELS[s] for s in STRATEGIES])
    ax.axvline(0, color=t["axis"], linewidth=1.2, zorder=2)
    step = 20000 if span > 60000 else 10000
    ticks = list(range(-int(span // step) * step, int(span // step) * step + 1, step))
    ax.set_xticks(ticks, [f"{abs(v) // 1000}k" if v else "0" for v in ticks])
    ax.set_xlabel(
        "← spent to decide      tokens      avoided by reuse →",
        fontsize=10.5, color=t["ink_secondary"], labelpad=10,
    )
    frame(ax, t)
    # Built by hand: exact-only has no spend, so no bar can carry those labels.
    ax.legend(
        handles=[
            Patch(facecolor=t["avoided"], label="Tokens avoided"),
            Patch(facecolor=t["embedding"], label="Embedding spend"),
            Patch(facecolor=t["verifier"], label="Verifier spend"),
        ],
        loc="lower left", bbox_to_anchor=(0, 1.035), ncol=3, frameon=False,
        handlelength=0.9, handleheight=0.9, borderpad=0, columnspacing=1.6,
        fontsize=10.5, labelcolor=t["ink_secondary"],
    )
    notes(fig, t, [
        "Exact-only spends nothing: an exact key hit never calls the embedding or verifier model.",
        "Experimental threshold 0.5 with opt-in cost controls. Synthetic workloads do not predict production savings.",
    ], 0.105, step=0.058)
    save(fig, "token-budget")



def total_tokens():
    t = THEMES["dark"]
    apply_theme(t)
    scenarios = [
        ("No cache", REPORT, "no-cache"),
        ("Exact only", REPORT, "exact-only"),
        ("Embedding only", REPORT, "embedding-only"),
        ("JevCache", REPORT, "jev-verified"),
    ]
    fig, ax = plt.subplots(figsize=(WIDTH, 6.0))
    fig.subplots_adjust(left=.23, right=.96, top=.75, bottom=.24)
    heading(fig, t, "Total tokens, including verification", "Same 120 requests · upstream estimates + measured embedding and Jev usage", .935, .86)
    colors = [t["muted"], t["series"][0], t["series"][1], t["series"][2]]
    for i, (label, report, strategy) in enumerate(scenarios):
        rows = [r for r in report["results"] if r["strategy"] == strategy]
        if any(r["netAvoidedTokens"] is None for r in rows):
            raise ValueError("Unknown overhead: cannot render total-token comparison")
        baseline = sum(r["baselineInput"] + r["baselineOutput"] for r in rows)
        remaining = baseline - sum(r["netAvoidedTokens"] for r in rows)
        ax.barh(i, remaining, height=.45, color=colors[i], zorder=3)
        ax.text(remaining + 800, i, f"{remaining:,}", va="center", color=t["ink_secondary"])
    ax.set_xlim(0, 70000)
    ax.set_yticks(range(len(scenarios)), [s[0] for s in scenarios])
    ax.invert_yaxis()
    ax.set_xlabel("Total tokens used · lower is better")
    frame(ax, t)
    jev = next(row for row in REPORT["aggregates"] if row["strategy"] == "jev-verified")
    notes(fig, t, [f"JevCache: {jev['netSavingsPercent']:.1f}% fewer total tokens than no cache · experimental threshold {REPORT['threshold']}.",
                   "Synthetic development workloads. Embedding-only totals include 18 incorrect hits; see reuse quality."], .11, step=.055)
    save(fig, "total-token-comparison")

net_savings()
reuse_quality()
token_budget()
total_tokens()
print(f"wrote four PNG and four SVG figures to {OUT}")
