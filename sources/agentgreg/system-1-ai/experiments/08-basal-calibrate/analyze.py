"""Experiment 08 analysis: basal-calibrate (basal v2.2.0) on the 402 decisions, from the rows files of run_fit.sh.

Everything below reuses basal/calibrate.py's own functions (fit, fit_temps, served, ece, threshold, gate) and
basal/server.py's certified() / temperature(), so the numbers are the tool's, on the same uncalibrated probabilities
(rows/rows_<model>.jsonl, one option order, as basal-serve serves format-2 models by default). No model is loaded.

  1. shipped file, as served: accuracy, ECE per type (served temperatures incl. the choice bucket), automated share
     and errors at max_error 1% / 5% (each type at its own certified threshold, else deferred), on all 402 and on CERT
  2. fitted (the tool's default 70/30 split by SHA-256 of group = item id): temperatures, ECE per type on CERT,
     automated / errors on CERT at 1%, 2%, 5%, 10%; certified targets per type; LOFO ECE (pooled, and per family with
     --min-family 5 since no family has the default 30 CERT decisions of a type)
  3. cross-domain: FIT = all of one set, CERT = all of the other (exp 03 -> exp 04 and back), shipped vs fitted
  4. learning curve: FIT subsets of 10 / 25 / 50 / 100 / 200 / 278 labelled items (5 seeds), the fixed CERT part
usage: ~/basal-bench-env/bin/python analyze.py > analysis_out.txt
"""
import json
import random
import statistics as st
import sys
from pathlib import Path

import basal.calibrate as bc
from basal.server import certified

HERE = Path(__file__).resolve().parent
MODELS = ["basal-omni-1.0-max", "basal-omni-1.0-mini", "basal-2.0-max", "basal-2.0-4.5B", "basal-2.0-mini",
          "basal-omni-1.0-max-ollama-Q8_0", "basal-omni-1.0-mini-ollama-Q8_0"]
TYPES = ("noul", "choice", "score")
SETS = {r["id"]: r["set"] for r in __import__("csv").DictReader(open(HERE / "items_index.csv"))}
OUT = {}  # summary.json


def load_rows(model):
    p = HERE / "rows" / f"rows_{model}.jsonl"
    if not p.exists():
        return None, None, None
    lines = p.read_text().splitlines()
    head = json.loads(lines[0])
    rows = [json.loads(x) for x in lines[1:] if x.strip()]
    shipped = json.loads(Path(head["baseline"]).read_text()) if head.get("baseline") else {}
    return head, rows, shipped


def temps_of(cal):
    return cal.get("temperature_per_prim", {}), cal.get("temperature_per_bucket", {})


def as_served(rows, cal):
    """(conf, correct, prim) per row with this file's temperatures (buckets included), as basal-serve returns them."""
    T, B = temps_of(cal)
    return [(c, ok, r["prim"]) for r, (c, ok) in zip(rows, bc.served(rows, T, B))]


def ece_t(cs, t=None):
    xs = [(c, ok) for c, ok, p in cs if t is None or p == t]
    return bc.ece(xs) if xs else None


def automated(cs, cal, risk):
    """Decisions at or above their type's certified threshold (none -> deferred): (accepted, errors, share)."""
    acc = [ok for c, ok, p in cs if (thr := certified(cal, risk, p)) is not None and c >= thr]
    return len(acc), len(acc) - sum(acc), len(acc) / len(cs) if cs else None


def f3(x):
    return "-" if x is None else f"{x:.3f}"


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def cert_types(cal, risk):
    per = ((cal.get("thresholds") or {}).get(str(float(risk))) or {}).get("per_type") or {}
    return ",".join(t for t in TYPES if (per.get(t) or {}).get("confidence") is not None) or "none"


def fit_with(rows, shipped, fmt, targets=(0.01, 0.05), cert=None, min_family=30):
    """basal-calibrate's fit(); cert(group) -> bool replaces the hash split when given."""
    orig = bc.is_cert
    if cert is not None:
        bc.is_cert = cert
    try:
        return bc.fit(rows, shipped, list(targets), 50, fmt, min_family, bc.REFERENCE["basal-1.5"], 30, bc.MIN_BLEND)
    finally:
        bc.is_cert = orig


def section_main():
    print("## 1-2. Shipped file as served vs basal-calibrate fit (402 items, one option order)\n")
    print("ECE: basal-calibrate's ece() (10 equal-width bins, top answer), per type on the CERT part (124 decisions:")
    print("69 noul, 37 choice, 18 score), as served (choice with its bucket temperature). Automated: share of decisions")
    print("at or above their type's certified threshold (a type without one defers), errors among them.\n")
    hdr = ("| model | acc 402 | file | T noul / choice / score | ECE CERT noul / choice / score / all | "
           "1%: automated CERT (err) | 5%: automated CERT (err) | certified 1% / 5% | 1% on all 402 (err) | "
           "5% on all 402 (err) |")
    print(hdr)
    print("|---" * (hdr.count("|") - 1) + "|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        cal, rep = fit_with(rows, shipped, head["fmt"])
        cal_x, rep_x = fit_with(rows, shipped, head["fmt"], targets=(0.01, 0.02, 0.05, 0.10))
        cert = [r for r in rows if bc.is_cert(r["group"])]
        acc = sum(ok for _, ok, _ in as_served(rows, {})) / len(rows)
        o = OUT.setdefault(m, {"n": len(rows), "accuracy": acc, "fit": rep["n_fit"], "cert": rep["n_cert"]})
        for name, c in (("shipped", shipped), ("fitted", cal)):
            cs_c, cs_a = as_served(cert, c), as_served(rows, c)
            T, B = temps_of(c)
            ch_T = (B.get("choice") or {}).get("2-10", T.get("choice"))
            temps = f'{f3(T.get("noul"))} / {f3(ch_T)} / {f3(T.get("score"))}'
            eces = [ece_t(cs_c, t) for t in TYPES] + [ece_t(cs_c)]
            a1, a5 = automated(cs_c, c, 0.01), automated(cs_c, c, 0.05)
            b1, b5 = automated(cs_a, c, 0.01), automated(cs_a, c, 0.05)
            print(f"| {m} | {100 * acc:.1f}% | {name} | {temps} | {' / '.join(f3(x) for x in eces)} | "
                  f"{pct(a1[2])} ({a1[1]}/{a1[0]}) | {pct(a5[2])} ({a5[1]}/{a5[0]}) | "
                  f"{cert_types(c, 0.01)} / {cert_types(c, 0.05)} | "
                  + (f"{b1[0]} = {pct(b1[2])} ({b1[1]}) | {b5[0]} = {pct(b5[2])} ({b5[1]}) |" if name == "shipped"
                     else "(in-sample: FIT is part of it) | |"))
            o[name] = dict(T_noul=T.get("noul"), T_choice=ch_T, T_score=T.get("score"),
                           ece_cert=dict(zip(list(TYPES) + ["all"], eces)),
                           auto_cert={"0.01": a1, "0.05": a5}, auto_all={"0.01": b1, "0.05": b5},
                           certified={"0.01": cert_types(c, 0.01), "0.05": cert_types(c, 0.05)})
        o["fitted_sources"] = {t: r["source"] for t, r in rep["types"].items()}
        o["tool_type_rows"] = {t: dict(ece_shipped=r["ece_shipped"], ece=r["ece"]) for t, r in rep["types"].items()}
        o["lofo_pooled"] = {t: g.get("pooled") for t, g in rep["gates"]["ece_lofo"].items()}
        _, rep5 = fit_with(rows, shipped, head["fmt"], min_family=5)
        o["lofo_min_family_5"] = {t: dict(mean=g.get("mean"), max=g.get("max"), worst=g.get("worst_family"),
                                          floor=g.get("mean_floor"), n_families=g.get("n_families"),
                                          regression=g.get("regression"), reference=g.get("reference"))
                                  for t, g in rep5["gates"]["ece_lofo"].items()}
        o["targets_extra"] = {}
        for k, v in rep_x["gates"]["automated_at"].items():
            per = rep_x["targets"][float(k)]["fitted"]["per_type"]
            o["targets_extra"][k] = dict(automated_cert=v, error_cert=rep_x["gates"]["automated_error"][k],
                                         per_type={t: (x.get("confidence"), x.get("cert_coverage"), x.get("cert_error"),
                                                       x.get("reason")) for t, x in per.items()})
    print("\nCERT is 30% of the 402 items by basal-calibrate's hash split; the FIT side (278) sets the temperatures and")
    print("thresholds. Shipped rows on all 402 are fully out of sample; fitted rows are reported on CERT only.\n")
    print("### Extra targets and per-type thresholds of the fitted file (CERT)\n")
    print("| model | target | automated CERT | error | per type: threshold (CERT coverage, CERT error) or reason |")
    print("|---|---|---|---|---|")
    for m in MODELS:
        if m not in OUT:
            continue
        for k, v in OUT[m]["targets_extra"].items():
            parts = []
            for t, (thr, cov, err, why) in v["per_type"].items():
                parts.append(f"{t} {thr:.4f} ({pct(cov)}, {pct(err)})" if thr is not None else f"{t}: none")
            print(f"| {m} | {float(k):g} | {pct(v['automated_cert'])} | {pct(v['error_cert'])} | {'; '.join(parts)} |")
    print("\n### Leave-one-family-out ECE (CERT decisions of each held-out family, temperatures fitted on the others)\n")
    print("pooled: all held-out CERT decisions of the type; mean/max: families with >= 5 CERT decisions of the type")
    print("(the default --min-family 30 gives none on 402 items); reference: basal-1.5 on the author's split.\n")
    print("| model | type | pooled | families | mean | floor | max (family) | reference | above reference |")
    print("|---|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        if m not in OUT:
            continue
        for t, g in OUT[m]["lofo_min_family_5"].items():
            print(f"| {m} | {t} | {f3(OUT[m]['lofo_pooled'].get(t))} | {g['n_families']} | {f3(g['mean'])} | "
                  f"{f3(g['floor'])} | {f3(g['max'])} ({g['worst']}) | {f3(g['reference'])} | {g['regression']} |")


def section_cross():
    print("\n## 3. Cross-domain: fit on one set, measure on the other\n")
    print("FIT = every item of the source set, CERT = every item of the target set (basal-calibrate's fit() with the")
    print("split replaced). Exp 03 has no score items: fitted on exp 03, score keeps the shipped temperature and has no")
    print("threshold of its own (score decisions deferred).\n")
    print("| model | direction | file | ECE target noul / choice / score / all | 1%: automated (err) | "
          "5%: automated (err) | certified 1% / 5% |")
    print("|---|---|---|---|---|---|---|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        for src, dst in (("e03", "e04"), ("e04", "e03")):
            cal, rep = fit_with(rows, shipped, head["fmt"], cert=lambda g, d=dst: SETS[g] == d)
            held = [r for r in rows if SETS[r["group"]] == dst]
            for name, c in (("shipped", shipped), ("fitted", cal)):
                cs = as_served(held, c)
                a1, a5 = automated(cs, c, 0.01), automated(cs, c, 0.05)
                eces = [ece_t(cs, t) for t in TYPES] + [ece_t(cs)]
                print(f"| {m} | {src} -> {dst} ({len(held)}) | {name} | {' / '.join(f3(x) for x in eces)} | "
                      f"{a1[0]} = {pct(a1[2])} ({a1[1]}) | {a5[0]} = {pct(a5[2])} ({a5[1]}) | "
                      f"{cert_types(c, 0.01)} / {cert_types(c, 0.05)} |")
                OUT[m].setdefault("cross", {}).setdefault(f"{src}->{dst}", {})[name] = dict(
                    ece=dict(zip(list(TYPES) + ["all"], eces)), auto={"0.01": a1, "0.05": a5})


def section_curve(seeds=range(5), sizes=(10, 25, 50, 100, 200, 278)):
    print("\n## 4. Learning curve: labelled FIT items vs the fixed CERT part (124)\n")
    print("Random FIT subsets (5 seeds; 278 = all of FIT, one draw); temperatures blend with the shipped ones below 50")
    print("FIT decisions of a type (from 10). Mean over seeds [min-max].\n")
    print("| model | FIT items | T noul | T choice | ECE CERT all | ECE noul | ECE choice | 5%: automated CERT | "
          "5%: errors | types certified at 5% |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for m in MODELS:
        head, rows, shipped = load_rows(m)
        if rows is None:
            continue
        fit_rows = [r for r in rows if not bc.is_cert(r["group"])]
        cert = [r for r in rows if bc.is_cert(r["group"])]
        cs0 = as_served(cert, shipped)
        a5 = automated(cs0, shipped, 0.05)
        print(f"| {m} | 0 (shipped) | {f3(shipped['temperature_per_prim'].get('noul'))} | "
              f"{f3((shipped.get('temperature_per_bucket', {}).get('choice') or {}).get('2-10', shipped['temperature_per_prim'].get('choice')))} | "
              f"{f3(ece_t(cs0))} | {f3(ece_t(cs0, 'noul'))} | {f3(ece_t(cs0, 'choice'))} | {pct(a5[2])} | {a5[1]} | "
              f"{cert_types(shipped, 0.05)} |")
        for n in sizes:
            res = []
            for s in (seeds if n < len(fit_rows) else [0]):
                sub = random.Random(s).sample(fit_rows, min(n, len(fit_rows)))
                cal, rep = fit_with(sub + cert, shipped, head["fmt"], targets=(0.05,))
                cs = as_served(cert, cal)
                T, B = temps_of(cal)
                a = automated(cs, cal, 0.05)
                res.append(dict(Tn=T.get("noul"), Tc=(B.get("choice") or {}).get("2-10", T.get("choice")),
                                e=ece_t(cs), en=ece_t(cs, "noul"), ec=ece_t(cs, "choice"), cov=a[2], err=a[1],
                                ct=cert_types(cal, 0.05)))

            def agg(k, f=f3):
                xs = [r[k] for r in res]
                return f(st.mean(xs)) + (f" [{f(min(xs))}-{f(max(xs))}]" if len(xs) > 1 else "")
            cts = sorted({r["ct"] for r in res})
            print(f"| {m} | {n} | {agg('Tn', lambda x: f'{x:.2f}')} | {agg('Tc', lambda x: f'{x:.2f}')} | {agg('e')} | "
                  f"{agg('en')} | {agg('ec')} | {agg('cov', pct)} | {agg('err', lambda x: f'{x:.1f}')} | "
                  f"{' or '.join(cts)} |")
            OUT[m].setdefault("curve", {})[n] = res


def main():
    section_main()
    section_cross()
    section_curve()
    (HERE / "summary.json").write_text(json.dumps(OUT, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
