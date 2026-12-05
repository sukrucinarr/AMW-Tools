"""Fetch Supertake's sitemap, home page and every public take page once, for the
pre-registered audit (docs/data/supertake/PREREG.md).

    python tools/supertake_fetch.py OUT_DIR

Writes raw responses under OUT_DIR (home_start.html, sitemap.xml, pages/<id>.html,
home_end.html) plus MANIFEST.tsv (path, status, bytes, md5, fetched-at UTC).
Standard library only. At most one request per 2 s. Resumable: pages already on disk
with status 200 in the manifest are not fetched again.
"""
import hashlib, os, re, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone

SITE = "https://supertake.com"
UA = "evidence-deflator-audit/1.0 (+https://evidencedeflator.com/audits/)"
GAP = 2.0
_last = [0.0]


def get(url):
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                _last[0] = time.time()
                return r.status, body
        except urllib.error.HTTPError as e:
            _last[0] = time.time()
            if e.code in (429, 502, 503, 504) and attempt < 3:
                time.sleep(15 * (attempt + 1))
                continue
            return e.code, e.read()
        except Exception:
            _last[0] = time.time()
            if attempt < 3:
                time.sleep(15 * (attempt + 1))
                continue
            return 0, b""


def main(out):
    os.makedirs(os.path.join(out, "pages"), exist_ok=True)
    man_path = os.path.join(out, "MANIFEST.tsv")
    done = set()
    if os.path.exists(man_path):
        for line in open(man_path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and p[1] == "200":
                done.add(p[0])
    man = open(man_path, "a", encoding="utf-8")

    def save(rel, url):
        status, body = get(url)
        with open(os.path.join(out, rel), "wb") as f:
            f.write(body)
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        man.write(f"{rel}\t{status}\t{len(body)}\t{hashlib.md5(body).hexdigest()}\t{ts}\n")
        man.flush()
        return status, body

    if "home_start.html" not in done:
        save("home_start.html", SITE + "/")
    sm = os.path.join(out, "sitemap.xml")
    if "sitemap.xml" not in done:
        save("sitemap.xml", SITE + "/sitemap.xml")
    ids = re.findall(r"<loc>https://supertake\.com/t/([A-Za-z0-9_-]+)</loc>", open(sm, encoding="utf-8").read())
    print(f"{len(ids)} take pages in sitemap", flush=True)
    for i, tid in enumerate(ids):
        rel = f"pages/{tid}.html"
        if rel in done:
            continue
        status, _ = save(rel, f"{SITE}/t/{tid}")
        if i % 100 == 0:
            print(f"{i}/{len(ids)} last={status}", flush=True)
    save("home_end.html", SITE + "/")
    man.close()
    print("done", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
