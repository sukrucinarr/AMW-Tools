"""Experiment 10: raw Jev 1.13 (typesafe/jev-1.13) via OpenRouter's alpha System One endpoint on the 852 new items of
experiment 09, one option order (order 1, canonical), one call per item.

Same request and parsing as ../04-multi-domain/run_jev.py (order 1 only; `question` and `parse` copied verbatim):
POST https://openrouter.ai/api/alpha/decisions with {"model", "state", "questions": {"q": {...}}}.
  noul   -> criteria {"true": yes-text, "false": no-text}; answer P(yes) -> [P(yes), 1 - P(yes)]
  choice -> criteria {key: option text, ...} (keys from the item); answer probabilities by key
  score  -> criteria [level text, ...]; answer probabilities by list position
The 402 old items are not re-asked: their order-1 answers come from ../03-extended-set/raw_jev-1.13.jsonl and
../04-multi-domain/raw_jev-1.13.jsonl (same model id, served typesafe/jev-1.13-20260917).

The OpenRouter key is read from the macOS keychain into memory only; never printed, logged or written. Every call's
usage.cost goes to costs.jsonl; the script stops before a call once this experiment's spend reaches BUDGET_USD.
Resumable: items already in the output file with an answer are skipped.
usage: python3 run_jev.py --out raw_jev-1.13_new.jsonl [--limit 3]
"""
import argparse
import json
import platform
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ITEMS = HERE.parent / "09-extended-1000" / "items.jsonl"
URL = "https://openrouter.ai/api/alpha/decisions"
MODEL = "typesafe/jev-1.13"
COSTS = HERE / "costs.jsonl"
BUDGET_USD = 15.0
SAFETY_USD = 0.25


def read_jsonl(p):
    p = Path(p)
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def spent():
    return sum(r.get("cost") or 0.0 for r in read_jsonl(COSTS))


def api_key():
    return subprocess.run(["security", "find-generic-password", "-s", "openrouter-api-key", "-w"],
                          capture_output=True, text=True, check=True).stdout.strip()


def post(key, body, timeout=60, retries=3):
    """POST JSON; retries only transport errors, 429 and 5xx. Returns (data, status, latency_ms, attempts)."""
    attempts = []
    for attempt in range(retries):
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                              "HTTP-Referer": "https://github.com/agentGreg/system-1-ai",
                                              "X-Title": "system-1-ai experiment 10"})
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data, status = json.loads(r.read()), r.status
        except urllib.error.HTTPError as e:
            txt = re.sub(r"(user_id\\?\"\s*:\s*\\?\")[^\"\\]*", r"\1<redacted>", e.read().decode(errors="replace"))
            data, status = {"error": {"http": e.code, "body": txt[:2000]}}, e.code
        except Exception as e:  # timeouts, connection errors
            data, status = {"error": {"exception": repr(e)[:500]}}, None
        lat = (time.perf_counter() - t) * 1000
        attempts.append({"status": status, "latency_ms": lat, "error": data.get("error")})
        if "error" not in data or not (status is None or status == 429 or (status or 0) >= 500):
            break
        time.sleep(2 * (attempt + 1))
    return data, status, lat, attempts


def question(it, reverse=False):  # ../04-multi-domain/run_jev.py
    k = len(it["options"])
    idx = list(range(k))[::-1] if reverse else list(range(k))
    if it["type"] == "score":
        crit = [it["options"][i] for i in idx]
    else:
        crit = {it["keys"][i]: it["options"][i] for i in idx}
    return {"type": it["type"], "instructions": it["question"], "criteria": crit}, idx


def parse(it, ans, idx):  # ../04-multi-domain/run_jev.py
    if not ans:
        return None, None
    k = len(it["options"])
    if it["type"] == "noul":
        p = ans.get("noul")
        if p is None:
            return None, None
        return [float(p), 1.0 - float(p)], ans.get("confidence")
    pr = ans.get("probabilities") or {}
    v = [0.0] * k
    if it["type"] == "score":
        for pos, j in enumerate(idx):
            v[j] = float(pr.get(str(pos), 0.0))
    else:
        for j in range(k):
            v[j] = float(pr.get(it["keys"][j], 0.0))
    s = sum(v)
    if s <= 0:
        if it["type"] == "choice" and ans.get("choice") in it["keys"]:
            v = [1.0 if key == ans["choice"] else 0.0 for key in it["keys"]]
        else:
            return None, None
    else:
        v = [x / s for x in v]
    return v, ans.get("confidence")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    out = HERE / a.out
    items = read_jsonl(ITEMS)[: a.limit] if a.limit else read_jsonl(ITEMS)
    done = {r["id"]: r for r in read_jsonl(out) if r.get("probs") is not None}
    key = api_key()
    rows = []
    stop = None
    for it in items:
        if it["id"] in done:
            rows.append(done[it["id"]])
            continue
        if stop is None and spent() + 0.001 >= BUDGET_USD - SAFETY_USD:
            stop = f"budget: spent ${spent():.4f}, cap ${BUDGET_USD}"
        if stop:
            continue
        q, idx = question(it)
        data, status, lat, attempts = post(key, {"model": MODEL, "state": it["state"], "questions": {"q": q}})
        usage = data.get("usage") or {}
        with COSTS.open("a") as fh:
            fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "label": "jev-1.13",
                                 "model_requested": MODEL, "model_served": data.get("model"), "id": it["id"],
                                 "cost": usage.get("cost"), "order": 1}) + "\n")
        ans = (data.get("answers") or {}).get("q")
        probs, conf = parse(it, ans, idx)
        pred = max(range(len(probs)), key=probs.__getitem__) if probs else None
        rows.append({"id": it["id"], "domain": it["domain"], "type": it["type"], "rule_based": it["rule_based"],
                     "tricky": it["tricky"], "gold": it["gold"], "pred": pred, "correct": pred == it["gold"],
                     "p_pred": probs[pred] if probs else None, "probs": probs, "reported_confidence": conf,
                     "raw_answer": ans, "latency_ms": lat, "http_status": status, "attempts": attempts,
                     "error": data.get("error"), "model_served": data.get("model"), "provider": data.get("provider"),
                     "usage": usage, "cost": usage.get("cost"), "response_id": data.get("id")})
        print(f'{it["id"]} gold={it["gold"]} pred={pred} p={rows[-1]["p_pred"]} {lat:.0f}ms '
              f'served={data.get("model")} status={status}', flush=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    meta = {"system": "Jev 1.13 (raw System One endpoint)", "model_requested": MODEL,
            "models_served": sorted({r.get("model_served") or "" for r in rows}),
            "providers": sorted({r.get("provider") or "" for r in rows}),
            "endpoint": URL, "orders": 1, "date_utc": datetime.now(timezone.utc).isoformat(),
            "calls_sequential": True, "n": len(rows), "n_answered": sum(r["probs"] is not None for r in rows),
            "stopped": stop, "client_python": platform.python_version(),
            "choice_keys": "per item (items.jsonl 'keys')", "noul_criteria_keys": ["true", "false"],
            "score_criteria": "list of level texts; answer keys are list positions"}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    n = sum(bool(r["correct"]) for r in rows)
    print(f"acc {n}/{len(rows)}  run cost ${sum(r.get('cost') or 0 for r in rows):.5f}  total spent ${spent():.5f}"
          + (f"  STOPPED: {stop}" if stop else ""))


if __name__ == "__main__":
    main()
