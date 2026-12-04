"""Per-item check: basal-calibrate's uncalibrated order-1 probabilities (rows/) vs experiment 07's order-1 readout
(raw_<model>_e03/e04.jsonl, probs_per_order_raw[0], batch size 1). usage: python3 check_vs_exp07.py"""
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
E07 = HERE.parent / "07-basal-2"
for m in ["basal-omni-1.0-max", "basal-omni-1.0-mini", "basal-2.0-max", "basal-2.0-4.5B", "basal-2.0-mini"]:
    p = HERE / "rows" / f"rows_{m}.jsonl"
    if not p.exists():
        continue
    rows = {r["group"]: r for r in map(json.loads, p.read_text().splitlines()[1:])}
    old = {}
    for s in ("e03", "e04"):
        for line in (E07 / f"raw_{m}_{s}.jsonl").read_text().splitlines():
            r = json.loads(line)
            old[r["id"]] = r["probs_per_order_raw"][0]
    ids = [i for i in rows if i in old]
    argmax = lambda v: max(range(len(v)), key=v.__getitem__)
    same = sum(argmax(rows[i]["p"]) == argmax(old[i]) for i in ids)
    dmax = max(max(abs(a - b) for a, b in zip(rows[i]["p"], old[i])) for i in ids)
    dmean = sum(max(abs(a - b) for a, b in zip(rows[i]["p"], old[i])) for i in ids) / len(ids)
    acc = sum(argmax(rows[i]["p"]) == rows[i]["gold"] for i in ids) / len(ids)
    acc7 = sum(argmax(old[i]) == rows[i]["gold"] for i in ids) / len(ids)
    print(f"{m}: {len(ids)} items, same top option {same}/{len(ids)}, max |dp| {dmax:.4f}, mean max|dp| {dmean:.4f}, "
          f"accuracy exp08 {acc:.3f} vs exp07 order 1 {acc7:.3f}")
