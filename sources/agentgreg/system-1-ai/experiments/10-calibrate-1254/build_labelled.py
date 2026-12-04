"""Experiment 10: the full 1,254-item labelled set as basal-calibrate input.

Concatenates ../09-extended-1000/labelled_old.jsonl (the 402 items of experiments 03 + 04, E11 and R25 kept with their
gold after Greg's review; D22 gold B -> D after his 2026-10-19 review of confident errors) and ../09-extended-1000/labelled_ext.jsonl (852 new items, all three labelers agree, 60-item
human sample 60/60 OK). Both files are already /v1/systemone requests built exactly as
../08-basal-calibrate/build_labelled.py builds them (group = item id, family = category / domain); nothing is changed.

Writes labelled_all.jsonl (1,254), labelled_old.jsonl (402), labelled_new.jsonl (852) and items_index.csv
(id, set: e03 / e04 / new, family, type, n_options, rule_based, tricky, FIT/CERT side of basal-calibrate's hash split).
usage: python3 build_labelled.py   (standard library only)
"""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
E09 = HERE.parent / "09-extended-1000"


def read_jsonl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def is_cert(group):  # basal/calibrate.py is_cert (v2.2.0): SHA-256 of the group, % 10 < 3 -> CERT
    return int(hashlib.sha256(group.encode()).hexdigest(), 16) % 10 < 3


def main():
    old, new = read_jsonl(E09 / "labelled_old.jsonl"), read_jsonl(E09 / "labelled_ext.jsonl")
    assert len(old) == 402 and len(new) == 852, (len(old), len(new))
    meta = {it["id"]: dict(set=it["set"], rule_based=it["rule_based"], tricky=it["tricky"])
            for it in read_jsonl(E09 / "old_items.jsonl")}
    meta.update({it["id"]: dict(set="new", rule_based=it["rule_based"], tricky=it["tricky"])
                 for it in read_jsonl(E09 / "items.jsonl")})
    allr = old + new
    ids = [r["id"] for r in allr]
    assert len(set(ids)) == len(ids), "duplicate ids"
    assert max(Counter(r["state"] for r in allr).values()) == 1, "two items share a state: give them one group"
    assert set(ids) <= set(meta)
    for name, rows in (("all", allr), ("old", old), ("new", new)):
        (HERE / f"labelled_{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    with open(HERE / "items_index.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "set", "family", "type", "n_options", "rule_based", "tricky", "split"])
        for r in allr:
            q, m = r["questions"]["q"], meta[r["id"]]
            w.writerow([r["id"], m["set"], r["family"], q["type"], len(q["criteria"]), m["rule_based"], m["tricky"],
                        "CERT" if is_cert(r["group"]) else "FIT"])
    idx = list(csv.DictReader(open(HERE / "items_index.csv")))
    print("items", len(idx), Counter(r["set"] for r in idx))
    print("types", Counter(r["type"] for r in idx))
    print("split", Counter(r["split"] for r in idx), "by type", sorted(Counter((r["type"], r["split"]) for r in idx).items()))
    print("split by set", sorted(Counter((r["set"], r["split"]) for r in idx).items()))
    print("rule_based", Counter(r["rule_based"] for r in idx), "families", len({r["family"] for r in idx}))


if __name__ == "__main__":
    main()
