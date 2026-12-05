"""PREREG_v3 tests. Usage: python -I analyze3.py <expdir>"""
import json, os, random, statistics as st, sys

sys.stdout.reconfigure(encoding="utf-8")
EXP = sys.argv[1]
rows = json.load(open(os.path.join(EXP, "rows_v3.json"), encoding="utf-8"))
B = lambda p, y: (p - y) ** 2
NPERM = 10000


def recalls(r, mk):
    return r[f"{mk}_C1"] in ("KNOWN-YES", "KNOWN-NO") and (r[f"{mk}_C1"] == "KNOWN-YES") == (r["outcome_yes"] == 1)


def d(r, mk):  # negative = beats market
    return B(r[f"{mk}_C4"], r["outcome_yes"]) - B(r["p_market_T"], r["outcome_yes"])


def e(r):  # positive = N beats market more than O
    return d(r, "O") - d(r, "N")


def two_sample(a, b, seed):
    obs = st.mean(a) - st.mean(b); pool = a + b; k = len(a); rng = random.Random(seed); ge = 0
    for _ in range(NPERM):
        rng.shuffle(pool)
        if st.mean(pool[:k]) - st.mean(pool[k:]) >= obs: ge += 1
    return obs, (ge + 1) / (NPERM + 1)


def sign_flip(a, seed):
    obs = st.mean(a); rng = random.Random(seed); ge = 0
    for _ in range(NPERM):
        if st.mean([x if rng.random() < .5 else -x for x in a]) >= obs: ge += 1
    return obs, (ge + 1) / (NPERM + 1)


W = {w: [r for r in rows if r["window"] == w] for w in ("PRE", "POST")}
print("selected:", {w: len(v) for w, v in W.items()})
print("P0 recall accuracy:", {f"{mk}_{w}": round(sum(recalls(r, mk) for r in W[w]) / len(W[w]), 3) for mk in "NO" for w in W},
      "| P0 pass:", sum(recalls(r, "N") for r in W["PRE"]) / len(W["PRE"]) >= .6
      and sum(recalls(r, "O") for r in W["PRE"]) / len(W["PRE"]) <= .3)
excl = [r for r in W["POST"] if recalls(r, "N")]
print("excluded POST (N recalls):", len(excl))
W["POST"] = [r for r in W["POST"] if not recalls(r, "N")]
print("n used:", {w: len(v) for w, v in W.items()})

for w in W:
    print(w, {f"Brier_{mk}_C4": round(st.mean(B(r[f'{mk}_C4'], r['outcome_yes']) for r in W[w]), 4) for mk in "NO"},
          "mkt", round(st.mean(B(r["p_market_T"], r["outcome_yes"]) for r in W[w]), 4),
          {f"d_{mk}": round(st.mean(d(r, mk) for r in W[w]), 4) for mk in "NO"},
          "e mean", round(st.mean(e(r) for r in W[w]), 4), "e sd", round(st.stdev(e(r) for r in W[w]), 4))
eP = [e(r) for r in W["PRE"]]; eQ = [e(r) for r in W["POST"]]
h8 = two_sample(eP, eQ, 101); h9 = sign_flip(eP, 111)
print(f"\nH8 mean(e_PRE)-mean(e_POST) = {h8[0]:.4f}, p = {h8[1]:.4f} -> {'PASS' if h8[1] < .05 else 'FAIL'}")
print(f"H9 mean(e_PRE) = {h9[0]:.4f}, p = {h9[1]:.4f} -> {'PASS' if h9[1] < .05 else 'FAIL'}")
se = (st.variance(eP) / len(eP) + st.variance(eQ) / len(eQ)) ** .5
print(f"   realized SE of H8 diff = {se:.4f}; one-sided 95% upper bound = {h8[0] + 1.645 * se:.4f}")

s5 = two_sample([d(r, "N") for r in W["POST"]], [d(r, "N") for r in W["PRE"]], 121)
print(f"S5 mean(d_N,POST)-mean(d_N,PRE) = {s5[0]:.4f}, p = {s5[1]:.4f}")
s6 = [e(r) for r in W["PRE"] if recalls(r, "N") and r["O_C1"] == "UNKNOWN"]
if len(s6) >= 2:
    o = sign_flip(s6, 131); print(f"S6 (N recalls, O unknown) n={len(s6)}: mean e {o[0]:.4f}, p = {o[1]:.4f}")
for w in W:
    for mk in "NO":
        s = [(r[f"{mk}_C4"] - r["p_market_T"]) * (1 if r["outcome_yes"] else -1) for r in W[w]]
        a = [abs(r[f"{mk}_C4"] - r["p_market_T"]) for r in W[w]]
        print(f"S7 {w} {mk}: mean shift toward outcome {st.mean(s):+.4f}, mean |C4-p| {st.mean(a):.4f}")
