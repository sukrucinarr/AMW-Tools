"""v3 per PREREG_v3.md: no 500 cap, POST to 11-20, exclude v1+v2 ids/events, 100 per window. Usage: python -I select3.py <expdir>"""
import json, os, subprocess, sys, time
from datetime import datetime, timedelta, timezone

sys.stdout.reconfigure(encoding="utf-8")
EXP = sys.argv[1]
RAW = os.path.join(EXP, "raw")
os.makedirs(RAW, exist_ok=True)
WIN = {"PRE": ("2025-01-01T00:00:00Z", "2025-12-31T23:59:59Z"),
       "POST": ("2026-08-01T00:00:00Z", "2026-11-20T00:00:00Z")}
V1 = json.load(open(os.path.join(EXP, "questions_v2.json"), encoding="utf-8"))  # contains v1 + v2
USED_IDS = {q["id"] for w in V1 for q in V1[w]}
USED_EV = {q["event"] for w in V1 for q in V1[w]}


def curl(url, out):
    for i in range(5):
        if subprocess.run(["curl", "-s", "-m", "60", "-o", out, url]).returncode == 0:
            break
        time.sleep(3 * (i + 1))
    else:
        raise RuntimeError(f"curl failed 5x: {url}")
    with open(out, encoding="utf-8") as f:
        return json.load(f)


def parse_ts(s):
    s = s.replace(" ", "T").replace("+00", "+00:00") if "+00:00" not in s else s.replace(" ", "T")
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


sel = {}
for w, (lo, hi) in WIN.items():
    mkts = []
    # 11-30 deviation: /markets caps offset at ~2000 -> /markets/keyset (same filters/order), until exhausted
    cur, n = None, 0
    while True:
        url = (f"https://gamma-api.polymarket.com/markets/keyset?closed=true&end_date_min={lo}&end_date_max={hi}"
               f"&volume_num_min=1000000&order=volumeNum&ascending=false&limit=100" + (f"&after_cursor={cur}" if cur else ""))
        page = curl(url, os.path.join(RAW, f"gamma3k_{w}_{n}.json"))
        mkts += page.get("markets") or []
        cur = page.get("next_cursor"); n += 1
        if not page.get("markets") or not cur:
            break
    # gamma filters on endDate; prereg windows are on closedTime -> re-filter
    lo_d, hi_d = parse_ts(lo), parse_ts(hi)
    seen_ev, out = set(), []
    stats = {"fetched": len(mkts)}
    for m in sorted(mkts, key=lambda m: -float(m.get("volumeNum") or 0)):
        try:
            oc = json.loads(m["outcomes"]); op = json.loads(m["outcomePrices"])
        except Exception:
            continue
        if oc != ["Yes", "No"] or op not in (["1", "0"], ["0", "1"]):
            continue
        if not m.get("closedTime"):
            continue
        ct = parse_ts(m["closedTime"])
        if not (lo_d <= ct <= hi_d):
            continue
        ev = (m.get("events") or [{}])[0].get("slug") or m["slug"]
        if ev in seen_ev or ev in USED_EV or m["id"] in USED_IDS:
            continue
        seen_ev.add(ev)  # highest-volume market of this event, whether or not it passes the price band
        T = (ct - timedelta(days=14)).replace(hour=0, minute=0, second=0, microsecond=0)
        tok = json.loads(m["clobTokenIds"])[0]
        ts = int(T.timestamp())
        phf = os.path.join(RAW, f"ph_{m['id']}.json")
        ph = json.load(open(phf, encoding="utf-8")) if os.path.exists(phf) else curl(f"https://clob.polymarket.com/prices-history?market={tok}&startTs={ts-43200}&endTs={ts+43200}&fidelity=60",
                  os.path.join(RAW, f"ph_{m['id']}.json"))
        pts = [p for p in ph.get("history", []) if abs(p["t"] - ts) <= 43200]
        if not pts:
            continue
        p = min(pts, key=lambda p: abs(p["t"] - ts))["p"]
        if not (0.15 <= p <= 0.85):
            continue
        out.append({"window": w, "batch": "v3", "id": m["id"], "question": m["question"], "event": ev,
                    "closedTime": m["closedTime"], "T": T.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "p_market_T": p, "outcome_yes": 1 if op == ["1", "0"] else 0,
                    "volume": float(m["volumeNum"])})
        time.sleep(0.2)
        if len(out) == 100:
            break
    stats["selected"] = len(out)
    print(w, stats)
    sel[w] = out

with open(os.path.join(EXP, "questions_v3.json"), "w", encoding="utf-8") as f:
    json.dump(sel, f, ensure_ascii=False, indent=1)
for w in sel:
    for q in sel[w]:
        pass  # do not print outcomes
