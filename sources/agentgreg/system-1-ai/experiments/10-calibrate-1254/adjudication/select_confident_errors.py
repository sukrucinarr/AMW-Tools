"""Select confident errors for Greg's label review (exp 10).

Criteria: an item is selected if (a) any of basal-omni-1.0-max, basal-2.0-max, basal-omni-1.0-mini (as served: shipped
temperatures, one option order) or Jev 1.13 (raw, new items only) answers != gold with top probability >= 0.99, or
(b) two or more of these models answer != gold with top probability >= 0.95. Writes selected.json next to this file.
Run with ~/basal-bench-env/bin/python.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import analyze as A  # noqa: E402
import basal.calibrate as bc  # noqa: E402
import numpy as np  # noqa: E402

BASAL = ["basal-omni-1.0-max", "basal-2.0-max", "basal-omni-1.0-mini"]
ans = {}  # id -> model -> (pred, conf)
for m in BASAL:
    head, rows, shipped = A.load_rows(m)
    T, B = A.temps_of(shipped)
    for r, (c, ok) in zip(rows, bc.served(rows, T, B)):
        pred = int(np.argmax(r["p"]))
        assert (pred == r["gold"]) == ok
        ans.setdefault(r["group"], {})[m] = dict(pred=pred, conf=c, gold=r["gold"])
for r in A.read_jsonl(HERE.parent / "raw_jev-1.13_new.jsonl"):
    if r["probs"] is None:
        continue
    pred = int(np.argmax(r["probs"]))
    ans.setdefault(r["id"], {})["jev-1.13"] = dict(pred=pred, conf=float(max(r["probs"])), gold=r["gold"])

sel = {}
for i, d in ans.items():
    wrong99 = [m for m, x in d.items() if x["pred"] != x["gold"] and x["conf"] >= 0.99]
    wrong95 = [m for m, x in d.items() if x["pred"] != x["gold"] and x["conf"] >= 0.95]
    if wrong99 or len(wrong95) >= 2:
        sel[i] = dict(answers=d, wrong99=wrong99, wrong95=wrong95,
                      n_wrong=sum(x["pred"] != x["gold"] for x in d.values()),
                      reason=("A" if wrong99 else "") + ("B" if len(wrong95) >= 2 else ""))
(HERE / "selected.json").write_text(json.dumps(sel, indent=1))
print(len(sel))
for i, s in sorted(sel.items()):
    print(i, s["reason"], s["wrong99"], s["wrong95"], {m: (x["pred"], round(x["conf"], 4)) for m, x in s["answers"].items()})
