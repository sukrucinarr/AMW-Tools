"""Merge the frozen gold with the blind labelers; write the dataset, the agreement tables, the disagreement sheet for
Greg, the basal-calibrate input, and apply Greg's decisions.

Two item sets:
  new  the 852 items of this experiment: gold = writer gold (writer_labels.jsonl, with rationale)
  old  the 402 labelled items of experiments 03 + 04 (old_items.jsonl, from build_old_items.py): gold = their frozen
       author gold; no rationale exists for them
Labelers (blind; see label.py): GPT-6.1 Sol (lab_gpt-6.1-sol.jsonl; for old items the experiment 03/04 annotation,
old_lab_gpt-6.1-sol.jsonl) and Gemini 4 Argon (lab_gemini-4-argon.jsonl, old_lab_gemini-4-argon.jsonl).

Status per item:
  agreed       every labeler gave the gold answer -> gold
  pending      at least one labeler differs (or gave no parsable answer) -> adjudication/disagreements.{md,csv},
               excluded until Greg decides
  adjudicated  disagreement resolved by Greg in adjudication/disagreements.csv (greg_decision = option letter)
  checked      agreed item Greg reviewed in adjudication/greg_sample.csv and marked "ok" (or wrote the gold letter)
  corrected    agreed item where Greg wrote a different letter in greg_sample.csv or in the experiment 10 review of
               confident model errors (../10-calibrate-1254/adjudication/confident_errors.csv) -> that letter is gold
  dropped      Greg wrote "drop" in either CSV -> excluded for good
Nobody but Greg changes a gold: this script only applies what the CSVs say. Every gold that differs from the
frozen one, and every drop, is listed in adjudication/changes.md and in the README between the gold-changes markers.

The disagreement CSV is rewritten on every run but keeps whatever Greg already filled in (merged by id); the sample CSV
is written only by make_greg_sample.py and only read here.

Outputs: dataset.jsonl (new items), old_dataset.jsonl (old items), labelled_ext.jsonl (usable new items) and
labelled_old.jsonl (usable old items) in basal-calibrate format (as ../08-basal-calibrate/build_labelled.py),
agreement.md, adjudication/disagreements.{md,csv}, adjudication/changes.md, README.md gold-changes section.

usage: python3 adjudicate.py   (defaults below; standard library only)
"""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ADJ = HERE / "adjudication"
REVIEW10 = EXP / "10-calibrate-1254" / "adjudication" / "confident_errors.csv"  # Greg's review of confident errors
DECIDED = {"disagreements.csv": "2026-10-19", "greg_sample.csv": "2026-10-19", "confident_errors.csv (exp 10)": "2026-10-19"}
LETTERS = "ABCDEFGHIJ"
USABLE = ("agreed", "adjudicated", "checked", "corrected")
DIS_COLS = ["id", "set", "family", "type", "rule_based", "tricky", "state", "question", "options", "gold_answer",
            "writer_rationale", "gpt_answer", "gpt_reason", "gemini_answer", "gemini_reason", "greg_decision",
            "greg_note"]


def read(p):
    p = Path(p)
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def write(p, rows):
    Path(p).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def is_cert(group):  # basal/calibrate.py is_cert (v2.2.0), as in experiment 08
    return int(hashlib.sha256(group.encode()).hexdigest(), 16) % 10 < 3


def request(it, gold):  # identical to ../08-basal-calibrate/build_labelled.py request()
    t, opts = it["type"], it["options"]
    if t == "noul":
        q = {"type": "noul", "instructions": it["question"], "criteria": {"true": opts[0], "false": opts[1]},
             "gold": "yes" if gold == 0 else "no"}
    else:
        q = {"type": t, "instructions": it["question"], "criteria": {str(k): o for k, o in enumerate(opts)},
             "option_keys": "hide", "gold": gold if t == "score" else str(gold)}
    return {"id": it["id"], "group": it["id"], "family": it["domain"], "state": it["state"], "questions": {"q": q}}


def letter(r, k):
    return "?" if k is None else f"{LETTERS[k]}. {r['options'][k]}"


def read_decisions(path, allow_ok):
    """{id: (decision, note)} from a CSV with greg_decision / greg_note columns; validates the values."""
    out = {}
    if not path.exists():
        return out
    for r in csv.DictReader(open(path, encoding="utf-8")):
        d = (r.get("greg_decision") or "").strip()
        if d:
            out[r["id"]] = (d, (r.get("greg_note") or "").strip())
    for i, (d, _) in out.items():
        u = d.upper()
        if not (u == "DROP" or (allow_ok and u == "OK") or (len(u) == 1 and u in LETTERS)):
            raise SystemExit(f"{path.name} {i}: greg_decision must be an option letter, 'drop'"
                             f"{' or ok' if allow_ok else ''}; got {d!r}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labeler", default="lab_gpt-6.1-sol.jsonl")
    ap.add_argument("--third", default="lab_gemini-4-argon.jsonl")
    ap.add_argument("--old-labeler", default="old_lab_gpt-6.1-sol.jsonl")
    ap.add_argument("--old-third", default="old_lab_gemini-4-argon.jsonl")
    a = ap.parse_args()

    new_items = read(HERE / "items.jsonl")
    wl = {r["id"]: r for r in read(HERE / "writer_labels.jsonl")}
    old_items = read(HERE / "old_items.jsonl")
    labs = {"new": ({r["id"]: r for r in read(HERE / a.labeler)}, {r["id"]: r for r in read(HERE / a.third)}),
            "old": ({r["id"]: r for r in read(HERE / a.old_labeler)}, {r["id"]: r for r in read(HERE / a.old_third)})}
    for name, its in (("new", new_items), ("old", old_items)):
        for lab, f in zip(labs[name], ("GPT", "Gemini")):
            missing = {it["id"] for it in its} - set(lab)
            assert not missing, f"{f} labels missing for {len(missing)} {name} items"

    dis_dec = read_decisions(ADJ / "disagreements.csv", allow_ok=False)
    smp_dec = read_decisions(ADJ / "greg_sample.csv", allow_ok=True)
    rev_dec = read_decisions(REVIEW10, allow_ok=True)
    clash = set(dis_dec) & set(smp_dec)
    assert not clash, f"items decided in both CSVs: {sorted(clash)}"
    src = {i: "greg_sample.csv" for i in smp_dec} | {i: "disagreements.csv" for i in dis_dec}
    for i, (d, note) in rev_dec.items():  # the exp 10 review may revisit agreed items; it must not contradict
        if i in dis_dec:
            raise SystemExit(f"{i} is in disagreements.csv and in {REVIEW10.name}; decide it in one place")
        if i in smp_dec:
            if smp_dec[i][0].upper() != d.upper():
                raise SystemExit(f"{i}: greg_sample.csv says {smp_dec[i][0]!r}, {REVIEW10.name} says {d!r}")
            continue
        smp_dec[i] = (d, note)
        src[i] = "confident_errors.csv (exp 10)"

    rows = []
    for name, its in (("new", new_items), ("old", old_items)):
        gl, ml = labs[name]
        for it in its:
            g, m = gl[it["id"]], ml[it["id"]]
            if name == "new":
                w = wl[it["id"]]
                wg, why, st = w["writer_gold"], w["rationale"], "e09"
            else:
                wg, why, st = it["gold"], None, it["set"]
            base = {k: v for k, v in it.items() if k not in ("gold", "author_gold", "set", "category")}
            rows.append({**base, "set": st, "writer_gold": wg, "writer_rationale": why,
                         "labeler_model": g.get("model_served"), "labeler_answer": g["pred"],
                         "labeler_reason": g.get("justification"),
                         "labeler3_model": m.get("model_served"), "labeler3_answer": m["pred"],
                         "labeler3_reason": m.get("justification")})

    changes = []
    for r in rows:
        k, wg = len(r["options"]), r["writer_gold"]
        consensus = r["labeler_answer"] == wg and r["labeler3_answer"] == wg
        r["status"], r["gold"], r["greg_note"] = ("agreed", wg, None) if consensus else ("pending", None, None)
        if r["id"] in dis_dec:
            d, note = dis_dec[r["id"]]
            if consensus:
                raise SystemExit(f"{r['id']} is in disagreements.csv but all labelers now agree; check the CSV")
            r["greg_note"] = note
            if d.upper() == "DROP":
                r["status"], r["gold"] = "dropped", None
            else:
                r["status"], r["gold"] = "adjudicated", LETTERS.index(d.upper())
        elif r["id"] in smp_dec:
            d, note = smp_dec[r["id"]]
            r["greg_note"] = note
            if not consensus:
                raise SystemExit(f"{r['id']} is in greg_sample.csv but is a disagreement; decide it in "
                                 "disagreements.csv")
            if d.upper() == "DROP":
                r["status"], r["gold"] = "dropped", None
            elif d.upper() == "OK" or LETTERS.index(d.upper()) == wg:
                r["status"] = "checked"
            else:
                r["status"], r["gold"] = "corrected", LETTERS.index(d.upper())
        if r["gold"] is not None and r["gold"] >= k:
            raise SystemExit(f"{r['id']}: decision {LETTERS[r['gold']]} is not an option (only {k})")
        if r["status"] == "dropped" or (r["gold"] is not None and r["gold"] != wg):
            changes.append(r)

    new = [r for r in rows if r["set"] == "e09"]
    old = [r for r in rows if r["set"] != "e09"]
    write(HERE / "dataset.jsonl", new)
    write(HERE / "old_dataset.jsonl", old)
    write(HERE / "labelled_ext.jsonl", [request(r, r["gold"]) for r in new if r["status"] in USABLE])
    write(HERE / "labelled_old.jsonl", [request(r, r["gold"]) for r in old if r["status"] in USABLE])

    # agreement tables -------------------------------------------------------------------------------------------
    def cell(sub, f):
        n = len(sub)
        ag = sum(f(r) for r in sub)
        return f"{ag}/{n} ({100 * ag / n:.1f})" if n else "-"

    pairs = [("writer = GPT", lambda r: r["labeler_answer"] == r["writer_gold"]),
             ("writer = Gemini", lambda r: r["labeler3_answer"] == r["writer_gold"]),
             ("GPT = Gemini", lambda r: r["labeler_answer"] is not None and r["labeler_answer"] == r["labeler3_answer"]),
             ("all three", lambda r: r["labeler_answer"] == r["writer_gold"] == r["labeler3_answer"])]

    def table(sub, key, order):
        g = defaultdict(list)
        for r in sub:
            g[key(r)].append(r)
        out = ["| | n | " + " | ".join(p[0] for p in pairs) + " |", "|---|---|" + "---|" * len(pairs)]
        for k in order:
            if k in g:
                out.append(f"| {k} | {len(g[k])} | " + " | ".join(cell(g[k], f) for _, f in pairs) + " |")
        out.append(f"| **total** | **{len(sub)}** | " + " | ".join(f"**{cell(sub, f)}**" for _, f in pairs) + " |")
        return out

    def section(sub, title, writer_word):
        fams = list(dict.fromkeys(r["domain"] for r in sub))
        return [f"## {title}", "", f"\"writer\" = {writer_word}. Cells: agreeing / n (%).", "",
                "### By question type", ""] + table(sub, lambda r: r["type"], ["noul", "choice", "score"]) + \
               ["", "### By family", ""] + table(sub, lambda r: r["domain"], fams) + \
               ["", "### By flag", ""] + table(sub, lambda r: "tricky" if r["tricky"] else "not tricky",
                                               ["tricky", "not tricky"]) + \
               [""] + table(sub, lambda r: "rule-based" if r["rule_based"] else "no rule", ["rule-based", "no rule"]) + \
               ["", "### Status", "", "| status | n |", "|---|---|"] + \
               [f"| {k} | {v} |" for k, v in sorted(Counter(r["status"] for r in sub).items())] + [""]

    def served(lab):
        return ", ".join(sorted({l.get("model_served") or "?" for l in lab.values()}))

    comb = [(r["questions"]["q"]["type"], is_cert(r["group"]))
            for r in read(HERE / "labelled_old.jsonl") + read(HERE / "labelled_ext.jsonl")]
    md = ["# Label agreement: writer gold vs two blind labelers (experiment 09)", "",
          f"- GPT: new items `{a.labeler}` (served {served(labs['new'][0])}); old items `{a.old_labeler}` "
          f"(experiment 03/04 annotation, served {served(labs['old'][0])}).",
          f"- Gemini: new items `{a.third}` (served {served(labs['new'][1])}); old items `{a.old_third}` "
          f"(served {served(labs['old'][1])}).",
          f"- Unparsed answers: GPT {sum(r['labeler_answer'] is None for r in rows)}, "
          f"Gemini {sum(r['labeler3_answer'] is None for r in rows)}.", "",
          "An item is `pending` (excluded until Greg decides) when either labeler differs from the gold.", ""] + \
        section(new, "New items (experiment 09, 852)", "the writer agent's gold") + \
        section(old, "Old items (experiments 03 + 04, 402)", "the frozen experiment 03/04 author gold") + \
        ["## Usable for basal-calibrate: labelled_old.jsonl + labelled_ext.jsonl", "",
         "Statuses agreed / adjudicated / checked / corrected. Split = basal-calibrate v2.2.0 hash split on `group` "
         "(30% CERT).", "", "| type | total | FIT | CERT |", "|---|---|---|---|"] + \
        [f"| {t} | {sum(1 for x in comb if x[0] == t)} | {sum(1 for x in comb if x == (t, False))} | "
         f"{sum(1 for x in comb if x == (t, True))} |" for t in ("noul", "choice", "score")] + \
        [f"| all | {len(comb)} | {sum(1 for x in comb if not x[1])} | {sum(1 for x in comb if x[1])} |"]
    (HERE / "agreement.md").write_text("\n".join(md) + "\n")

    # disagreement sheet ------------------------------------------------------------------------------------------
    dis = [r for r in rows if r["status"] == "pending" or r["id"] in dis_dec]
    dis.sort(key=lambda r: (r["set"] != "e09", r["domain"], r["id"]))

    def opt_list(r):
        return " / ".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(r["options"]))

    def setname(r):
        return {"e09": "new (exp 09)", "e03": "old (exp 03)", "e04": "old (exp 04)"}[r["set"]]

    n_new = sum(r["set"] == "e09" for r in dis)
    fam_count = Counter(f"{r['domain']} ({'new' if r['set'] == 'e09' else 'old'})" for r in dis)
    dm = ["# Disagreements: gold vs blind labelers (GPT-6.1 Sol, Gemini 4 Argon)", "",
          "Every item where at least one labeler differs from the frozen gold. Pending items are excluded from "
          "`labelled_ext.jsonl` / `labelled_old.jsonl` until resolved. **No gold was changed by anyone but Greg.**", "",
          "To resolve: in `disagreements.csv` fill `greg_decision` with the correct option letter (A, B, ...; the gold "
          "letter confirms the gold) or `drop`, optionally `greg_note`, then run `python3 adjudicate.py`.", "",
          f"Items: {len(dis)} (new {n_new}, old {len(dis) - n_new}); pending "
          f"{sum(r['status'] == 'pending' for r in dis)}.", "",
          "| family | n |", "|---|---|"] + [f"| {k} | {v} |" for k, v in sorted(fam_count.items())] + [""]
    for r in dis:
        flags = ", ".join(x for x in (r["type"], "rule" if r["rule_based"] else "", "tricky" if r["tricky"] else "")
                          if x)
        dec = dis_dec.get(r["id"])
        dm += ["---", "", f"## {r['id']} ({r['domain']}, {setname(r)}, {flags})", "",
               "**Text:**", "", "\n".join("> " + x for x in r["state"].split("\n")), "",
               f"**Question:** {r['question']}", "", "**Options:**", ""] + \
              [f"- {LETTERS[i]}. {o}" for i, o in enumerate(r["options"])] + \
              ["", f"- **Gold ({'writer' if r['set'] == 'e09' else 'author'}):** {letter(r, r['writer_gold'])}"
                   + (f" — {r['writer_rationale']}" if r["writer_rationale"] else " (no rationale recorded)"),
               f"- **GPT-6.1 Sol:** {letter(r, r['labeler_answer'])} — {r['labeler_reason'] or ''}",
               f"- **Gemini 4 Argon:** {letter(r, r['labeler3_answer'])} — {r['labeler3_reason'] or ''}",
               f"- **Greg:** {dec[0] + ((' — ' + dec[1]) if dec[1] else '') if dec else '_pending_'}", ""]
    (ADJ / "disagreements.md").write_text("\n".join(dm) + "\n")
    with open(ADJ / "disagreements.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(DIS_COLS)
        for r in dis:
            d, note = dis_dec.get(r["id"], ("", ""))
            w.writerow([r["id"], r["set"], r["domain"], r["type"], r["rule_based"], r["tricky"], r["state"],
                        r["question"], opt_list(r), letter(r, r["writer_gold"]), r["writer_rationale"] or "",
                        letter(r, r["labeler_answer"]), r["labeler_reason"] or "", letter(r, r["labeler3_answer"]),
                        r["labeler3_reason"] or "", d, note])

    # gold changes ------------------------------------------------------------------------------------------------
    ch = ["| date | id | set | family | frozen gold | new gold | decided by | source | Greg's reason |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in changes:
        s = src[r["id"]]
        ch.append(f"| {DECIDED[s]} | {r['id']} | {r['set']} | {r['domain']} | {letter(r, r['writer_gold'])} | "
                  f"{'dropped' if r['status'] == 'dropped' else letter(r, r['gold'])} | Greg | {s} | "
                  f"{r['greg_note'] or ''} |")
    body = (f"{len(changes)} gold change(s) or drop(s) from Greg's decisions "
            f"(new {sum(r['set'] == 'e09' for r in changes)}, old {sum(r['set'] != 'e09' for r in changes)}); "
            f"Greg-checked unchanged: {sum(r['status'] == 'checked' for r in rows)}; "
            f"adjudicated keeping the gold: {sum(r['status'] == 'adjudicated' and r['gold'] == r['writer_gold'] for r in rows)}; "
            f"pending: {sum(r['status'] == 'pending' for r in rows)}.")
    block = body + ("\n\n" + "\n".join(ch) if changes else "\n\nNo gold has been changed.")
    (ADJ / "changes.md").write_text("# Gold changes (written by adjudicate.py from Greg's decisions)\n\n" + block + "\n")
    readme = HERE / "README.md"
    txt = readme.read_text()
    pat = re.compile(r"(<!-- gold-changes:start -->\n).*?(\n<!-- gold-changes:end -->)", re.S)
    if pat.search(txt):
        readme.write_text(pat.sub(lambda m: m.group(1) + block + m.group(2), txt))
    print("\n".join(md[:5]))
    print(f"disagreements: {len(dis)} (new {n_new}, old {len(dis) - n_new}); changes {len(changes)}")
    print(Counter(r["status"] for r in rows))


if __name__ == "__main__":
    main()
