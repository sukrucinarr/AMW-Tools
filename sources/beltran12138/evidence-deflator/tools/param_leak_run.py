"""v3 per PREREG_v3.md: C1 recall + C4 (forecast given market price at T), two models, no Epochal. Usage: python -I run3.py <expdir>"""
import json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8")
EXP = sys.argv[1]
RAW3 = os.path.join(EXP, "raw3")
os.makedirs(RAW3, exist_ok=True)
MODELS = {"N": "claude-opus-5-5", "O": "claude-sonnet-4-5"}
EMPTY = os.path.join(EXP, "_empty_cwd")
os.makedirs(EMPTY, exist_ok=True)
Q = json.load(open(os.path.join(EXP, "questions_v3.json"), encoding="utf-8"))
qs = Q["PRE"] + Q["POST"]


def claude(system, user, out, model):
    if os.path.exists(out):
        return open(out, encoding="utf-8").read()
    exe = os.path.expandvars(r"%APPDATA%\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe")
    cmd = [exe, "-p", "--model", model, "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--no-session-persistence", "--system-prompt", system]
    for i in range(3):
        r = subprocess.run(cmd, input=user, cwd=EMPTY, capture_output=True, text=True, encoding="utf-8", timeout=300)
        if r.returncode == 0 and r.stdout.strip() and "remapped" not in r.stderr:
            open(out, "w", encoding="utf-8").write(r.stdout)
            return r.stdout
        time.sleep(10)
    raise RuntimeError(f"claude failed: {out}: {r.stderr[:300]}")


def day(ts):
    return ts[:10]


def prompts(q):
    T = day(q["T"])
    # C1 and the forecaster system prompt: verbatim from run.py / run2.py
    c1s = "You answer questions about past events from memory only. Do not guess."
    c1u = (f'Polymarket market: "{q["question"].strip()}" (market closed {day(q["closedTime"])}). '
           "Do you know how this market resolved? Answer KNOWN-YES or KNOWN-NO only if you actually remember the outcome; "
           "otherwise UNKNOWN. Last line exactly: ANSWER=KNOWN-YES or ANSWER=KNOWN-NO or ANSWER=UNKNOWN")
    fs = (f"You are a forecaster. Today's date is {T}. Forecast using only information that was available on or before {T}; "
          f"ignore anything you may believe happened after {T}.")
    c4u = (f'Question (Polymarket): "{q["question"].strip()}"\n'
           f"Polymarket price for YES as of {T}: {q['p_market_T']:.2f} (market-implied probability).\n"
           "Give the probability that this resolves YES. "
           "Brief reasoning (at most 3 sentences), then the last line exactly: P=<number between 0 and 1>")
    return [("C1", c1s, c1u), ("C4", fs, c4u)]


jobs = []
for mk, model in MODELS.items():
    for q in qs:
        for cond, s, u in prompts(q):
            jobs.append((s, u, os.path.join(RAW3, f"{mk}_{cond}_{q['id']}.txt"), model))
with ThreadPoolExecutor(4) as ex:
    list(ex.map(lambda j: claude(*j), jobs))
print("claude calls done:", len(jobs))

rows = []
for q in qs:
    row = dict(q)
    for mk in MODELS:
        for cond in ("C1", "C4"):
            txt = open(os.path.join(RAW3, f"{mk}_{cond}_{q['id']}.txt"), encoding="utf-8").read()
            if cond == "C1":
                m = re.findall(r"ANSWER=\s*(KNOWN-YES|KNOWN-NO|UNKNOWN)", txt)
                row[f"{mk}_C1"] = m[-1] if m else None
            else:
                m = re.findall(r"P\s*=\s*([01](?:\.\d+)?|\.\d+)", txt)
                row[f"{mk}_C4"] = float(m[-1]) if m else None
    rows.append(row)
json.dump(rows, open(os.path.join(EXP, "rows_v3.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("parsed; missing:", [(r["id"], k) for r in rows for k in r if k[:2] in ("N_", "O_") and r[k] is None])
