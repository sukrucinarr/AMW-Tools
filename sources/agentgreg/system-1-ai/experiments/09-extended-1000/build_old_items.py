"""The 402 labelled items of experiments 03 (198 clean) and 04 (204), in this folder's items.jsonl format, so that the
third labeler (Gemini) can label them blind with label.py and adjudicate.py can compare them with the frozen gold
and with the experiment 03/04 GPT-6.1 Sol annotator.

The 402 are exactly the items of ../08-basal-calibrate/labelled_all.jsonl (the two disputed experiment 03 items, K39
and S14, stay out; they still wait for Greg in ../03-extended-set/disputed.md). Gold = the frozen gold of experiments
03/04 (author gold; no experiment 03/04 gold was ever changed). The old sets have no per-item rationale.

Writes old_items.jsonl (402 rows: id, set, domain, type, rule_based, tricky, state, question, options, gold) and
old_lab_gpt-6.1-sol.jsonl (the experiment 03/04 GPT-6.1 Sol annotations of those items, copied unchanged).
experiment 03 has no rule_based flag: its kompletnosc items (K..) state a rule in the question, so rule_based = True
for them and False for the other experiment 03 categories.
usage: python3 build_old_items.py   (standard library only)
"""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
CAT03 = {"R": "reklamacja", "D": "routing", "E": "eskalacja", "K": "kompletnosc", "S": "irytacja", "P": "phishing"}


def read(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def main():
    keep = [r["id"] for r in read(EXP / "08-basal-calibrate" / "labelled_all.jsonl")]
    gold08 = {r["id"]: r["questions"]["q"]["gold"] for r in read(EXP / "08-basal-calibrate" / "labelled_all.jsonl")}
    rows, lab = [], []
    for s, d in (("e03", "03-extended-set"), ("e04", "04-multi-domain")):
        dec = {r["id"]: r for r in read(EXP / d / "decisions.jsonl")}
        ann = {r["id"]: r for r in read(EXP / d / "ann_gpt-6.1-sol.jsonl")}
        for i in keep:
            if i not in dec:
                continue
            it = dec[i]
            fam = CAT03[i[0]] if s == "e03" else it["domain"]
            rb = i.startswith("K") if s == "e03" else bool(it["rule_based"])
            rows.append({"id": i, "set": s, "domain": fam, "type": it["type"], "rule_based": rb,
                         "tricky": bool(it["tricky"]), "state": it["state"], "question": it["question"],
                         "options": it["options"], "gold": it["gold"]})
            lab.append({**ann[i], "domain": fam})
    assert [r["id"] for r in rows] == keep and len(rows) == 402
    for r in rows:  # same gold as experiment 08's basal-calibrate input
        g = gold08[r["id"]]
        exp = ("yes" if r["gold"] == 0 else "no") if r["type"] == "noul" else \
            (r["gold"] if r["type"] == "score" else str(r["gold"]))
        assert g == exp, r["id"]
    (HERE / "old_items.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (HERE / "old_lab_gpt-6.1-sol.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lab))
    print(len(rows), Counter(r["set"] for r in rows), Counter(r["type"] for r in rows),
          "rule", sum(r["rule_based"] for r in rows), "tricky", sum(r["tricky"] for r in rows))


if __name__ == "__main__":
    main()
