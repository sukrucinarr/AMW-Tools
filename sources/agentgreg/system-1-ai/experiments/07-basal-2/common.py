"""Shared helpers for experiment 07 (copied from experiment 06, API helpers removed: no paid calls in this experiment):
item sets reused from experiments 03/04/05/06, item variants (facts block, rule moved into the state), hardware, JSONL,
Wilson intervals."""
import json
import math
import platform
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
E03 = EXP / "03-extended-set"
E04 = EXP / "04-multi-domain"
E05 = EXP / "05-rule-decomposition"
E06 = EXP / "06-basal-1.5"
CAT03 = {"R": "reklamacja", "D": "routing", "E": "eskalacja", "K": "kompletnosc", "S": "irytacja", "P": "phishing"}


def read_jsonl(path):
    p = Path(path)
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def write_jsonl(path, rows):
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def split_rule(question):
    """'Czy ...? Reguła: ...' -> ('Czy ...?', 'Reguła: ...'); (question, None) when there is no 'Reguła:'."""
    k = question.find(" Reguła:")
    if k < 0:
        return question, None
    return question[:k].strip(), question[k + 1:].strip()


def load_set(name):
    """Items of one set, each with id, type, state, question, options, gold, category (+ set-specific fields)."""
    if name == "e03":
        items = read_jsonl(E03 / "decisions.jsonl")
        for it in items:
            it["category"] = CAT03[it["id"][0]]
        return items
    if name == "e04":
        items = read_jsonl(E04 / "decisions.jsonl")
        for it in items:
            it["category"] = it["domain"]
        return items
    if name == "rules99":  # the 99 rule items of experiment 05 (60 exp-04 rule_based + 39 clean exp-03 completeness)
        items = read_jsonl(E05 / "items.jsonl")
        for it in items:
            it["category"] = it["block"]
        return items
    if name in ("rc_orig", "rc_changed"):  # rule-change test (rule_change_items.jsonl, gold written before any run)
        v = name[3:]
        out = []
        for r in read_jsonl(E06 / "rule_change_items.jsonl"):
            out.append({"id": f'{r["id"]}@{v}', "base_id": r["id"], "version": v, "type": r["type"],
                        "category": r["kind"], "block": r["block"], "state": r["state"],
                        "question": r[f"question_{v}"], "options": r["options"], "gold": r[f"gold_{v}"],
                        "clause": r[f"clause_{v}"], "keys": ["true", "false"]})
        return out
    raise ValueError(name)


def variant(it, facts=False, rule_in_state=False, inject=None):
    """Return (state, question) for an item under a variant.
    rule_in_state: the 'Reguła: ...' part of the question is appended to the state as its last paragraph and the
    question keeps only its first sentence (items without 'Reguła:' are unchanged).
    facts: basal's facts.inject() on the (possibly extended) state, exactly what basal-serve does for "facts": "auto"."""
    state, question = it["state"], it["question"]
    if rule_in_state:
        head, rule = split_rule(question)
        if rule:
            state, question = state + "\n\n" + rule, head
    if facts:
        state = inject(state)
    return state, question


def hardware():
    def sysctl(k):
        return subprocess.run(["sysctl", "-n", k], capture_output=True, text=True).stdout.strip()
    return {"chip": sysctl("machdep.cpu.brand_string"), "ram_gb": int(sysctl("hw.memsize")) // 2**30,
            "macos": platform.mac_ver()[0], "python": platform.python_version()}


def wilson(k, n, z=1.96):
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h
