"""Greg's human review sample of the new items: adjudication/greg_sample.md (to read) and greg_sample.csv (to fill).

Strata, drawn in this order from the new items whose gold every labeler confirmed (status "agreed" in dataset.jsonl,
so nothing overlaps the disagreement list), without duplicates:
  1. time rules (15): rule-based cyberbezpieczenstwo and kompletnosc items whose rule sets a time window in the
     question: all with the RODO art. 33-style 72-hour window (up to 6), the NIS2-style 24-hour early warning (up to
     4), the rest other day / hour deadlines from both families
  2. tricky (15): tricky items, round-robin over families in a shuffled order
  3. random (30): uniform from the remaining agreed new items
SEED fixes every draw; it is recorded in the md header. Run after adjudicate.py. The CSV is never overwritten
(Greg's decisions live there); pass --force only to rebuild an untouched sample.

Greg fills greg_decision in greg_sample.csv: "ok" (gold is right), the correct option letter, or "drop"; optional
greg_note. Then `python3 adjudicate.py` applies it (status checked / corrected / dropped).
usage: python3 make_greg_sample.py [--force]
"""
import argparse
import csv
import json
import random
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADJ = HERE / "adjudication"
LETTERS = "ABCDEFGHIJ"
SEED = 20261019
N_RULE, N_TRICKY, N_RANDOM = 15, 15, 30
TYPE_PL = {"noul": "tak/nie", "choice": "wybór", "score": "skala"}
TIME_WINDOW = re.compile(r"\b\d+\s*(godzin|godz\.|h\b|dni|dnia|minut)|w ciągu|nie później niż|przed upływem|termin",
                         re.I)


def read(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    csv_path = ADJ / "greg_sample.csv"
    if csv_path.exists() and not a.force:
        raise SystemExit(f"{csv_path} exists (it may hold Greg's decisions); use --force only if it is untouched")
    rows = read(HERE / "dataset.jsonl")
    pool = sorted((r for r in rows if r["status"] == "agreed"), key=lambda r: r["id"])
    rng = random.Random(SEED)
    taken = set()

    # 1. time rules
    rule = [r for r in pool if r["rule_based"] and r["domain"] in ("cyberbezpieczenstwo", "kompletnosc")]
    h72 = [r for r in rule if re.search(r"72\s*godz", r["question"])]
    h24 = [r for r in rule if re.search(r"24\s*godz", r["question"]) and r not in h72]
    other = [r for r in rule if r not in h72 and r not in h24 and TIME_WINDOW.search(r["question"])]
    pick = rng.sample(h72, min(6, len(h72))) + rng.sample(h24, min(4, len(h24)))
    rest = N_RULE - len(pick)
    oc = [r for r in other if r["domain"] == "cyberbezpieczenstwo"]
    ok = [r for r in other if r["domain"] == "kompletnosc"]
    n_oc = min(len(oc), rest // 2)
    pick += rng.sample(oc, n_oc) + rng.sample(ok, min(len(ok), rest - n_oc))
    sub = {}
    for r in pick:
        sub[r["id"]] = ("72 h (RODO art. 33)" if r in h72 else "24 h (NIS2)" if r in h24 else "inny termin")
    strata = [("Reguły z terminami (72 h / 24 h / inne)", sorted(pick, key=lambda r: r["id"]))]
    taken |= {r["id"] for r in pick}

    # 2. tricky, round-robin over families
    by_fam = defaultdict(list)
    for r in pool:
        if r["tricky"] and r["id"] not in taken:
            by_fam[r["domain"]].append(r)
    fams = sorted(by_fam)
    rng.shuffle(fams)
    for f in fams:
        rng.shuffle(by_fam[f])
    tricky = []
    while len(tricky) < N_TRICKY and any(by_fam.values()):
        for f in fams:
            if by_fam[f] and len(tricky) < N_TRICKY:
                tricky.append(by_fam[f].pop())
    strata.append(("Pozycje podchwytliwe (tricky)", sorted(tricky, key=lambda r: r["id"])))
    taken |= {r["id"] for r in tricky}

    # 3. random
    rnd = rng.sample([r for r in pool if r["id"] not in taken], N_RANDOM)
    strata.append(("Losowe pozycje", sorted(rnd, key=lambda r: r["id"])))

    total = sum(len(s) for _, s in strata)
    sub_counts = defaultdict(int)
    for v in sub.values():
        sub_counts[v] += 1
    md = ["# Próbka do przeglądu przez Grega (eksperyment 09)", "",
          f"{total} pozycji z 852 nowych, wszystkie z etykietą potwierdzoną przez obu niezależnych anotatorów "
          "(GPT-6.1 Sol i Gemini 4 Argon), więc żadna nie powtarza się z listą rozbieżności "
          "(`disagreements.md`).", "",
          f"Losowanie: `make_greg_sample.py`, ziarno (seed) **{SEED}**. Skład: "
          + "; ".join(f"{name}: {len(s)}" for name, s in strata)
          + f" (w tym {', '.join(f'{k}: {v}' for k, v in sub_counts.items())}).", "",
          "**Jak oceniać.** Przeczytaj treść, pytanie i opcje, zdecyduj sam, a dopiero potem porównaj z odpowiedzią "
          "w zbiorze. Uzasadnienie autora jest schowane pod „Uzasadnienie”, żeby nie sugerowało odpowiedzi.", "",
          "**Gdzie wpisać decyzję.** Do `greg_sample.csv`, kolumna `greg_decision`: `ok` (odpowiedź poprawna), "
          "litera poprawnej opcji (np. `B`) albo `drop` (pozycja niejednoznaczna, do usunięcia); "
          "`greg_note` na uwagi. Potem `python3 adjudicate.py`: poprawione odpowiedzi trafiają do "
          "`labelled_ext.jsonl`, a zmiana jest odnotowana w `changes.md` i w README. "
          "Linie „Decyzja Grega” poniżej służą do notatek przy czytaniu.", ""]
    csv_rows = []
    n = 0
    for name, items in strata:
        md += ["", f"## {name} ({len(items)})", ""]
        for r in items:
            n += 1
            flags = [TYPE_PL[r["type"]]] + (["reguła"] if r["rule_based"] else []) + \
                    (["podchwytliwa"] if r["tricky"] else []) + ([sub[r["id"]]] if r["id"] in sub else [])
            g = r["gold"]
            md += ["---", "", f"### {n}. {r['id']} · {r['domain']} · {', '.join(flags)}", "",
                   "**Treść:**", "", "\n".join("> " + (x if x.strip() else "") for x in r["state"].split("\n")), "",
                   f"**Pytanie:** {r['question']}", "", "**Opcje:**", ""] + \
                  [f"- {LETTERS[i]}. {o}" for i, o in enumerate(r["options"])] + \
                  ["", f"**Odpowiedź w zbiorze:** {LETTERS[g]}. {r['options'][g]}", "",
                   "Decyzja Grega: [ ] OK  [ ] błąd → poprawna odpowiedź: ____  uwaga: ____", "",
                   "<details><summary>Uzasadnienie (otwórz po decyzji)</summary>", "",
                   f"- Autor: {r['writer_rationale']}",
                   f"- GPT-6.1 Sol: {LETTERS[r['labeler_answer']]} — {r['labeler_reason']}",
                   f"- Gemini 4 Argon: {LETTERS[r['labeler3_answer']]} — {r['labeler3_reason']}", "",
                   "</details>", ""]
            csv_rows.append([n, r["id"], name, sub.get(r["id"], ""), r["domain"], r["type"], r["rule_based"],
                             r["tricky"], r["state"], r["question"],
                             " / ".join(f"{LETTERS[i]}. {o}" for i, o in enumerate(r["options"])),
                             f"{LETTERS[g]}. {r['options'][g]}", r["writer_rationale"], "", ""])
    (ADJ / "greg_sample.md").write_text("\n".join(md) + "\n")
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["nr", "id", "stratum", "time_rule", "family", "type", "rule_based", "tricky", "state", "question",
                    "options", "gold_answer", "writer_rationale", "greg_decision", "greg_note"])
        w.writerows(csv_rows)
    print(f"{total} items:", "; ".join(f"{name}: {len(s)}" for name, s in strata), dict(sub_counts))


if __name__ == "__main__":
    main()
