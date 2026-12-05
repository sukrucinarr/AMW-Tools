"""Score the pre-registered Alpha Bazaar luck-meter test
(docs/data/alphabazaar/LUCK_METER_PREREG.md) from a fetch made by tools/alphabazaar_fetch.py.

    python tools/alphabazaar_luck.py RAW_DIR OUT_JSON

Standard library only.
"""
import glob, itertools, json, math, os, re, statistics, sys

ALPHA = 0.02275


def binom_range(n, p=0.05, mass=0.95):
    """Central range [lo, hi] of Binomial(n, p) holding at least `mass`."""
    pmf = [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]
    lo, acc = 0, 0.0
    while acc + pmf[lo] <= (1 - mass) / 2:
        acc += pmf[lo]; lo += 1
    hi, acc = n, 0.0
    while acc + pmf[hi] <= (1 - mass) / 2:
        acc += pmf[hi]; hi -= 1
    return lo, hi


def mc_p(percentile, sims=1000):
    """Monte Carlo p from the stated percentile (share of portfolios beaten, ties half)."""
    not_beaten = sims * (1 - percentile / 100.0)
    return (not_beaten + 1) / (sims + 1)


BASE_TAGS = re.compile(r"(_mxfp4|-mxfp4|:free|[-_]q\d(_k(_[sml])?)?|[-_]instruct|[-_]preview)", re.I)


def base_model(bot):
    """Base model of a League bot: its model id with serving tags removed, lower case."""
    m = (bot.get("model") or "").lower().split("/")[-1]
    prev = None
    while prev != m:
        prev, m = m, BASE_TAGS.sub("", m)
    return m.replace("_", "-").strip("-")


def main(raw, out):
    players = {}
    for fn in sorted(glob.glob(os.path.join(raw, "players", "*.json"))):
        d = json.load(open(fn, encoding="utf-8"))
        if d.get("username"):
            players[d["username"]] = d
    league = json.load(open(os.path.join(raw, "league_all.json"), encoding="utf-8"))
    bots = league["bots"]

    # ---- Q1: all-time luck results with a percentile
    scored = []
    for u, d in players.items():
        luck = (d.get("luck") or {}).get("all") or {}
        if luck.get("percentile") is None:
            continue
        scored.append({"username": u, "kind": d.get("kind"), "benchmark_kind": d.get("benchmark_kind"),
                       "closed_signals": luck.get("closed_signals"), "percentile": luck["percentile"],
                       "verdict": luck.get("verdict"), "verdict_label": luck.get("verdict_label"),
                       "p_mc": round(mc_p(luck["percentile"], luck.get("simulations") or 1000), 6)})
    N = len(scored)
    K = sum(1 for s in scored if s["percentile"] >= 95)
    lo, hi = binom_range(N) if N else (0, 0)
    bar_p = ALPHA / N if N else None
    q1 = {"N_scored": N, "K_ge_95": K, "expected": round(0.05 * N, 2), "null_95_range": [lo, hi],
          "bar_p_best_of_N": bar_p, "min_attainable_p": round(1 / 1001, 6),
          "n_clearing_best_of_N": sum(1 for s in scored if bar_p is not None and s["p_mc"] <= bar_p),
          "verdict_counts": {}, "players": sorted(scored, key=lambda s: -s["percentile"])}
    for s in scored:
        q1["verdict_counts"][s["verdict_label"]] = q1["verdict_counts"].get(s["verdict_label"], 0) + 1
    if N == 0:
        q1["read"] = "no player has an all-time luck result"
    elif K > hi:
        q1["read"] = "more than chance gives, on the meter's own null"
    elif K < lo:
        q1["read"] = "fewer than the null range"
    else:
        q1["read"] = "what chance alone gives for this many players"

    # Season window, descriptive
    season = []
    for u, d in players.items():
        luck = (d.get("luck") or {}).get("season") or {}
        if luck.get("percentile") is not None:
            season.append({"username": u, "percentile": luck["percentile"], "closed_signals": luck.get("closed_signals")})
    q1_season = {"N_scored": len(season), "K_ge_95": sum(1 for s in season if s["percentile"] >= 95), "players": season}

    # ---- Q2: League model bots, base model vs serving path
    models = [b for b in bots if b.get("kind") == "model"]
    rows = []
    for b in models:
        luck = b.get("luck") or {}
        rows.append({"username": b["username"], "model": b.get("model"), "model_name": b.get("model_name"),
                     "lab": b.get("lab"), "provider": b.get("provider"), "open_weights": b.get("open_weights"),
                     "base": base_model(b), "scored": b.get("scored"), "closed": b.get("closed"),
                     "avg_return": b.get("avg_return"), "luck_percentile": luck.get("percentile"),
                     "luck_closed": luck.get("closed_signals"), "luck_verdict": luck.get("verdict_label")})
    groups = {}
    for r in rows:
        groups.setdefault((r["lab"], r["base"]), []).append(r)
    path_groups = {f"{k[0]} / {k[1]}": v for k, v in groups.items() if len(v) >= 2}

    elig = [r for r in rows if (r["scored"] or 0) >= 10 and r["avg_return"] is not None]
    between = [abs(a["avg_return"] - b["avg_return"]) for a, b in itertools.combinations(elig, 2)
               if (a["lab"], a["base"]) != (b["lab"], b["base"])]
    between_median = statistics.median(between) if between else None
    within = []
    for name, g in path_groups.items():
        for a, b in itertools.combinations(g, 2):
            ok = all((x["scored"] or 0) >= 10 and x["avg_return"] is not None for x in (a, b))
            within.append({"group": name, "a": a["username"], "b": b["username"], "eligible": ok,
                           "abs_diff": round(abs(a["avg_return"] - b["avg_return"]), 2) if ok else None})
    elig_within = [w for w in within if w["eligible"]]
    if not elig_within:
        read2 = "cannot assess yet"
    elif any(w["abs_diff"] >= between_median for w in elig_within):
        read2 = ("at these sample sizes, two serving paths of one model differ as much as two different models "
                 "typically do; the League's row ranking cannot be read as a ranking of models")
    else:
        read2 = "the paths of one model sit closer together than different models do; this does not show they are the same"
    q2 = {"model_bots": len(rows), "eligible_ge_10_scored": len(elig), "between_model_pairs": len(between),
          "between_model_median_abs_diff": round(between_median, 2) if between_median is not None else None,
          "path_groups": path_groups, "within_pairs": within, "read": read2,
          "league_summary": league.get("summary"), "min_scored_for_rank": league.get("min_scored_for_rank"),
          "bots": rows}

    # Descriptive: declared models of arena agents
    agents = [d for d in players.values() if d.get("kind") == "agent"]
    desc = {"agents": len(agents), "agents_declaring_model": sum(1 for d in agents if d.get("model")),
            "agent_models": sorted({str(d.get("model")) for d in agents if d.get("model")})}

    res = {"source": "api.alphabazaar.ai", "raw_dir": raw, "league_generated_at": league.get("generated_at"),
           "players_fetched": len(players), "Q1_all_time": q1, "Q1_season_2026_11_snapshot": q1_season,
           "Q2_model_vs_path": q2, "descriptive": desc}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in q1.items() if k != "players"}, ensure_ascii=False))
    print("season:", q1_season["N_scored"], q1_season["K_ge_95"])
    print(json.dumps({k: v for k, v in q2.items() if k not in ("bots", "path_groups", "league_summary")}, ensure_ascii=False))
    for name, g in path_groups.items():
        print(" group", name, [(r["username"], r["model"], r["provider"], r["scored"], r["avg_return"]) for r in g])
    print(json.dumps(desc, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
