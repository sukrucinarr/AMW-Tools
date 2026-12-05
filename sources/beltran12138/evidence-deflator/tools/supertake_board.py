"""Score the pre-registered Supertake audit (docs/data/supertake/PREREG.md) from a crawl
made by tools/supertake_fetch.py.

    python tools/supertake_board.py RAW_DIR OUT_JSON

Fetches daily prices from Yahoo Finance into RAW_DIR/prices/ (cached). Standard library only.
"""
import html, json, os, random, re, statistics, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

ALPHA = 0.02275
M = 200_000
SEED = 22
GATE = 5.0  # percentage points
UA = "evidence-deflator-audit/1.0 (+https://evidencedeflator.com/audits/)"
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
ET = timezone(timedelta(hours=-5))  # EST; all dates in the window are after the DST change on Nov 1 except Sep/Oct
RET = re.compile(r"^([+\-−])(\d+(?:\.\d+)?)%$")


def tokens(path):
    h = open(path, encoding="utf-8", errors="replace").read()
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S)
    t = re.sub(r"<[^>]+>", "\n", t)
    return [x.strip() for x in html.unescape(t).split("\n") if x.strip()]


def pct(tok):
    m = RET.match(tok)
    if not m:
        return None
    v = float(m.group(2))
    return -v if m.group(1) in "-−" else v


def parse_take(path):
    x = tokens(path)
    if not x or x[0] == "This take isn’t available.":
        return None
    d = {"title": x[0].replace(" · Supertake", ""), "mode": None, "ret": None, "since": None,
         "money_added": False, "copies": 0, "is_copy": "Copied from" in x[:6], "baskets": [], "cash": 0.0}
    if d["is_copy"]:  # the original's id: first take link after "Copied from" in the raw page
        h = open(path, encoding="utf-8", errors="replace").read()
        m = re.search(r"/t/([A-Za-z0-9_-]{11})", h[h.find("Copied from"):])
        d["copied_from"] = m.group(1) if m else None
    head = x[:40]
    if "Practice" in head:
        d["mode"] = "Practice"
    if "Real money" in head:
        d["mode"] = "Real money"
    for i, t in enumerate(head):
        if t in ("copies", "copy") and i > 0 and head[i - 1].isdigit():
            d["copies"] = int(head[i - 1])
        if t.startswith("since ") and i > 0 and pct(head[i - 1]) is not None:
            d["ret"] = pct(head[i - 1])
            s = t[6:]
            d["money_added"] = "after money added" in s
            mo, day = s.split("·")[0].split()[:2]
            d["since"] = f"2026-{MONTHS[mo]:02d}-{int(day):02d}"
    # baskets: tickers follow "·" or ","; a basket closes at "<int> %"
    try:
        start = next(i for i, t in enumerate(x) if t in ("What it owns", "What will be bought"))
    except StopIteration:
        return d
    cur = []
    i = start + 1
    while i < len(x) - 1:
        t = x[i]
        if t == "Cash" and i + 2 < len(x) and x[i + 2] == "%" and x[i + 1].isdigit():
            d["cash"] = float(x[i + 1])
            break
        if t.isdigit() and x[i + 1] == "%":
            if cur:
                d["baskets"].append({"w": float(t), "tickers": cur})
            cur = []
            i += 2
            continue
        if x[i - 1] in ("·", ",") and t not in ("·", ","):
            cur.append(t)
        if t.startswith("Supertake is not a registered"):
            break
        i += 1
    return d


def home_top(path):
    x = tokens(path)
    try:
        i = x.index("Top takes")
    except ValueError:
        return []
    out, j = [], i + 1
    while j + 4 < len(x) and len(out) < 5:
        if x[j].isdigit() and x[j + 2] == "@" and pct(x[j + 4]) is not None:
            out.append({"rank": int(x[j]), "title": x[j + 1], "ret": pct(x[j + 4])})  # handle x[j+3] not kept (PREREG)
            j += 5
        else:
            j += 1
    # ids: the board's <li> keys in the RSC payload, in board order
    ids = re.findall(r'\\"li\\",\\"([A-Za-z0-9_-]{11})\\"', open(path, encoding="utf-8").read())
    for t, k in zip(out, ids):
        t["link_id"] = k
    return out


def yahoo(sym, cache):
    path = os.path.join(cache, sym.replace("/", "_") + ".json")
    if not os.path.exists(path):
        p1 = int(datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp())
        p2 = int(datetime(2026, 12, 3, tzinfo=timezone.utc).timestamp())
        ysym = sym.replace(".", "-")
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ysym}?period1={p1}&period2={p2}"
               f"&interval=1d&includeAdjustedClose=true")
        body = b""
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    body = r.read()
                break
            except urllib.error.HTTPError as e:
                body = e.read()
                if e.code == 404:
                    break
                time.sleep(5 * (attempt + 1))
            except Exception:
                time.sleep(5 * (attempt + 1))
        open(path, "wb").write(body)
        time.sleep(0.6)
    try:
        r = json.load(open(path, encoding="utf-8"))["chart"]["result"][0]
    except Exception:
        return None
    ts = r.get("timestamp") or []
    adj = ((r["indicators"].get("adjclose") or [{}])[0].get("adjclose")) or []
    gmt = r["meta"].get("gmtoffset", -18000)
    out = {}
    for t, a in zip(ts, adj):
        if a:
            out[datetime.fromtimestamp(t + gmt, timezone.utc).strftime("%Y-%m-%d")] = a
    return out


def ranks(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else None


def main(raw, out_json):
    man = [l.rstrip("\n").split("\t") for l in open(os.path.join(raw, "MANIFEST.tsv"), encoding="utf-8")]
    t0 = next(m[4] for m in man if m[0] == "home_start.html")
    t0_date = (datetime.strptime(t0, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) + timedelta(hours=-5)).strftime("%Y-%m-%d")
    status = {m[0]: m[1] for m in man}
    takes, errors = {}, []
    for rel, st in status.items():
        if not rel.startswith("pages/"):
            continue
        tid = rel[6:-5]
        if st != "200":
            errors.append({"id": tid, "status": st}); continue
        d = parse_take(os.path.join(raw, rel))
        if d is None:
            errors.append({"id": tid, "status": "unavailable"}); continue
        takes[tid] = d
    P = {k: v for k, v in takes.items() if v["ret"] is not None and v["since"]}
    N = len(P)
    top_start, top_end = home_top(os.path.join(raw, "home_start.html")), home_top(os.path.join(raw, "home_end.html"))
    for t in top_start:
        # match by the id the board links to; titles are not unique (copies keep the title)
        t["id"] = t.get("link_id") if t.get("link_id") in P else None
        t["same_title_in_P"] = sum(v["title"] == t["title"] for v in P.values())

    # prices
    cache = os.path.join(raw, "prices"); os.makedirs(cache, exist_ok=True)
    syms = sorted({s for v in P.values() for b in v["baskets"] for s in b["tickers"]} | {"SPY"})
    px = {}
    for i, s in enumerate(syms):
        px[s] = yahoo(s, cache)
        if i % 100 == 0:
            print(f"prices {i}/{len(syms)}", flush=True)
    spy = px["SPY"]
    days = sorted(d for d in spy if d < t0_date)
    exit_day = days[-1]

    def entry_day(since):
        return next((d for d in days if d >= since), None)

    def r_of(s, a, b):
        p = px.get(s)
        if not p or a not in p or b not in p:
            return None
        return p[b] / p[a] - 1

    def spy_ret(since):
        a = entry_day(since)
        return None if a is None else r_of("SPY", a, exit_day) * 100

    # Q1
    order = sorted(P, key=lambda k: -P[k]["ret"])
    rank = {k: i + 1 for i, k in enumerate(order)}
    rets = [v["ret"] for v in P.values()]
    above_spy = [v["ret"] > spy_ret(v["since"]) for v in P.values() if spy_ret(v["since"]) is not None]
    modes = {}
    for v in P.values():
        modes.setdefault(v["mode"] or "unlabelled", []).append(v["ret"])
    q1 = {"N": N, "median": statistics.median(rets), "share_above_zero": sum(r > 0 for r in rets) / N,
          "share_above_spy_same_days": sum(above_spy) / len(above_spy),
          "by_mode": {m: {"n": len(v), "median": statistics.median(v), "share_above_zero": sum(r > 0 for r in v) / len(v)}
                      for m, v in modes.items()},
          "top5_by_shown_return": [{"id": k, "title": P[k]["title"], "mode": P[k]["mode"], "ret": P[k]["ret"]} for k in order[:5]],
          "board_is_top5_sort": sorted(t.get("id") or "" for t in top_start) == sorted(order[:5]),
          "board": []}
    for t in top_start:
        k = t.get("id")
        row = dict(t)
        if k:
            s = P[k]["since"]
            lo = (datetime.strptime(s, "%Y-%m-%d") - timedelta(days=3)).strftime("%Y-%m-%d")
            hi = (datetime.strptime(s, "%Y-%m-%d") + timedelta(days=3)).strftime("%Y-%m-%d")
            coh = [v["ret"] for v in P.values() if lo <= v["since"] <= hi]
            row.update({"mode": P[k]["mode"], "page_ret": P[k]["ret"], "since": s, "rank_in_P": rank[k],
                        "cohort": {"n": len(coh), "median": statistics.median(coh),
                                   "share_above_zero": sum(r > 0 for r in coh) / len(coh),
                                   "rank": 1 + sum(r > P[k]["ret"] for r in coh)},
                        "spy_same_days": spy_ret(s)})
        q1["board"].append(row)

    # Q2
    rng = random.Random(SEED)
    q2 = []
    bar_n = ALPHA / N
    for t in top_start:
        k = t.get("id")
        if not k:
            q2.append({"title": t["title"], "error": "no unique page match"}); continue
        v = P[k]
        a = entry_day(v["since"])
        shape = [len(b["tickers"]) for b in v["baskets"]]
        ws = [b["w"] / 100 for b in v["baskets"]]
        own = [r_of(s, a, exit_day) for b in v["baskets"] for s in b["tickers"]]
        missing_own = [s for b in v["baskets"] for s in b["tickers"] if r_of(s, a, exit_day) is None]
        rep = None
        if not missing_own:
            rep, j = 0.0, 0
            for b in v["baskets"]:
                n = len(b["tickers"]); rep += b["w"] / 100 * sum(own[j:j + n]) / n; j += n
            rep *= 100
        U = {}
        for s in syms:
            if s == "SPY":
                continue
            r = r_of(s, a, exit_day)
            if r is not None:
                U[s] = r
        pool = list(U.values())
        k_tot = sum(shape)
        hits = 0
        for _ in range(M):
            draw = rng.sample(pool, k_tot)
            tot, j = 0.0, 0
            for n, w in zip(shape, ws):
                tot += w * sum(draw[j:j + n]) / n; j += n
            if tot * 100 >= v["ret"]:
                hits += 1
        p = (hits + 1) / (M + 1)
        q2.append({"title": v["title"], "id": k, "mode": v["mode"], "since": v["since"], "entry": a, "exit": exit_day,
                   "shown_ret": v["ret"], "recomputed_ret": rep, "missing_own_prices": missing_own,
                   "comparable": rep is not None and abs(rep - v["ret"]) <= GATE,
                   "baskets": shape, "basket_w": [b["w"] for b in v["baskets"]], "cash": v["cash"],
                   "pool_size": len(pool), "M": M, "hits": hits, "p": p,
                   "bar_best_of_N": bar_n, "clears_best_of_N": p <= bar_n, "clears_single": p <= ALPHA})

    # secondary
    real = [v for v in P.values() if v["mode"] == "Real money"]
    cop = [(v["copies"], v["ret"]) for v in P.values() if v["copies"] > 0]
    total_copies = sum(v["copies"] for v in P.values())
    top10 = set(order[: max(1, N // 10)])
    by_title_owner = {}
    sec = {"real_money_after_money_added": sum(v["money_added"] for v in real), "real_money_n": len(real),
           "spearman_copies_ret": spearman([c for c, _ in cop], [r for _, r in cop]) if len(cop) > 2 else None,
           "n_with_copies": len(cop), "total_copies": total_copies,
           "share_copies_top10pct": (sum(P[k]["copies"] for k in top10) / total_copies) if total_copies else None,
           "copies_in_P": sum(v["is_copy"] for v in P.values())}
    pairs = [(v["ret"] - P[v["copied_from"]]["ret"],
              (datetime.strptime(v["since"], "%Y-%m-%d") - datetime.strptime(P[v["copied_from"]]["since"], "%Y-%m-%d")).days)
             for v in P.values() if v.get("copied_from") in P]
    sec.update({"copy_original_pairs": len(pairs),
                "median_copy_minus_original_pp": statistics.median(d for d, _ in pairs) if pairs else None,
                "median_copy_start_lag_days": statistics.median(g for _, g in pairs) if pairs else None})
    unpriced = [s for s in syms if not px.get(s)]
    res = {"T0": t0, "t0_date_et": t0_date, "exit_day": exit_day, "pages_in_sitemap": sum(1 for r in status if r.startswith("pages/")),
           "parsed": len(takes), "errors": errors, "N": N, "unpriced_tickers": unpriced,
           "home_top_start": top_start, "home_top_end": top_end, "Q1": q1, "Q2": q2, "secondary": sec,
           "rows": [{"id": k, "mode": v["mode"], "ret": v["ret"], "since": v["since"], "copies": v["copies"],
                     "is_copy": v["is_copy"], "money_added": v["money_added"], "n_tickers": sum(len(b["tickers"]) for b in v["baskets"]),
                     "cash": v["cash"]} for k, v in sorted(P.items())]}
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    json.dump(res, open(out_json, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps({k: res[k] for k in ("T0", "exit_day", "pages_in_sitemap", "parsed", "N")}, indent=1))
    print(json.dumps({"Q1": {k: q1[k] for k in q1 if k != "board"}, "board": q1["board"], "Q2": q2, "secondary": sec,
                      "unpriced_n": len(unpriced), "errors_n": len(errors)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
