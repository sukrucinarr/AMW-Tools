#!/usr/bin/env python3
"""Build the FinePhyEval release manifest.

Joins human Likert annotations (data/human_likert_scores.csv) with the cached
PSGs (data/cached_psgs.json) and the public video URLs, producing:
  - data/finephyeval.json   : one record per (prompt, model) with annotations + PSG + url
  - data/finephyeval.csv    : flat annotations table with public url

Public videos are hosted at s3://atin-videos (https://atin-videos.s3.amazonaws.com/...).
Pass --check-live to set video_url_available from an HTTP HEAD of each URL.
"""

import csv
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CSV_IN = DATA / "human_likert_scores.csv"
PSG_IN = DATA / "cached_psgs.json"
COSMOS_IN = DATA / "cosmos14b_eval.json"  # Cosmos-Predict2.5-14B eval set (no human Likert)
OUT_JSON = DATA / "finephyeval.json"
OUT_CSV = DATA / "finephyeval.csv"

S3_BUCKET = "atin-videos"
S3_PREFIX = "finephyeval"  # target prefix for a clean release layout


def is_public(url):
    return isinstance(url, str) and "atin-videos.s3" in url


def url_live(url):
    """HEAD the public URL; True if reachable (200/206)."""
    try:
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status in (200, 206)
    except Exception:
        return False


def check_live(urls):
    with ThreadPoolExecutor(max_workers=16) as ex:
        return dict(zip(urls, ex.map(url_live, urls)))


def main():
    rows = list(csv.DictReader(open(CSV_IN)))
    psgs = {e["id"]: e for e in json.load(open(PSG_IN)) if e and e.get("id") is not None}

    records, missing = [], []
    for r in rows:
        rid = int(r["id"])
        url = (r.get("url") or "").strip()
        public = is_public(url)
        local = r.get("video_path", "")
        if not public:
            # canonical target url once uploaded
            ext = os.path.splitext(local)[1] or ".mp4"
            target_key = f"{S3_PREFIX}/{r['model']}/finephyeval_{rid:03d}{ext}"
            target_url = f"https://{S3_BUCKET}.s3.amazonaws.com/{target_key}"
            missing.append((rid, r["model"], local, target_url, target_key))
            release_url = target_url
        else:
            release_url = url

        psg = psgs.get(rid, {}).get("psg") or {}
        records.append({
            "id": rid,
            "model": r["model"],
            "prompt": r["prompt"],
            "video_url": release_url,
            "video_url_available": public,
            "human": {
                "object": _f(r.get("object_avg")),
                "action": _f(r.get("action_avg")),
                "physics": _f(r.get("physics_avg")),
                "overall_personal": _f(r.get("personal_judgement_avg")),
                "num_annotations": _i(r.get("num_annotations")),
            },
            "psg": psg,
        })

    # Cosmos-Predict2.5-14B: 65 videos on the same prompts, evaluated by PQSG but
    # without human Likert annotations. Hosted alongside FinePhyEval; needs upload.
    if COSMOS_IN.exists():
        for e in json.load(open(COSMOS_IN)):
            if not e or not e.get("video_path"):
                continue
            pid = e.get("prompt_id") or e.get("id")
            local = e["video_path"]
            ext = os.path.splitext(local)[1] or ".mp4"
            key = f"{S3_PREFIX}/cosmos/finephyeval_cosmos_{int(pid):03d}{ext}"
            target_url = f"https://{S3_BUCKET}.s3.amazonaws.com/{key}"
            missing.append((f"cosmos-{pid}", "cosmos", local, target_url, key))
            records.append({
                "id": e.get("id"),
                "prompt_id": pid,
                "model": "cosmos",
                "prompt": e.get("prompt"),
                "video_url": target_url,
                "video_url_available": False,
                "human": None,  # Cosmos is evaluation-only; no human Likert annotations
                "psg": e.get("psg") or {},
            })

    records.sort(key=lambda x: (x["id"] if x["id"] is not None else 0))

    # --check-live: HEAD each public URL and set availability from what's actually on S3.
    if "--check-live" in sys.argv:
        print(f"Checking {len(records)} URLs for live availability...")
        live = check_live([r["video_url"] for r in records])
        for r in records:
            r["video_url_available"] = bool(live.get(r["video_url"], False))
        missing = [m for m in missing if not live.get(m[3], False)]

    json.dump(records, open(OUT_JSON, "w"), indent=2)

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "model", "prompt", "video_url", "video_url_available",
                    "object_avg", "action_avg", "physics_avg",
                    "personal_judgement_avg", "num_annotations"])
        for rec in records:
            h = rec["human"] or {}
            w.writerow([rec["id"], rec["model"], rec["prompt"], rec["video_url"],
                        rec["video_url_available"], h.get("object"), h.get("action"),
                        h.get("physics"), h.get("overall_personal"), h.get("num_annotations")])

    n_pub = sum(1 for r in records if r["video_url_available"])
    print(f"Wrote {OUT_JSON} ({len(records)} records incl. Cosmos)")
    print(f"Wrote {OUT_CSV}")
    print(f"Public video URLs reachable: {n_pub}/{len(records)}"
          + ("" if "--check-live" in sys.argv else "  (string-based; pass --check-live to verify on S3)"))


def _f(x):
    try:
        return round(float(x), 4)
    except (TypeError, ValueError):
        return None


def _i(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    main()
