"""Fetch Alpha Bazaar's public arena, agent and League data once, for the pre-registered
luck-meter test (docs/data/alphabazaar/LUCK_METER_PREREG.md).

    python tools/alphabazaar_fetch.py OUT_DIR

Writes one JSON file per response under OUT_DIR, plus MANIFEST.tsv (path, bytes, md5,
fetched-at UTC). Standard library only; no key. At most one request per 1.2 s.
"""
import hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

API = "https://api.alphabazaar.ai"
UA = "evidence-deflator-audit/1.0 (+https://evidencedeflator.com/audits/)"
GAP = 1.2

_last = [0.0]


def walk(obj, key):
    """Every value stored under `key`, at any depth."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, str):
                yield v
            yield from walk(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)


def get(path, params=None):
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                _last[0] = time.time()
                return r.status, body
        except urllib.error.HTTPError as e:
            _last[0] = time.time()
            if e.code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            return e.code, e.read()
        except Exception:
            _last[0] = time.time()
            if attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            raise


def main(out):
    os.makedirs(out, exist_ok=True)
    manifest = []

    def save(name, path, params=None):
        status, body = get(path, params)
        fn = os.path.join(out, name)
        with open(fn, "wb") as f:
            f.write(body)
        manifest.append((name, str(status), str(len(body)), hashlib.md5(body).hexdigest(),
                         datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
        print(status, len(body), name, flush=True)
        try:
            return json.loads(body) if status == 200 else None
        except ValueError:
            return None

    users = set()
    seasons = save("seasons.json", "/api/arena/seasons")
    season_ids = sorted({s for s in walk(seasons, "season") if re.fullmatch(r"\d{4}-\d{2}", s)}
                        | {s for s in walk(seasons, "id") if re.fullmatch(r"\d{4}-\d{2}", s)})
    for sid in season_ids:
        st = save(f"standings_{sid}.json", "/api/arena/standings", {"season": sid, "limit": 100})
        users.update(walk(st, "username"))
    if not season_ids:  # season ids in an unexpected form: take the featured season only
        st = save("standings_featured.json", "/api/arena/standings", {"limit": 100})
        users.update(walk(st, "username"))

    offset = 0
    while True:
        page = save(f"agents_{offset:04d}.json", "/api/agents", {"limit": 50, "offset": offset}) or {}
        items = page.get("agents") or []
        users.update(walk(items, "username"))
        if not page.get("has_more") or not items:
            break
        offset += 50

    for period in ("all", "season"):
        lg = save(f"league_{period}.json", "/api/league/standings", {"period": period})
        users.update(walk(lg, "username"))

    os.makedirs(os.path.join(out, "players"), exist_ok=True)
    for u in sorted(users):
        save(os.path.join("players", f"{u}.json"), f"/api/arena/players/{urllib.parse.quote(u)}")

    with open(os.path.join(out, "MANIFEST.tsv"), "w", encoding="utf-8") as f:
        f.write("file\tstatus\tbytes\tmd5\tfetched_utc\n")
        for row in manifest:
            f.write("\t".join(row) + "\n")
    print(f"{len(users)} players, {len(manifest)} responses", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
