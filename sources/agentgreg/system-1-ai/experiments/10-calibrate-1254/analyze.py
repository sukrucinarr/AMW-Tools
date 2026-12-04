"""Experiment 10 analysis: basal-calibrate (basal v2.2.0) on the 1,254 decisions, from the rows files of run_fit.sh,
plus held-out checks and the Jev 1.13 reference. No model is loaded.

Everything reuses basal/calibrate.py's own functions (fit, served, ece, threshold, cp_upper) and basal/server.py's
certified(), as in ../08-basal-calibrate/analyze.py. A "fit" is always the tool's fit() with its FIT / CERT split
replaced where stated: temperatures and per-type thresholds come from FIT only; the held-out part is never used for
fitting. "Automated" = decisions at or above their type's certified threshold (a type without one defers), as
basal-serve's act / max_error does.

  1. tool split (SHA-256 of group, 30% CERT): shipped vs fitted, temperatures, ECE, certified types, automated / errors
  2. held-out checks of the fitted thresholds: new -> old, old -> new, random 50/50 by group (3 seeds, both halves),
     5-fold cross-fit by group (3 seeds; every item held out once per seed); realised error among automated decisions
     with a two-sided 95% Clopper-Pearson interval, coverage, and the shipped file on the same held-out items
  3. family / rule-based / tricky slices on held-out decisions (5-fold cross-fit), cyberbezpieczenstwo in detail
  4. Jev 1.13 (order 1, raw System One endpoint) on the same held-out parts: accuracy, ECE, coverage at the threshold
     the same method fits on the same FIT part, at a threshold matched to basal's realised error (chosen on the
     held-out part itself: optimistic for Jev), and at 0.913
Gold: always the current labelled_all.jsonl (build_labelled.py, after Greg's decisions), not the gold copied into the
rows files or the Jev raw files when the models ran. The only difference is D22 (gold B -> D, Greg 2026-10-19).

usage: ~/basal-bench-env/bin/python analyze.py > analysis_out.txt
"""
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import basal.calibrate as bc
from basal.server import certified

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
MODELS = ["basal-omni-1.0-max", "basal-omni-1.0-mini", "basal-2.0-max", "basal-2.0-4.5B", "basal-2.0-mini"]
TYPES = ("noul", "choice", "score")
RISKS = (0.01, 0.05)
IDX = {r["id"]: r for r in csv.DictReader(open(HERE / "items_index.csv"))}
SEEDS = (0, 1, 2)
OUT = {}


def gold_index(q, keys):
    """Gold of a labelled question as an index into the row's option keys (as basal-calibrate's raw_rows())."""
    g = q["gold"]
    if q["type"] == "noul":
        return 0 if str(g).lower() in ("yes", "true") else 1
    if q["type"] == "score":
        return int(g)
    return list(keys).index(str(g))


LABELS = {r["id"]: r["questions"]["q"] for r in (json.loads(x) for x in open(HERE / "labelled_all.jsonl") if x.strip())}
REGOLD = {}  # source -> ids whose saved gold differs from labelled_all.jsonl


def regold(rows, source):
    """Set each row's gold from labelled_all.jsonl; record which ids changed."""
    for r in rows:
        q = LABELS[r["group"]]
        g = gold_index(q, r.get("keys") or list(q["criteria"]))
        if g != r["gold"]:
            REGOLD.setdefault(source, []).append(f"{r['group']} {r['gold']}->{g}")
            r["gold"] = g
    return rows


# ---------------------------------------------------------------- helpers
def read_jsonl(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def load_rows(model):
    p = HERE / "rows" / f"rows_{model}.jsonl"
    if not p.exists():
        return None, None, None
    lines = p.read_text().splitlines()
    head = json.loads(lines[0])
    rows = regold([json.loads(x) for x in lines[1:] if x.strip()], model)
    shipped = json.loads(Path(head["baseline"]).read_text()) if head.get("baseline") else {}
    return head, rows, shipped


def jev_rows():
    """Jev 1.13 order-1 probabilities as basal-calibrate rows (prim, gold, group, family, p)."""
    by = {}
    for f in (EXP / "03-extended-set" / "raw_jev-1.13.jsonl", EXP / "04-multi-domain" / "raw_jev-1.13.jsonl"):
        for r in read_jsonl(f):
            if r["id"] in IDX and r["probs_per_order"][0] is not None:
                by[r["id"]] = (r["probs_per_order"][0], r["gold"])
    p = HERE / "raw_jev-1.13_new.jsonl"
    for r in (read_jsonl(p) if p.exists() else []):
        if r["probs"] is not None:
            by[r["id"]] = (r["probs"], r["gold"])
    rows = []
    for i, x in IDX.items():
        if i in by:
            probs, gold = by[i]
            rows.append(dict(prim=x["type"], gold=gold, group=i, family=x["family"], p=probs))
    return regold(rows, "jev-1.13")


def temps_of(cal):
    return cal.get("temperature_per_prim", {}), cal.get("temperature_per_bucket", {})


def as_served(rows, cal):
    T, B = temps_of(cal)
    return [(c, ok, r) for r, (c, ok) in zip(rows, bc.served(rows, T, B))]


def ece_t(cs, t=None):
    xs = [(c, ok) for c, ok, r in cs if t is None or r["prim"] == t]
    return bc.ece(xs) if xs else None


def auto_mask(cs, cal, risk):
    return [(thr := certified(cal, risk, r["prim"])) is not None and c >= thr for c, ok, r in cs]


def automated(cs, cal, risk):
    acc = [ok for (c, ok, r), m in zip(cs, auto_mask(cs, cal, risk)) if m]
    return len(acc), len(acc) - sum(acc), len(cs)


def cp2(e, n):
    """Two-sided 95% Clopper-Pearson interval of e errors in n."""
    if n == 0:
        return None, None
    lo = 0.0 if e == 0 else 1 - bc.cp_upper(n - e, n, 0.025)
    hi = 1.0 if e == n else bc.cp_upper(e, n, 0.025)
    return lo, hi


def fmt_err(a, e):
    if a == 0:
        return "0 automated"
    lo, hi = cp2(e, a)
    return f"{e}/{a} = {100 * e / a:.2f}% [{100 * lo:.2f}-{100 * hi:.2f}]"


def f3(x):
    return "-" if x is None else f"{x:.3f}"


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def cert_types(cal, risk):
    per = ((cal.get("thresholds") or {}).get(str(float(risk))) or {}).get("per_type") or {}
    return ",".join(t for t in TYPES if (per.get(t) or {}).get("confidence") is not None) or "none"


def thr_str(cal, risk):
    per = ((cal.get("thresholds") or {}).get(str(float(risk))) or {}).get("per_type") or {}
    return "; ".join(f"{t} {x['confidence']:.4f}" if x.get("confidence") is not None else f"{t}: none"
                     for t, x in per.items())


def fit_with(rows, shipped, fmt, cert=None, targets=RISKS, min_family=30):
    orig = bc.is_cert
    if cert is not None:
        bc.is_cert = cert
    try:
        return bc.fit(rows, shipped, list(targets), 50, fmt, min_family, bc.REFERENCE["basal-1.5"], 30, bc.MIN_BLEND)
    finally:
        bc.is_cert = orig


def splits():
    """name -> list of held-out id sets (each fit uses the complement as FIT)."""
    ids = sorted(IDX)
    old = {i for i in ids if IDX[i]["set"] in ("e03", "e04")}
    new = set(ids) - old
    out = {"tool CERT (hash 30%)": [{i for i in ids if bc.is_cert(i)}],
           "fit new -> held-out old": [old], "fit old -> held-out new": [new]}
    for s in SEEDS:
        sh = ids[:]
        random.Random(1000 + s).shuffle(sh)
        a = set(sh[: len(sh) // 2])
        out[f"random 50/50 seed {s}"] = [a, set(ids) - a]
    for s in SEEDS:
        sh = ids[:]
        random.Random(2000 + s).shuffle(sh)
        out[f"5-fold seed {s}"] = [set(sh[k::5]) for k in range(5)]
    return out


def heldout_eval(rows, shipped, fmt, held_sets):
    """For each held-out set: fit on the rest, evaluate on it. Returns per-row held-out records (conf as served by the
    fitted file, correct, automated at each risk) for the rows covered, and the fitted files."""
    recs, cals = {}, []
    for h in held_sets:
        cal, _ = fit_with(rows, shipped, fmt, cert=lambda g, h=h: g in h)
        cals.append(cal)
        held = [r for r in rows if r["group"] in h]
        cs = as_served(held, cal)
        masks = {k: auto_mask(cs, cal, k) for k in RISKS}
        for j, (c, ok, r) in enumerate(cs):
            recs[r["group"]] = dict(conf=c, ok=ok, prim=r["prim"], **{f"auto{k}": masks[k][j] for k in RISKS})
    return recs, cals


def summarise(recs, ids, risk):
    xs = [recs[i] for i in ids if i in recs]
    acc = [x["ok"] for x in xs if x[f"auto{risk}"]]
    return len(acc), len(acc) - sum(acc), len(xs)


# ---------------------------------------------------------------- 1. tool split
def section_tool():
    print("## 1. Tool split: shipped file as served vs basal-calibrate fit (1,254 items, one option order)\n")
    print("CERT = 30% by SHA-256 of group (379: 191 noul, 163 choice, 25 score); FIT = 875 (462 / 371 / 42).")
    print("ECE: the tool's ece() (10 bins, top answer) on CERT as served (choice with its bucket temperature).\n")
    hdr = ("| model | acc all / old / new | file | T noul / choice(2-10) / score | ECE CERT noul / choice / score / all | "
           "certified 1% / 5% | 1%: automated CERT (err) | 5%: automated CERT (err) | thresholds 1% | thresholds 5% |")
    print(hdr)
    print("|---" * (hdr.count("|") - 1) + "|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        cal, rep = fit_with(rows, shipped, head["fmt"])
        (HERE / "cal").mkdir(exist_ok=True)
        cert = [r for r in rows if bc.is_cert(r["group"])]
        acc = lambda rs: sum(ok for _, ok, _ in as_served(rs, {})) / len(rs)
        a_old = acc([r for r in rows if IDX[r["group"]]["set"] != "new"])
        a_new = acc([r for r in rows if IDX[r["group"]]["set"] == "new"])
        o = OUT.setdefault(m, {})
        o.update(n=len(rows), accuracy=acc(rows), acc_old=a_old, acc_new=a_new, revision=head.get("baseline"))
        o["no_threshold_reasons"] = {str(k): {t: x.get("reason") for t, x in
                                              (cal["thresholds"][str(float(k))]["per_type"]).items() if x.get("reason")}
                                     for k in RISKS}
        for name, c in (("shipped", shipped), ("fitted", cal)):
            cs = as_served(cert, c)
            T, B = temps_of(c)
            chT = (B.get("choice") or {}).get("2-10", T.get("choice"))
            eces = [ece_t(cs, t) for t in TYPES] + [ece_t(cs)]
            a1, a5 = automated(cs, c, 0.01), automated(cs, c, 0.05)
            print(f"| {m} | {pct(acc(rows))} / {pct(a_old)} / {pct(a_new)} | {name} | {f3(T.get('noul'))} / {f3(chT)} / "
                  f"{f3(T.get('score'))} | {' / '.join(f3(x) for x in eces)} | {cert_types(c, 0.01)} / "
                  f"{cert_types(c, 0.05)} | {pct(a1[0] / a1[2])} ({a1[1]}/{a1[0]}) | {pct(a5[0] / a5[2])} ({a5[1]}/{a5[0]}) "
                  f"| {thr_str(c, 0.01)} | {thr_str(c, 0.05)} |")
            o[name] = dict(T=dict(noul=T.get("noul"), choice=chT, score=T.get("score")),
                           ece_cert=dict(zip(list(TYPES) + ["all"], eces)), auto_cert={"0.01": a1, "0.05": a5},
                           certified={"0.01": cert_types(c, 0.01), "0.05": cert_types(c, 0.05)},
                           thresholds={"0.01": thr_str(c, 0.01), "0.05": thr_str(c, 0.05)})
        o["tool_report_types"] = {t: dict(ece_shipped=r["ece_shipped"], ece=r["ece"], source=r["source"])
                                  for t, r in rep["types"].items()}
        o["lofo_pooled"] = {t: g.get("pooled") for t, g in rep["gates"]["ece_lofo"].items()}
    print("\nWhy a type has no threshold (fitted file, tool split):\n")
    for m in MODELS:
        if m in OUT:
            for k, v in OUT[m]["no_threshold_reasons"].items():
                for t, why in v.items():
                    print(f"- {m} {k} {t}: {why}")
    print("\n### Shipped file as served on all 1,254 (no fitting: fully out of sample)\n")
    print("| model | 1%: automated (share) | 1%: errors [95% CI] | 5%: automated (share) | 5%: errors [95% CI] | "
          "1% on old 402 | 1% on new 852 |")
    print("|---|---|---|---|---|---|---|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        cs = as_served(rows, shipped)
        r = {}
        for k in RISKS:
            a, e, n = automated(cs, shipped, k)
            r[k] = (a, e, n)
        old = [x for x in cs if IDX[x[2]["group"]]["set"] != "new"]
        new = [x for x in cs if IDX[x[2]["group"]]["set"] == "new"]
        ao, eo, no = automated(old, shipped, 0.01)
        an, en, nn = automated(new, shipped, 0.01)
        print(f"| {m} | {r[0.01][0]} ({pct(r[0.01][0] / r[0.01][2])}) | {fmt_err(r[0.01][0], r[0.01][1])} | "
              f"{r[0.05][0]} ({pct(r[0.05][0] / r[0.05][2])}) | {fmt_err(r[0.05][0], r[0.05][1])} | "
              f"{fmt_err(ao, eo)} | {fmt_err(an, en)} |")
        OUT[m]["shipped_all"] = {str(k): r[k] for k in RISKS}


# ---------------------------------------------------------------- 2. held-out
def section_heldout():
    print("\n## 2. Held-out checks of the fitted thresholds\n")
    print("Each fit: basal-calibrate's fit() with FIT = everything outside the held-out part (temperatures and per-type")
    print("thresholds from FIT only). Error = errors / automated decisions on the held-out part, two-sided 95%")
    print("Clopper-Pearson interval. Random 50/50: both halves held out in turn (pooled = every item once).")
    print("5-fold: every item held out once, fitted on the other 80%. Shipped = the shipped file on the same items.\n")
    sp = splits()
    hdr = ("| model | split | held-out n | file | certified 1% (per fit) | 1%: automated (cov) | 1%: error [95% CI] | "
           "certified 5% (per fit) | 5%: automated (cov) | 5%: error [95% CI] |")
    print(hdr)
    print("|---" * (hdr.count("|") - 1) + "|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        OUT[m]["heldout"] = {}
        cs_sh = {r["group"]: x for r, x in zip(rows, as_served(rows, shipped))}
        for name, held_sets in sp.items():
            recs, cals = heldout_eval(rows, shipped, head["fmt"], held_sets)
            ids = set().union(*held_sets)
            res = {}
            for k in RISKS:
                res[k] = summarise(recs, ids, k)
            c1 = " or ".join(sorted({cert_types(c, 0.01) for c in cals}))
            c5 = " or ".join(sorted({cert_types(c, 0.05) for c in cals}))
            print(f"| {m} | {name} | {len(ids)} | fitted | {c1} | {res[0.01][0]} ({pct(res[0.01][0] / res[0.01][2])}) | "
                  f"{fmt_err(res[0.01][0], res[0.01][1])} | {c5} | {res[0.05][0]} ({pct(res[0.05][0] / res[0.05][2])}) | "
                  f"{fmt_err(res[0.05][0], res[0.05][1])} |")
            sh = [cs_sh[i] for i in ids]
            s = {k: automated(sh, shipped, k) for k in RISKS}
            print(f"| | | | shipped | {cert_types(shipped, 0.01)} | {s[0.01][0]} ({pct(s[0.01][0] / s[0.01][2])}) | "
                  f"{fmt_err(s[0.01][0], s[0.01][1])} | {cert_types(shipped, 0.05)} | {s[0.05][0]} "
                  f"({pct(s[0.05][0] / s[0.05][2])}) | {fmt_err(s[0.05][0], s[0.05][1])} |")
            per_fit = []
            for h, c in zip(held_sets, cals):
                pf = {}
                for k in RISKS:
                    pf[str(k)] = dict(certified=cert_types(c, k), thresholds=thr_str(c, k),
                                      auto_err_n=summarise(recs, h, k))
                pf["T"] = {t: v for t, v in temps_of(c)[0].items()}
                pf["T_choice_2_10"] = (temps_of(c)[1].get("choice") or {}).get("2-10")
                per_fit.append(pf)
            OUT[m]["heldout"][name] = dict(n=len(ids), fitted={str(k): res[k] for k in RISKS},
                                           shipped={str(k): s[k] for k in RISKS}, per_fit=per_fit)
            if name == "5-fold seed 0":
                OUT[m]["_recs5"] = recs
    print("\n### Per-fit detail (thresholds, held-out automated / errors per fit)\n")
    for m in MODELS:
        if "heldout" not in OUT.get(m, {}):
            continue
        for name, v in OUT[m]["heldout"].items():
            for j, pf in enumerate(v["per_fit"]):
                print(f"- {m} | {name} | fit {j}: T {json.dumps({k: round(x, 3) for k, x in pf['T'].items()})} "
                      f"choice(2-10) {f3(pf['T_choice_2_10'])} | 1%: {pf['0.01']['thresholds']} -> "
                      f"{pf['0.01']['auto_err_n']} | 5%: {pf['0.05']['thresholds']} -> {pf['0.05']['auto_err_n']}")


# ---------------------------------------------------------------- 3. slices
def section_slices():
    print("\n## 3. Slices of held-out decisions (5-fold cross-fit, seed 0; every item held out once)\n")
    print("acc = top-answer accuracy; 1% / 5%: automated (coverage), errors among them.\n")
    groups = {}
    for i, x in IDX.items():
        groups.setdefault(("family", x["family"]), set()).add(i)
        groups.setdefault(("rule_based", x["rule_based"]), set()).add(i)
        groups.setdefault(("tricky", x["tricky"]), set()).add(i)
        groups.setdefault(("type", x["type"]), set()).add(i)
        groups.setdefault(("set", "old" if x["set"] != "new" else "new"), set()).add(i)
        if x["family"] == "cyberbezpieczenstwo":
            groups.setdefault(("cyber", f"{x['type']} rule={x['rule_based']}"), set()).add(i)
            groups.setdefault(("cyber", f"{x['type']}"), set()).add(i)
    print("| model | slice | n | acc | 1%: automated (cov) | 1%: errors | 5%: automated (cov) | 5%: errors |")
    print("|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        recs = OUT.get(m, {}).get("_recs5")
        if not recs:
            continue
        OUT[m]["slices"] = {}
        for key in sorted(groups, key=lambda k: (k[0] != "cyber", k[0], str(k[1]))):
            ids = groups[key]
            xs = [recs[i] for i in ids]
            accu = sum(x["ok"] for x in xs) / len(xs)
            r = {k: summarise(recs, ids, k) for k in RISKS}
            print(f"| {m} | {key[0]}={key[1]} | {len(xs)} | {pct(accu)} | {r[0.01][0]} ({pct(r[0.01][0] / len(xs))}) | "
                  f"{r[0.01][1]} | {r[0.05][0]} ({pct(r[0.05][0] / len(xs))}) | {r[0.05][1]} |")
            OUT[m]["slices"][f"{key[0]}={key[1]}"] = dict(n=len(xs), acc=accu, **{str(k): r[k] for k in RISKS})
    # per-item held-out file
    with open(HERE / "per_item_heldout_5fold_seed0.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "set", "family", "type", "rule_based", "tricky", "model", "conf_fitted", "correct",
                    "automated_1pct", "automated_5pct"])
        for m in MODELS:
            recs = OUT.get(m, {}).get("_recs5") or {}
            for i in sorted(recs):
                x, r = IDX[i], recs[i]
                w.writerow([i, x["set"], x["family"], x["type"], x["rule_based"], x["tricky"], m, f"{r['conf']:.6f}",
                            int(r["ok"]), int(r["auto0.01"]), int(r["auto0.05"])])
    print("\nErrors among automated held-out decisions (5-fold seed 0), item ids:\n")
    for m in MODELS:
        recs = OUT.get(m, {}).get("_recs5")
        if recs:
            for k in RISKS:
                bad = sorted(i for i, r in recs.items() if r[f"auto{k}"] and not r["ok"])
                print(f"- {m} {k}: {', '.join(f'{i} ({IDX[i]['family']})' for i in bad) or 'none'}")


# ---------------------------------------------------------------- 4. Jev
def section_jev():
    rows = jev_rows()
    print(f"\n## 4. Jev 1.13 (order 1, raw System One endpoint) on the same items: {len(rows)} of {len(IDX)} answered\n")
    if not rows:
        return
    J = OUT.setdefault("jev-1.13", {})
    acc = lambda rs: sum(r["p"].index(max(r["p"])) == r["gold"] for r in rs) / len(rs) if rs else None
    old = [r for r in rows if IDX[r["group"]]["set"] != "new"]
    new = [r for r in rows if IDX[r["group"]]["set"] == "new"]
    J.update(n=len(rows), acc=acc(rows), acc_old=acc(old), acc_new=acc(new),
             ece_raw_all=ece_t(as_served(rows, {})), ece_raw_new=ece_t(as_served(new, {})))
    print(f"Accuracy (argmax; ties broken to the first option): all {pct(J['acc'])}, old 402 {pct(J['acc_old'])}, "
          f"new 852 {pct(J['acc_new'])}. ECE raw: all {f3(J['ece_raw_all'])}, new {f3(J['ece_raw_new'])}.\n")
    print("Per type ECE raw (all): " + ", ".join(f"{t} {f3(ece_t(as_served(rows, {}), t))}" for t in TYPES) + "\n")
    print("| split | held-out n | Jev acc | Jev ECE raw / fitted T | Jev, same method fitted on same FIT: 1% auto (err) | "
          "5% auto (err) | Jev >= 0.913 raw: auto (err) | basal-omni-1.0-max fitted 1% / 5% (err) | "
          "Jev at omni-max's realised 5% error (oracle on held-out) | shipped omni-max 1% on held-out (err) | "
          "Jev at shipped omni-max's realised 1% error (oracle) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    head, orows, oship = load_rows("basal-omni-1.0-max")
    sp = splits()
    J["heldout"] = {}
    for name, held_sets in sp.items():
        recs = {}
        for h in held_sets:
            cal, _ = fit_with(rows, {}, 1, cert=lambda g, h=h: g in h)
            held = [r for r in rows if r["group"] in h]
            cs = as_served(held, cal)
            raw = as_served(held, {})
            masks = {k: auto_mask(cs, cal, k) for k in RISKS}
            for j, ((c, ok, r), (c0, ok0, _)) in enumerate(zip(cs, raw)):
                recs[r["group"]] = dict(conf=c, ok=ok, raw=c0, **{f"auto{k}": masks[k][j] for k in RISKS})
        ids = set().union(*held_sets) & set(recs)
        xs = [recs[i] for i in ids]
        a = sum(x["ok"] for x in xs) / len(xs)
        e_raw = bc.ece([(x["raw"], x["ok"]) for x in xs])
        e_fit = bc.ece([(x["conf"], x["ok"]) for x in xs])
        r = {k: summarise(recs, ids, k) for k in RISKS}
        a913 = [x["ok"] for x in xs if x["raw"] >= 0.913]
        # basal omni-max fitted on the same split (its own rows)
        brecs = heldout_eval(orows, oship, head["fmt"], held_sets)[0] if orows else {}
        b = {k: summarise(brecs, ids, k) for k in RISKS} if brecs else None
        # oracle-matched: max Jev coverage on held-out with error rate <= omni-max's realised 5% error
        orc = "-"
        if b and b[0.05][0]:
            target = b[0.05][1] / b[0.05][0]
            best = (0, 0)
            for c, n, e in bc.levels([(x["raw"], x["ok"]) for x in xs]):
                if e / n <= target and n > best[0]:
                    best = (n, e)
            orc = f"{best[0]} ({pct(best[0] / len(xs))}), {best[1]} err (target {pct(target)})"
        sh = [x for x in as_served(orows, oship) if x[2]["group"] in ids]
        sa, se, _ = automated(sh, oship, 0.01)
        orc1 = "-"
        if sa:
            best = (0, 0)
            for c, n, e in bc.levels([(x["raw"], x["ok"]) for x in xs]):
                if e / n <= se / sa and n > best[0]:
                    best = (n, e)
            orc1 = f"{best[0]} ({pct(best[0] / len(xs))}), {best[1]} err (target {pct(se / sa)})"
        print(f"| {name} | {len(xs)} | {pct(a)} | {f3(e_raw)} / {f3(e_fit)} | {r[0.01][0]} ({pct(r[0.01][0] / len(xs))}) "
              f"{fmt_err(r[0.01][0], r[0.01][1])} | {r[0.05][0]} ({pct(r[0.05][0] / len(xs))}) "
              f"{fmt_err(r[0.05][0], r[0.05][1])} | {len(a913)} ({pct(len(a913) / len(xs))}) "
              f"{fmt_err(len(a913), len(a913) - sum(a913))} | "
              + (f"{b[0.01][0]} ({pct(b[0.01][0] / len(xs))}) {b[0.01][1]} err / {b[0.05][0]} ({pct(b[0.05][0] / len(xs))}) "
                 f"{b[0.05][1]} err" if b else "-") + f" | {orc} | {sa} ({pct(sa / len(xs))}) {fmt_err(sa, se)} | {orc1} |")
        J["heldout"][name] = dict(n=len(xs), acc=a, ece_raw=e_raw, ece_fitted=e_fit,
                                  fitted={str(k): r[k] for k in RISKS},
                                  at_0913=(len(a913), len(a913) - sum(a913)), omni_max=b, oracle=orc,
                                  shipped_omni_max_1pct=(sa, se), oracle_1pct=orc1)
        if name == "5-fold seed 0":
            J["_recs5"] = recs
    recs = J.get("_recs5", {})
    cy = [i for i in recs if IDX[i]["family"] == "cyberbezpieczenstwo"]
    if cy:
        print("\nJev on cyberbezpieczenstwo (5-fold seed 0 thresholds; raw for acc / 0.913):\n")
        print("| slice | n | acc | 1% auto (err) | 5% auto (err) | >= 0.913 raw (err) |")
        print("|---|---|---|---|---|---|")
        sl = {"all": cy}
        for i in cy:
            x = IDX[i]
            sl.setdefault(f"{x['type']}", []).append(i)
            sl.setdefault(f"{x['type']} rule={x['rule_based']}", []).append(i)
        J["cyber"] = {}
        for k, ids in sl.items():
            xs = [recs[i] for i in ids]
            r = {q: summarise(recs, ids, q) for q in RISKS}
            a913 = [x["ok"] for x in xs if x["raw"] >= 0.913]
            print(f"| {k} | {len(xs)} | {pct(sum(x['ok'] for x in xs) / len(xs))} | {r[0.01][0]} ({r[0.01][1]}) | "
                  f"{r[0.05][0]} ({r[0.05][1]}) | {len(a913)} ({len(a913) - sum(a913)}) |")
            J["cyber"][k] = dict(n=len(xs), acc=sum(x["ok"] for x in xs) / len(xs), **{str(q): r[q] for q in RISKS},
                                 at_0913=(len(a913), len(a913) - sum(a913)))
    bad = sorted(i for i, r in recs.items() if not r["ok"])
    print(f"\nJev errors (all, order 1): {len(bad)}: " + ", ".join(bad))


# The 11 cyberbezpieczenstwo rule items with a RODO art. 33-style 72 h window or an NIS2-style 24 h early warning.
# Most of them belong to the hidden test split of the Tacit benchmark, so their ids are not listed in this public
# repo: put them, one per line, in rodo_nis2_ids.txt (from the benchmark data) to print this section.
_RODO_NIS2_FILE = Path(__file__).with_name("rodo_nis2_ids.txt")
RODO_NIS2 = [l.strip() for l in _RODO_NIS2_FILE.read_text().splitlines() if l.strip()] if _RODO_NIS2_FILE.exists() else []


def section_rules_and_confident_errors():
    print("\n## 5. RODO 72 h / NIS2 24 h rule items (7 RODO art. 33-style, 4 NIS2-style)\n")
    print("Per item: correct (+/-) and held-out confidence of the fitted file (5-fold seed 0); * = automated at 5%,")
    print("** = automated at 1%. Jev: raw order-1 confidence.\n")
    cols = [m for m in MODELS if OUT.get(m, {}).get("_recs5")] + ["jev-1.13"]
    print("| item | gold | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 2) + "|")
    summ = {c: [0, 0, 0, 0] for c in cols}  # correct, auto5, err5, auto1
    for i in RODO_NIS2:
        cells = []
        for c in cols:
            r = (OUT.get(c) or {}).get("_recs5", {}).get(i)
            if not r:
                cells.append("-")
                continue
            conf = r["raw"] if c == "jev-1.13" else r["conf"]
            star = "**" if r.get("auto0.01") else "*" if r.get("auto0.05") else ""
            cells.append(f"{'+' if r['ok'] else '-'} {conf:.3f}{star}")
            summ[c][0] += r["ok"]
            summ[c][1] += bool(r.get("auto0.05"))
            summ[c][2] += bool(r.get("auto0.05")) and not r["ok"]
            summ[c][3] += bool(r.get("auto0.01"))
        g = [x for x in read_jsonl(EXP / "09-extended-1000" / "items.jsonl") if x["id"] == i][0]["gold"]
        print(f"| {i} | {'yes' if g == 0 else 'no'} | " + " | ".join(cells) + " |")
    print("| **correct / automated 5% (errors) / automated 1%** | | " + " | ".join(
        f"{v[0]}/11, {v[1]} ({v[2]}), {v[3]}" for v in summ.values()) + " |")
    for c, v in summ.items():
        OUT.setdefault(c, {})["rodo_nis2"] = dict(correct=v[0], auto5=v[1], err5=v[2], auto1=v[3])
    print("\n## 6. The most confident errors (shipped temperatures, all 1,254; what blocks a 1% certificate)\n")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        errs = sorted(((c, r["group"], r["prim"]) for c, ok, r in as_served(rows, shipped) if not ok), reverse=True)
        print(f"- {m}: " + ", ".join(f"{g} ({t}, {c:.4f})" for c, g, t in errs[:10]))
    jr = jev_rows()
    errs = sorted(((max(r["p"]), r["group"], r["prim"]) for r in jr if r["p"].index(max(r["p"])) != r["gold"]),
                  reverse=True)
    print("- jev-1.13 (raw): " + ", ".join(f"{g} ({t}, {c:.2f})" for c, g, t in errs[:10]))


def main():
    for m in MODELS:
        load_rows(m)
    jev_rows()
    print("Gold from labelled_all.jsonl; saved gold replaced in: "
          + ("; ".join(f"{k}: {', '.join(sorted(set(v)))}" for k, v in REGOLD.items()) or "none") + "\n")
    section_tool()
    section_heldout()
    section_slices()
    section_jev()
    section_rules_and_confident_errors()
    for m in list(OUT):
        OUT[m].pop("_recs5", None)
    (HERE / "summary.json").write_text(json.dumps(OUT, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
