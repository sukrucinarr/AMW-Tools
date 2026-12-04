"""Build items.jsonl for experiment 09: new Polish typed decisions written to extend experiments 03 + 04.

Sources: dataset_src/<family>.py, variable ITEMS (one dict per item, written by Claude-based writer agents following
dataset_src/SPEC.txt). Each item carries the writer's gold and a one-line rationale. The rationale is kept out of
items.jsonl (it goes to writer_labels.jsonl) so that no model run on items.jsonl can see it.

Checks: required fields and types, gold in range, ASCII keys, fixed question/options for the six customer-service
categories (as in experiment 03), weekday-date consistency ("poniedziałek, 2026-11-16"), fictional e-mail domains,
id prefix and uniqueness.

usage: python3 build_items.py                  validate all families, write items.jsonl + writer_labels.jsonl
       python3 build_items.py --check hr       validate one family only, write nothing
"""
import argparse
import datetime as dt
import importlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from dataset_src import _common as C  # noqa: E402

# family -> (id prefix, planned n, planned types)
FAMILIES = {
    "reklamacja": ("REK", 50, "noul"), "routing": ("ROU", 70, "choice"), "eskalacja": ("ESK", 50, "noul"),
    "kompletnosc": ("KOM", 50, "noul"), "irytacja": ("IRY", 50, "choice"), "phishing": ("PHI", 50, "noul"),
    "administracja": ("ADM", 36, "mixed"), "kancelaria": ("KAN", 36, "mixed"), "hr": ("HR", 36, "mixed"),
    "przychodnia": ("PRZ", 36, "mixed"), "ubezpieczenia": ("UBZ", 36, "mixed"), "bank_aml": ("BNK", 36, "mixed"),
    "logistyka": ("LOG", 36, "mixed"), "it_security": ("ITS", 36, "mixed"), "produkcja": ("PRD", 36, "mixed"),
    "uczelnia": ("UCZ", 36, "mixed"), "wspolnota": ("WSP", 36, "mixed"), "moderacja": ("MOD", 36, "mixed"),
    "cyberbezpieczenstwo": ("CYB", 100, "mixed"),  # added on Greg's request: 50 noul + 50 choice
}
CS = {"reklamacja": (C.Q_R, C.O_R), "routing": (C.Q_D, C.O_D), "eskalacja": (C.Q_E, C.O_E),
      "irytacja": (C.Q_S, C.O_S), "phishing": (C.Q_P, C.O_P)}
CS_KEYS = {"routing": C.K_D, "irytacja": C.K_S}
FIELDS = {"id", "type", "rule_based", "tricky", "state", "question", "options", "gold", "rationale"}
KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
WD_FORMS = {"poniedziałek": 0, "wtorek": 1, "środa": 2, "środę": 2, "czwartek": 3, "piątek": 4, "sobota": 5,
            "sobotę": 5, "niedziela": 6, "niedzielę": 6}
DATE_RE = re.compile(r"(" + "|".join(sorted(WD_FORMS, key=len, reverse=True)) + r")\)?,?\s*\(?(\d{4}-\d{2}-\d{2})",
                     re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+\.)+([a-z]{2,})", re.I)
OK_TLD = {"example", "test", "invalid"}


def check_dates(it):
    errs = []
    for txt in (it["state"], it["question"]):
        for wd, d in DATE_RE.findall(txt):
            try:
                real = dt.date.fromisoformat(d).weekday()
            except ValueError:
                errs.append(f"bad date {d}")
                continue
            if WD_FORMS[wd.lower()] != real:
                errs.append(f"{wd} {d} is really {WEEKDAYS[real]}")
    return errs


def load_family(fam):
    prefix, _, _ = FAMILIES[fam]
    mod = importlib.import_module(f"dataset_src.{fam}")
    items, problems = [], []
    for raw in mod.ITEMS:
        it = dict(raw)
        iid = it.get("id", "?")
        missing = FIELDS - set(it)
        if missing:
            problems.append(f"{iid}: missing {missing}")
            continue
        t, opts = it["type"], it["options"]
        p = []
        if not re.fullmatch(prefix + r"-\d{3}", iid):
            p.append(f"id must look like {prefix}-001")
        if t not in ("noul", "choice", "score"):
            p.append(f"bad type {t}")
        if not (isinstance(it["gold"], int) and 0 <= it["gold"] < len(opts)):
            p.append("bad gold")
        if not (isinstance(it["rule_based"], bool) and isinstance(it["tricky"], bool)):
            p.append("flags must be bool")
        if t == "noul":
            if len(opts) != 2:
                p.append("noul needs [yes, no]")
            it["keys"] = ["true", "false"]
        else:
            if fam in CS_KEYS and "keys" not in it:
                it["keys"] = CS_KEYS[fam]
            keys = it.get("keys")
            if not (3 <= len(opts) <= 6):
                p.append(f"{t} needs 3-6 options")
            if not (keys and len(keys) == len(opts) and len(set(keys)) == len(keys)
                    and all(KEY_RE.match(k) for k in keys)):
                p.append("keys must be distinct ascii slugs, one per option")
        if len(set(opts)) != len(opts):
            p.append("duplicate options")
        if not (it["state"].strip() and it["question"].strip() and str(it["rationale"]).strip()):
            p.append("empty state/question/rationale")
        if fam in CS:
            q, o = CS[fam]
            if it["question"] != q or opts != o:
                p.append("customer-service items must use the exact exp03 question and options")
        if fam == "kompletnosc":
            if not it["question"].startswith(C.Q_K) or opts != C.O_K or t != "noul" or not it["rule_based"]:
                p.append("kompletnosc: question must start with Q_K, options O_K, noul, rule_based=True")
        p += check_dates(it)
        for m in EMAIL_RE.finditer(it["state"] + " " + it["question"]):
            if m.group(2).lower() not in OK_TLD:
                p.append(f"e-mail with real-looking TLD: {m.group(0)}")
        if p:
            problems.append(f"{iid}: " + "; ".join(p))
        it["domain"] = fam
        it["author_gold"] = it["gold"]
        items.append(it)
    return items, problems


def stats(items):
    print(f"n={len(items)}")
    for fam in FAMILIES:
        ds = [it for it in items if it["domain"] == fam]
        if not ds:
            continue
        ty = Counter(it["type"] for it in ds)
        nb = Counter(it["gold"] for it in ds if it["type"] == "noul")
        cg = Counter(it["gold"] for it in ds if it["type"] != "noul")
        print(f"{fam:14s} n={len(ds):3d}/{FAMILIES[fam][1]} noul={ty['noul']:3d} (yes {nb[0]} / no {nb[1]}) "
              f"choice={ty['choice']:3d} score={ty['score']:2d} rule={sum(it['rule_based'] for it in ds):2d} "
              f"tricky={sum(it['tricky'] for it in ds):2d} choice/score gold idx={dict(sorted(cg.items()))}")
    ty = Counter(it["type"] for it in items)
    print("types:", dict(ty), "rule_based:", sum(it["rule_based"] for it in items),
          "tricky:", sum(it["tricky"] for it in items))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", default=None)
    a = ap.parse_args()
    fams = [a.check] if a.check else list(FAMILIES)
    items, problems = [], []
    for f in fams:
        i, p = load_family(f)
        items += i
        problems += p
    dup = [k for k, v in Counter(it["id"] for it in items).items() if v > 1]
    if dup:
        problems.append(f"duplicate ids {dup}")
    dstate = [k[:60] for k, v in Counter(it["state"] for it in items).items() if v > 1]
    if dstate:
        problems.append(f"identical states (give each item its own state): {dstate}")
    stats(items)
    if problems:
        print(f"\n{len(problems)} PROBLEMS:")
        print("\n".join(problems))
        sys.exit(1)
    print("OK")
    if a.check:
        return
    order = ["id", "domain", "type", "rule_based", "tricky", "state", "question", "options", "keys", "gold",
             "author_gold"]
    (HERE / "items.jsonl").write_text("".join(json.dumps({k: it[k] for k in order}, ensure_ascii=False) + "\n"
                                              for it in items))
    (HERE / "writer_labels.jsonl").write_text("".join(json.dumps(
        {"id": it["id"], "writer_gold": it["gold"], "writer_answer": it["options"][it["gold"]],
         "rationale": it["rationale"]}, ensure_ascii=False) + "\n" for it in items))
    print("wrote items.jsonl, writer_labels.jsonl")


if __name__ == "__main__":
    main()
