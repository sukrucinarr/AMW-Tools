"""Experiment 07 analysis: basal-2.0 (mini, 4.5B, max) and basal-omni-1.0 (mini, max; text only) on the experiment 03/04
sets, with basal-1.5 and Jev 1.13 recomputed from the raw files of experiments 03/04/06 (not rerun) as comparison rows.

Same metrics as experiment 06: accuracy with Wilson 95% CI, coverage and errors at basal-1.0's thresholds 0.913 and
0.744, ECE (8 bins), Brier, median latency; facts:auto and the rule-change items for basal-2.0-max and omni-max.
Prints markdown (analysis_out.txt) and writes results.csv (one row per system, set, condition and item).
usage: python analyze.py > analysis_out.txt   (any Python 3.10+, standard library only)
"""
import csv
import json
import statistics as st

from common import E03, E04, E06, HERE, load_set, read_jsonl, wilson

THR10 = [("0.913", 0.9133519967189886), ("0.744", 0.7439389485170212)]  # basal-1.0 CALIBRATION.json (v1.0.1)
NEW = [("basal-2.0-mini (1.5B)", "basal-2.0-mini"), ("basal-2.0 (4.5B)", "basal-2.0-4.5B"),
       ("basal-2.0-max (11B)", "basal-2.0-max"), ("basal-omni-1.0-mini (4B)", "basal-omni-1.0-mini"),
       ("basal-omni-1.0-max (12B)", "basal-omni-1.0-max")]
OLD15 = [("basal-1.5-mini [exp 06]", "basal-1.5-mini"), ("basal-1.5 (4.5B) [exp 06]", "basal-1.5-4.5B"),
         ("basal-1.5-max [exp 06]", "basal-1.5-max")]
CSV_ROWS = []
EDGES = [0.0, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 1.0001]


def rows_of(path):
    return {r["id"]: r for r in read_jsonl(path)}


def meta_of(path):
    p = path.with_suffix(".meta.json")
    return json.loads(p.read_text()) if p.exists() else {}


def acc(k, n):
    if n == 0:
        return "n/a"
    lo, hi = wilson(k, n)
    return f"{100*k/n:.1f}% ({k}/{n}) [{100*lo:.0f}-{100*hi:.0f}]"


def cell(k, n):
    lo, hi = wilson(k, n)
    return f"{k}/{n} [{100*lo:.0f}-{100*hi:.0f}]"


class Sys:
    def __init__(self, name, rows, kind, pk="pred", ck="p_pred", lat=None):
        self.name, self.rows, self.kind, self.pk, self.ck = name, rows, kind, pk, ck
        self.latrows = lat  # separate latency pass (same predictions), else the accuracy run's own timings

    def pred(self, i):
        return self.rows[i][self.pk]

    def conf(self, i):
        return self.rows[i][self.ck]

    def lat(self, i):
        r = (self.latrows or self.rows)[i]
        return r["latency_ms"] + r.get("latency_ms_order2", 0.0) if self.kind == "jev2" else r["latency_ms"]

    def ok(self, i, gold):
        return self.pred(i) == gold


def main():
    sets = {"e03": {it["id"]: it for it in load_set("e03")}, "e04": {it["id"]: it for it in load_set("e04")}}
    clean03 = {r["id"] for r in csv.DictReader(open(E03 / "results.csv")) if r["clean"] == "True"}
    ids = {"e03": [i for i in sets["e03"] if i in clean03], "e04": list(sets["e04"])}
    old = {"e03": E03, "e04": E04}
    N = len(ids["e03"]) + len(ids["e04"])

    def systems(s):
        out = []
        for name, tag in NEW:
            p = HERE / f"raw_{tag}_{s}.jsonl"
            if p.exists():
                lp = HERE / f"lat_{tag}_{s}.jsonl"
                lat = rows_of(lp) if lp.exists() else None
                out.append(Sys(name + ", 2 orders", rows_of(p), "basal", lat=lat))
                out.append(Sys(name + ", order 1", rows_of(p), "basal1", "pred_order1_only", "p_pred_order1_only"))
        for name, tag in OLD15:
            p = E06 / f"raw_{tag}_{s}.jsonl"
            lp = E06 / f"lat_{tag}_{s}.jsonl"
            out.append(Sys(name, rows_of(p), "old", lat=rows_of(lp) if lp.exists() else None))
        out += [Sys("Jev 1.13, 2 orders [exp 03/04/06]", rows_of(old[s] / "raw_jev-1.13.jsonl"), "jev2"),
                Sys("Jev 1.13, order 1 [exp 03/04/06]", rows_of(old[s] / "raw_jev-1.13.jsonl"), "jev1",
                    "pred_order1_only", "conf_order1")]
        return out

    SYS = {s: systems(s) for s in sets}
    K = len(SYS["e03"])

    def pooled(k):
        return [(s, SYS[s][k], i, sets[s][i]["gold"]) for s in ("e03", "e04") for i in ids[s]]

    # ---------------- main table ----------------
    print(f"## Main table (exp 03 clean n={len(ids['e03'])}, exp 04 n={len(ids['e04'])}, both = {N}), Wilson 95% CI\n")
    print("| system | exp 03 | exp 04 | exp 04 rules (60) | both sets | decided >= 0.913 / errors | decided >= 0.744 / "
          "errors | ECE (8 bins) | Brier (top) | median ms per decision (402) |\n|---|---|---|---|---|---|---|---|---|---|")
    summary = {}
    for k in range(K):
        a, b = SYS["e03"][k], SYS["e04"][k]
        k3 = sum(a.ok(i, sets["e03"][i]["gold"]) for i in ids["e03"])
        k4 = sum(b.ok(i, sets["e04"][i]["gold"]) for i in ids["e04"])
        rl = [i for i in ids["e04"] if sets["e04"][i]["rule_based"]]
        kr = sum(b.ok(i, sets["e04"][i]["gold"]) for i in rl)
        P = pooled(k)
        cov = []
        for _, t in THR10:
            dec = [(sy, i, g) for _, sy, i, g in P if sy.conf(i) >= t]
            w = sum(not sy.ok(i, g) for sy, i, g in dec)
            cov.append(f"{len(dec)} ({100*len(dec)/N:.1f}%) / {w}")
        confs = [(float(sy.conf(i)), sy.ok(i, g)) for _, sy, i, g in P]
        ece = 0.0
        for lo, hi in zip(EDGES, EDGES[1:]):
            bb = [(c, y) for c, y in confs if lo <= c < hi]
            if bb:
                ece += len(bb) / N * abs(st.mean(1.0 if y else 0.0 for _, y in bb) - st.mean(c for c, _ in bb))
        brier = st.mean((c - (1.0 if y else 0.0)) ** 2 for c, y in confs)
        if a.kind in ("basal1", "jev1"):
            lat = "-"
        else:
            lat = f"{st.median(sy.lat(i) for _, sy, i, _ in P):.0f}"
        summary[a.name] = dict(acc=(k3 + k4) / N, ece=ece)
        print(f"| {a.name} | {acc(k3, len(ids['e03']))} | {acc(k4, len(ids['e04']))} | {cell(kr, len(rl))} | "
              f"{acc(k3 + k4, N)} | {cov[0]} | {cov[1]} | {ece:.3f} | {brier:.3f} | {lat} |")
        for s, sy, i, g in P:
            CSV_ROWS.append({"system": a.name, "set": s, "condition": "as in exp 03/04", "id": i,
                             "category": sets[s][i].get("category"), "gold": g, "pred": sy.pred(i),
                             "correct": sy.ok(i, g), "confidence": round(float(sy.conf(i)), 4),
                             "latency_ms": round(sy.lat(i), 1) if a.kind not in ("basal1", "jev1") else ""})
    print("\nLatency of the new models: in-process PyTorch MPS bf16 (basal.engine.EagerBackend, both orders in one "
          "batched call), from the separate latency pass (`lat_*.jsonl`) when present. Jev: two sequential API calls, "
          "from experiments 03/04.")

    # wrong at high confidence
    print("\n## Wrong items accepted at >= 0.913 (both sets)\n")
    for k in range(K):
        w = [i for _, sy, i, g in pooled(k) if sy.conf(i) >= THR10[0][1] and not sy.ok(i, g)]
        print(f"- {SYS['e03'][k].name}: {', '.join(w) if w else '-'}")

    # per category / domain / type
    for s, key in (("e03", "category"), ("e04", "domain"), ("e04", "type")):
        cats = list(dict.fromkeys(sets[s][i][key] for i in ids[s]))
        print(f"\n## {s} by {key}\n")
        print("| system | " + " | ".join(cats) + " |\n|---" + "|---" * len(cats) + "|")
        for sy in SYS[s]:
            cells = []
            for c in cats:
                cs = [i for i in ids[s] if sets[s][i][key] == c]
                cells.append(f"{sum(sy.ok(i, sets[s][i]['gold']) for i in cs)}/{len(cs)}")
            print(f"| {sy.name} | " + " | ".join(cells) + " |")
    print("\n## exp 03 tricky (clean)\n")
    tr = [i for i in ids["e03"] if sets["e03"][i]["tricky"]]
    for sy in SYS["e03"]:
        print(f"- {sy.name}: {sum(sy.ok(i, sets['e03'][i]['gold']) for i in tr)}/{len(tr)}")

    # paired vs basal-1.5 of the same size
    print("\n## Paired: items fixed / broken vs the basal-1.5 model of the same size (both sets, 402)\n")
    pairs = [("basal-2.0-mini (1.5B), 2 orders", "basal-1.5-mini [exp 06]"),
             ("basal-2.0 (4.5B), 2 orders", "basal-1.5 (4.5B) [exp 06]"),
             ("basal-2.0-max (11B), 2 orders", "basal-1.5-max [exp 06]"),
             ("basal-omni-1.0-mini (4B), 2 orders", "basal-1.5 (4.5B) [exp 06]"),
             ("basal-omni-1.0-max (12B), 2 orders", "basal-1.5-max [exp 06]"),
             ("basal-omni-1.0-max (12B), 2 orders", "basal-2.0-max (11B), 2 orders")]
    names = [x.name for x in SYS["e03"]]
    for new, base in pairs:
        if new not in names:
            continue
        kn, kb = names.index(new), names.index(base)
        fixed, broken = [], []
        for s in sets:
            for i in ids[s]:
                g = sets[s][i]["gold"]
                if SYS[s][kn].ok(i, g) and not SYS[s][kb].ok(i, g):
                    fixed.append(i)
                if SYS[s][kb].ok(i, g) and not SYS[s][kn].ok(i, g):
                    broken.append(i)
        print(f"- {new} vs {base}: fixes {len(fixed)}, breaks {len(broken)} (net {len(fixed) - len(broken):+d}); "
              f"broken: {', '.join(broken) if broken else '-'}")

    # reliability bins of the new 2-order rows
    print("\n## Reliability bins (both sets, 402)\n")
    for k in range(K):
        a = SYS["e03"][k]
        if a.kind not in ("basal", "old") and not a.name.startswith("Jev 1.13, 2"):
            continue
        confs = [(float(sy.conf(i)), sy.ok(i, g)) for _, sy, i, g in pooled(k)]
        print(f"**{a.name}**: " + "; ".join(
            f"[{lo:.2f},{min(hi, 1):.2f}) n={len(bb)} conf={st.mean(c for c, _ in bb):.3f} "
            f"acc={st.mean(1.0 if y else 0.0 for _, y in bb):.3f}"
            for lo, hi in zip(EDGES, EDGES[1:]) if (bb := [(c, y) for c, y in confs if lo <= c < hi])))
        print()

    # shipped thresholds (o2 files)
    print("## Coverage at each model's own shipped thresholds (CALIBRATION.o2.json; per type where the file is per type)\n")
    for name, tag in NEW:
        m = meta_of(HERE / f"raw_{tag}_e03.jsonl")
        if not m:
            continue
        cal = json.loads((HERE / "calibration" / f"{tag}.CALIBRATION.o2.json").read_text()) \
            if (HERE / "calibration" / f"{tag}.CALIBRATION.o2.json").exists() else None
        if not cal:
            continue
        k = names.index(name + ", 2 orders")
        for lvl in ("0.01", "0.05"):
            th = cal.get("thresholds", {}).get(lvl, {})
            per = {t: v.get("confidence") for t, v in (th.get("per_type") or {}).items()}
            glob = th.get("confidence")
            dec = w = 0
            for _, sy, i, g in pooled(k):
                t = per.get(sets["e03" if i in sets["e03"] else "e04"][i]["type"], glob) if per else glob
                if t is not None and sy.conf(i) >= t:
                    dec += 1
                    w += not sy.ok(i, g)
            desc = ", ".join(f"{t} {v:.3f}" if v is not None else f"{t} defers" for t, v in per.items()) if per \
                else (f"{glob:.3f}" if glob is not None else "defers")
            print(f"- {name}, max_error {lvl}: thresholds {desc}: decides {dec}/{N} ({100*dec/N:.1f}%), errors {w}")

    # latency: engines
    print("\n## Latency per decision on the Mac (median / p90 ms; one question, two option orders, batch 1)\n")
    print("| model | path | exp 03 | exp 04 | both (402) | same decision as in-process bf16 | accuracy (402) |"
          "\n|---|---|---|---|---|---|---|")

    def p90(xs):
        xs = sorted(xs)
        return xs[int(round(0.9 * (len(xs) - 1)))]
    for name, tag in NEW:
        ref = {s: rows_of(HERE / f"raw_{tag}_{s}.jsonl") for s in sets}
        if not ref["e03"]:
            continue
        paths = [("in-process PyTorch MPS bf16 (EagerBackend)", "lat_{tag}_{s}.jsonl", "latency_ms")]
        for mode in ("mps", "mlx", "mlx-q8"):
            paths.append((f"`basal-serve --mode {mode} --orders 2`", f"raw_serve_{mode}_{{tag}}_{{s}}.jsonl", "latency_ms"))
        for label, pat, key in paths:
            rr = {s: rows_of(HERE / pat.format(tag=tag, s=s)) for s in sets}
            if not rr["e03"] or not rr["e04"]:
                continue
            cells, allx, same, k = [], [], 0, 0
            for s in sets:
                xs = [rr[s][i][key] for i in ids[s]]
                allx += xs
                cells.append(f"{st.median(xs):.0f} / {p90(xs):.0f}")
                same += sum(rr[s][i]["pred"] == ref[s][i]["pred"] for i in ids[s])
                k += sum(rr[s][i]["pred"] == sets[s][i]["gold"] for i in ids[s])
            meta = meta_of(HERE / pat.format(tag=tag, s="e03"))
            lab = label
            if "serve" in label:
                lab += f" ({meta.get('label', '').split('(')[1].split(',')[0]})" if "(" in meta.get("label", "") else ""
            print(f"| {name} | {lab} | {cells[0]} | {cells[1]} | {st.median(allx):.0f} / {p90(allx):.0f} | "
                  f"{same}/{N} | {100*k/N:.1f}% |")
    # Ollama (GGUF Q8_0), served as basal-serve does by default for format-2 models: one option order
    rr = {s: rows_of(HERE / f"raw_serve_ollama_basal-2.0-mini-Q8_0_{s}.jsonl") for s in sets}
    if rr["e03"] and rr["e04"]:
        ref = {s: rows_of(HERE / f"raw_basal-2.0-mini_{s}.jsonl") for s in sets}
        cells, allx, same, k = [], [], 0, 0
        for s in sets:
            xs = [rr[s][i]["latency_ms"] for i in ids[s]]
            allx += xs
            cells.append(f"{st.median(xs):.0f} / {p90(xs):.0f}")
            same += sum(rr[s][i]["pred"] == ref[s][i]["pred_order1_only"] for i in ids[s])
            k += sum(rr[s][i]["pred"] == sets[s][i]["gold"] for i in ids[s])
        print(f"| basal-2.0-mini (1.5B) | `basal-serve --mode ollama` (default --orders 1), Ollama 0.40.4, "
              f"`hf.co/Remek/basal-2.0-mini-GGUF:Q8_0` | {cells[0]} | {cells[1]} | {st.median(allx):.0f} / "
              f"{p90(allx):.0f} | {same}/{N} (vs in-process bf16, order 1) | {100*k/N:.1f}% |")
    print("\nServe numbers are client wall clock over HTTP on localhost. Latency rows for basal-1.5 and Jev: see the "
          "main table (experiments 06 and 03/04).")

    # determinism check of the latency pass
    print("\n## Latency pass reproduces the accuracy runs\n")
    for name, tag in NEW:
        for s in sets:
            a_, b_ = rows_of(HERE / f"raw_{tag}_{s}.jsonl"), rows_of(HERE / f"lat_{tag}_{s}.jsonl")
            if a_ and b_:
                same = sum(a_[i]["pred"] == b_[i]["pred"] for i in a_)
                dp = max(max(abs(x - y) for x, y in zip(a_[i]["probs"], b_[i]["probs"])) for i in a_)
                print(f"- {name} {s}: same prediction {same}/{len(a_)}, max probability difference {dp:.2e}")

    facts_section(SYS, names)
    rule_change_section()
    with open(HERE / "results.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(CSV_ROWS[0]))
        w.writeheader()
        w.writerows(CSV_ROWS)


def facts_section(SYS, names):
    items = {it["id"]: it for it in load_set("rules99")}
    blocks = [("exp04_rules", "exp 04 rules (60)"), ("exp03_completeness", "exp 03 completeness (39)")]
    print("\n## facts:auto on the 99 rule items, Wilson 95% CI\n")
    print("| system | condition | exp 04 rules (60) | exp 03 completeness (39) | both (99) | accepted at 0.913 (errors) "
          "|\n|---|---|---|---|---|---|")
    models = [("basal-2.0-max (11B)", "basal-2.0-max", HERE), ("basal-omni-1.0-max (12B)", "basal-omni-1.0-max", HERE),
              ("basal-2.0 (4.5B)", "basal-2.0-4.5B", HERE), ("basal-2.0-mini (1.5B)", "basal-2.0-mini", HERE),
              ("basal-1.5-max [exp 06]", "basal-1.5-max", E06)]
    for name, tag, d in models:
        conds = []
        comp = {}
        full = name if name in names else name + ", 2 orders"
        if full not in names:
            continue
        k = names.index(full)
        for s in ("e03", "e04"):
            sy = SYS[s][k]
            comp.update({i: {"pred": sy.pred(i), "p_pred": sy.conf(i)} for i in sy.rows if i in items})
        conds.append(("compound (as in exp 03/04)", comp))
        for cond, suf in (("+ facts:auto", "facts"), ("rule in state", "ris"), ("rule in state + facts:auto", "ris_facts")):
            p = d / f"raw_{tag}_rules99_{suf}.jsonl"
            if p.exists():
                conds.append((cond, rows_of(p)))
        if len(conds) == 1:
            continue
        for cond, rows in conds:
            cells, tot = [], 0
            for b, _ in blocks:
                bi = [i for i in items if items[i]["block"] == b]
                kk = sum(rows[i]["pred"] == items[i]["gold"] for i in bi)
                tot += kk
                cells.append(cell(kk, len(bi)))
            auto = [i for i in items if rows[i]["p_pred"] >= 0.9133519967189886]
            w = sum(rows[i]["pred"] != items[i]["gold"] for i in auto)
            print(f"| {name} | {cond} | {cells[0]} | {cells[1]} | {acc(tot, 99)} | {len(auto)} ({w}) |")
            if not cond.startswith("compound") and d == HERE:
                for i in items:
                    r = rows[i]
                    CSV_ROWS.append({"system": name, "set": "rules99", "condition": cond, "id": i,
                                     "category": items[i]["block"], "gold": items[i]["gold"], "pred": r["pred"],
                                     "correct": r["pred"] == items[i]["gold"], "confidence": round(r["p_pred"], 4),
                                     "latency_ms": round(r["latency_ms"], 1)})
    print("| *exp 05/06 reference:* Jev 1.13 | compound / split + Python arithmetic | 49/60 / 60/60 | 38/39 / 39/39 | "
          "87.9% / 100% | 55 (0) / 71 (0) |")


def rule_change_section():
    rc = read_jsonl(E06 / "rule_change_items.jsonl")
    print("\n## Rule change: same message, changed rule (20 items of experiment 06, gold committed before any run)\n")
    print("| system | condition | original right | changed right | flipped correctly | same answer under both rules | "
          "reading rules (8): flipped / same | number rules (12): flipped / same | mean signed move of P(yes) |"
          "\n|---|---|---|---|---|---|---|---|---|")
    systems = [("basal-2.0-max (11B)", HERE, "basal-2.0-max", ""), ("basal-2.0-max (11B)", HERE, "basal-2.0-max", "_ris_facts"),
               ("basal-omni-1.0-max (12B)", HERE, "basal-omni-1.0-max", ""),
               ("basal-omni-1.0-max (12B)", HERE, "basal-omni-1.0-max", "_ris_facts"),
               ("basal-1.5-max [exp 06]", E06, "basal-1.5-max", ""), ("basal-1.5-max [exp 06]", E06, "basal-1.5-max", "_ris_facts"),
               ("Jev 1.13, 2 orders [exp 06]", E06, "jev-1.13", "")]
    per_item = {}
    for name, d, tag, suf in systems:
        o, c = rows_of(d / f"raw_{tag}_rc_orig{suf}.jsonl"), rows_of(d / f"raw_{tag}_rc_changed{suf}.jsonl")
        if not o or not c:
            continue
        orr = {r["id"]: o[f'{r["id"]}@orig']["pred"] == r["gold_orig"] for r in rc}
        chr_ = {r["id"]: c[f'{r["id"]}@changed']["pred"] == r["gold_changed"] for r in rc}
        same = {r["id"]: o[f'{r["id"]}@orig']["pred"] == c[f'{r["id"]}@changed']["pred"] for r in rc}
        blk = []
        for b in ("exp03_completeness", "exp04_rules"):
            its = [r["id"] for r in rc if r["block"] == b]
            blk.append(f"{sum(orr[i] and chr_[i] for i in its)} / {sum(same[i] for i in its)}")
        mv = [(c[f'{r["id"]}@changed']["probs"][0] - o[f'{r["id"]}@orig']["probs"][0]) * (1 if r["gold_changed"] == 0 else -1)
              for r in rc]
        cname = "rule in state + facts:auto" if suf else "rule in question"
        print(f"| {name} | {cname} | {sum(orr.values())}/20 | {sum(chr_.values())}/20 | "
              f"{sum(orr[i] and chr_[i] for i in orr)}/20 | {sum(same.values())}/20 | {blk[0]} | {blk[1]} | "
              f"{st.mean(mv):+.2f} ({sum(x > 0 for x in mv)}/20 towards the new answer) |")
        per_item[f"{name} [{cname}]"] = {i: ("o" if orr[i] else "x") + ("o" if chr_[i] else "x") for i in orr}
        if d == HERE:
            for v, rows in (("orig", o), ("changed", c)):
                for r in rc:
                    x = rows[f'{r["id"]}@{v}']
                    CSV_ROWS.append({"system": name, "set": f"rule_change_{v}", "condition": cname, "id": r["id"],
                                     "category": r["kind"], "gold": r[f"gold_{v}"], "pred": x["pred"],
                                     "correct": x["pred"] == r[f"gold_{v}"], "confidence": round(x["p_pred"], 4),
                                     "latency_ms": round(x["latency_ms"], 1)})
    print("\nPer item (o = right, x = wrong; first letter original rule, second changed rule):\n")
    print("| item | kind | change | " + " | ".join(per_item) + " |\n|---|---|---|" + "---|" * len(per_item))
    for r in rc:
        print(f"| {r['id']} | {r['kind']} | {r['change']} | " + " | ".join(per_item[k][r['id']] for k in per_item) + " |")


if __name__ == "__main__":
    main()
