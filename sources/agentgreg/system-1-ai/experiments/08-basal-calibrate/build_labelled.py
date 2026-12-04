"""Experiment 08: the 402 decisions of experiments 03 (198 clean items) and 04 (204 items) as basal-calibrate input.

One /v1/systemone request per item, built exactly as basal-run builds a simple item (basal/run.py to_request), which is
also what experiment 07 sent: noul -> criteria {"true": yes-text, "false": no-text}; choice / score -> criteria
{"0": text, "1": text, ...} with "option_keys": "hide" (the option texts define the options). Labels:
  gold    noul: "yes" / "no"; choice: the option key ("0", "1", ...); score: the level index (0 = first level)
  group   the item id (every item has its own state: no two items share one, checked below)
  family  the category: experiment 03's six task categories, experiment 04's twelve domains
Writes labelled_all.jsonl (402), labelled_e03.jsonl (198), labelled_e04.jsonl (204) and items_index.csv (id, set,
family, type, n_options, FIT/CERT side of basal-calibrate's hash split).
usage: python3 build_labelled.py   (standard library only)
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
CAT03 = {"R": "reklamacja", "D": "routing", "E": "eskalacja", "K": "kompletnosc", "S": "irytacja", "P": "phishing"}


def read_jsonl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def is_cert(group):  # basal/calibrate.py is_cert (v2.2.0): SHA-256 of the group, % 10 < 3 -> CERT
    return int(hashlib.sha256(group.encode()).hexdigest(), 16) % 10 < 3


def request(it, family):
    t, opts = it["type"], it["options"]
    if t == "noul":
        assert len(opts) == 2
        q = {"type": "noul", "instructions": it["question"], "criteria": {"true": opts[0], "false": opts[1]},
             "gold": "yes" if it["gold"] == 0 else "no"}
    else:
        q = {"type": t, "instructions": it["question"], "criteria": {str(k): o for k, o in enumerate(opts)},
             "option_keys": "hide", "gold": it["gold"] if t == "score" else str(it["gold"])}
    return {"id": it["id"], "group": it["id"], "family": family, "state": it["state"], "questions": {"q": q}}


def main():
    clean03 = {r["id"] for r in csv.DictReader(open(EXP / "03-extended-set" / "results.csv")) if r["clean"] == "True"}
    e03 = [it for it in read_jsonl(EXP / "03-extended-set" / "decisions.jsonl") if it["id"] in clean03]
    e04 = read_jsonl(EXP / "04-multi-domain" / "decisions.jsonl")
    assert len(e03) == 198 and len(e04) == 204
    states = Counter(it["state"] for it in e03 + e04)
    assert max(states.values()) == 1, "two items share a state: give them one group"
    sets = {"e03": [request(it, CAT03[it["id"][0]]) for it in e03],
            "e04": [request(it, it["domain"]) for it in e04]}
    sets["all"] = sets["e03"] + sets["e04"]
    for name, rows in sets.items():
        (HERE / f"labelled_{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    with open(HERE / "items_index.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "set", "family", "type", "n_options", "split"])
        for s in ("e03", "e04"):
            for r in sets[s]:
                q = r["questions"]["q"]
                w.writerow([r["id"], s, r["family"], q["type"], len(q["criteria"]), "CERT" if is_cert(r["group"]) else "FIT"])
    idx = list(csv.DictReader(open(HERE / "items_index.csv")))
    print("items", len(idx), Counter(r["set"] for r in idx))
    print("types", Counter(r["type"] for r in idx))
    print("split", Counter(r["split"] for r in idx), "by type", Counter((r["type"], r["split"]) for r in idx))
    print("split by set", Counter((r["set"], r["split"]) for r in idx))


if __name__ == "__main__":
    main()
