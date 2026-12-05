"""Post-hoc checks for audit 022 (not pre-registered). Is the random-basket null calibrated?

    python tools/supertake_posthoc.py RAW_DIR RESULTS_JSON OUT_JSON

Runs the same random-basket null as supertake_board.py for every take in P whose own tickers
all have prices (M = 2,000 each), and reports how the takes' p-values and z-scores are spread.
If takes were like random baskets, about 2.5% would fall in each 2.5% tail and the z-scores
would have a standard deviation near 1. Prices are read from RAW_DIR/prices/ (cache only).
"""
import glob, json, os, random, statistics, sys
sys.path.insert(0, os.path.dirname(__file__))
import supertake_board as b

MP = 2000


def main(raw, res_json, out_json):
    res = json.load(open(res_json, encoding="utf-8"))
    exit_day = res["exit_day"]
    takes = {}
    for p in glob.glob(os.path.join(raw, "pages", "*.html")):
        if os.path.getsize(p) == 0:
            continue
        d = b.parse_take(p)
        if d and d["ret"] is not None and d["since"]:
            takes[os.path.basename(p)[:-5]] = d
    cache = os.path.join(raw, "prices")
    px = {f[:-5]: b.yahoo(f[:-5], cache) for f in os.listdir(cache)}
    px = {k: v for k, v in px.items() if v}
    days = sorted(d for d in px["SPY"] if d < res["t0_date_et"])
    entry = lambda s: next((d for d in days if d >= s), None)
    held = sorted({s for v in takes.values() for bk in v["baskets"] for s in bk["tickers"]})
    pools = {}
    rng = random.Random(2201)
    rows = []
    for k, v in sorted(takes.items()):
        a = entry(v["since"])
        if a is None or not v["baskets"]:
            continue
        if a not in pools:
            pools[a] = {s: px[s][exit_day] / px[s][a] - 1 for s in held
                        if s in px and s != "SPY" and a in px[s] and exit_day in px[s]}
        U = pools[a]
        if any(s not in U for bk in v["baskets"] for s in bk["tickers"]):
            continue
        shape = [len(bk["tickers"]) for bk in v["baskets"]]
        ws = [bk["w"] / 100 for bk in v["baskets"]]
        pool = list(U.values())
        null = []
        for _ in range(MP):
            dr = rng.sample(pool, sum(shape)); tot, j = 0.0, 0
            for n, w in zip(shape, ws):
                tot += w * sum(dr[j:j + n]) / n; j += n
            null.append(tot * 100)
        mu, sd = statistics.fmean(null), statistics.pstdev(null)
        rows.append({"id": k, "ret": v["ret"], "p_upper": (sum(x >= v["ret"] for x in null) + 1) / (MP + 1),
                     "z": (v["ret"] - mu) / sd if sd else None, "n_tickers": sum(shape), "cash": v["cash"]})
    z = [r["z"] for r in rows if r["z"] is not None]
    n = len(rows)
    top = {t["id"]: t for t in res["Q2"] if t.get("id")}
    zsd = statistics.pstdev(z)
    out = {"M_per_take": MP, "n_takes": n,
           "share_p_upper_le_0.025": sum(r["p_upper"] <= 0.025 for r in rows) / n,
           "share_p_upper_ge_0.975": sum(r["p_upper"] >= 0.975 for r in rows) / n,
           "z_mean": statistics.fmean(z), "z_sd": zsd, "z_median": statistics.median(z),
           "z_quantiles": {q: sorted(z)[int(q * (len(z) - 1))] for q in (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)},
           "top5": [{"id": r["id"], "ret": r["ret"], "z": r["z"], "z_rescaled": r["z"] / zsd,
                     "rank_of_z": 1 + sum(x > r["z"] for x in z)} for r in rows if r["id"] in top]}
    json.dump(out, open(out_json, "w", encoding="utf-8"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
