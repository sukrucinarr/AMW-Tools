"""Latency client for a local `basal-serve` (basal v2.0.0), the engine's own Mac paths (--mode mps / mlx).

Every item of a set is one request (one question, calibrated; option orders as the server was started with), built with
basal.run.to_request (what basal-run sends for a simple item), sent one at a time. Records the client wall clock
(localhost HTTP), the server's usage.latency_ms, the probabilities and the prediction.

usage: ~/basal2-env/bin/python run_serve.py --set e03 --out raw_serve_mps_basal-2.0-mini_e03.jsonl --label ...
"""
import argparse
import json
import os
import time

import httpx
from basal.run import to_request

from common import HERE, hardware, load_set, write_jsonl

URL = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/v1/systemone"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", required=True)
    a = ap.parse_args()
    items = load_set(a.set)
    rows = []
    with httpx.Client(timeout=300) as cli:
        info = cli.get(URL.rsplit("/", 2)[0] + "/v1/models").json()
        for it in items[:3]:  # warm-up (not timed)
            cli.post(URL, json=to_request(it))
        for it in items:
            t = time.perf_counter()
            r = cli.post(URL, json=to_request(it))
            wall = (time.perf_counter() - t) * 1000
            resp = r.json()
            ans = resp["answers"]["q"]
            keys = ["true", "false"] if ans["type"] == "noul" else [str(k) for k in range(len(it["options"]))]
            probs = [ans["probabilities"][k] for k in keys]
            pred = max(range(len(probs)), key=probs.__getitem__)
            rows.append({"id": it["id"], "category": it["category"], "type": it["type"], "gold": it["gold"],
                         "pred": pred, "correct": pred == it["gold"], "p_pred": probs[pred], "probs": probs,
                         "latency_ms": wall, "server_latency_ms": resp.get("usage", {}).get("latency_ms"),
                         "http_status": r.status_code})
            print(f'{it["id"]} gold={it["gold"]} pred={pred} p={probs[pred]:.3f} {wall:.0f}ms', flush=True)
    write_jsonl(HERE / a.out, rows)
    (HERE / a.out).with_suffix(".meta.json").write_text(json.dumps(
        {"label": a.label, "set": a.set, "server_models": info, "hardware": hardware()}, ensure_ascii=False, indent=1))
    print(f"acc {sum(r['correct'] for r in rows) / len(rows):.3f}")


if __name__ == "__main__":
    main()
