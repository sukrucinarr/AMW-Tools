"""basal-2 / basal-omni code readout on Apple Silicon, in process, with the basal v2.0.0 engine's own pieces.

Same decision logic as experiment 06's run_basal.py, with what v2.0.0 changes for prompt-format-2 models:
  * prompt = basal.prompt.render(..., fmt) with the model's format from its basal.json ("prompt": 2: shorter system
    prompt, no answer instruction, option codes A, B, ...); assistant turn prefilled with {"answer": "
  * forward = basal.engine.EagerBackend (what `basal-serve --mode eager --device mps` runs): option-code logits taken
    in fp32 from the normalised last hidden state, Gemma final-logit softcap in fp32, left pads skipped in the
    positions. basal-omni (Gemma 4) loads text-only, through AutoModelForCausalLM, exactly as basal-serve does with
    --media off.
  * two option orders (original + reversed), batched in one call, mapped back to canonical order and averaged, then
    the model's CALIBRATION.o2.json temperature (per type, per option-count bucket for choice: basal.server.temperature)
    -> "probs" (main numbers, comparable with experiment 06's two-order rows)
  * order 1 alone with CALIBRATION.json (what basal-serve serves by default for format-2 models: --orders 1) is kept
    as "probs_o1" for the secondary table.
Options as in basal/run.py simple items: noul -> [yes-text, no-text], choice/score -> option texts.

Variants (what basal-serve does with the same request):
  --facts auto      state = basal.facts.inject(state)  (facts.py is unchanged from v1.5.0)
  --rule-in-state   the "Reguła: ..." part of the question moved to the end of the state (common.variant)

usage: ~/basal2-env/bin/python run_basal2.py --model Remek/basal-2.0-mini --set e03 --out raw_basal-2.0-mini_e03.jsonl
       sets: e03, e04, rules99, rc_orig, rc_changed
"""
import argparse
import importlib.metadata
import json
import time
from pathlib import Path

import torch
from huggingface_hub import snapshot_download

from basal.engine import EagerBackend
from basal.facts import inject
from basal.prompt import lang_of, letter_ids, model_format, render
from basal.server import temperature
from common import HERE, hardware, load_set, variant, write_jsonl


def temper(p, T):
    return torch.softmax(torch.log(p.clamp_min(1e-12)) / T, -1) if T != 1.0 else p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--dtype", default="bfloat16")
    ap.add_argument("--set", required=True)
    ap.add_argument("--facts", default="off", choices=["off", "auto"])
    ap.add_argument("--rule-in-state", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    md = Path(snapshot_download(a.model, allow_patterns=["*.json", "*.jinja", "*.safetensors", "SHA256SUMS"],
                                ignore_patterns=["think/*"]))
    rev = md.name
    fmt = model_format(md)
    cal1 = json.loads((md / "CALIBRATION.json").read_text())
    cal2p = md / "CALIBRATION.o2.json"
    cal2 = json.loads(cal2p.read_text()) if cal2p.exists() else cal1
    basal_json = json.loads((md / "basal.json").read_text())

    t0 = time.perf_counter()
    be = EagerBackend(str(md), dtype=a.dtype, device="mps")
    tok = be.tok
    torch.mps.synchronize()
    load_s = time.perf_counter() - t0

    def decide(it):
        state, question = variant(it, facts=a.facts == "auto", rule_in_state=a.rule_in_state, inject=inject)
        opts = it["options"]
        k = len(opts)
        lang = lang_of(state + question)
        perms = [list(range(k)), list(range(k))[::-1]]
        prompts = [render(tok, state, question, [opts[c] for c in p], lang, fmt) for p in perms]
        ids = [letter_ids(tok, pr, k, fmt) for pr in prompts]
        assert all(x is not None for x in ids), "option codes are not single tokens"
        outs = be.run(prompts, ids)
        torch.mps.synchronize()
        canon = []
        for perm, pp in zip(perms, outs):
            c = [0.0] * k
            for pos, j in enumerate(perm):
                c[j] = pp[pos]
            canon.append(c)
        n_in = len(tok(prompts[0], add_special_tokens=False).input_ids)
        T2, T1 = temperature(cal2, it["type"], k), temperature(cal1, it["type"], k)
        p2 = temper(torch.tensor([sum(x) / 2 for x in zip(*canon)]), T2).tolist()
        p1 = temper(torch.tensor(canon[0]), T1).tolist()
        return p2, p1, canon, n_in, T2, T1, state != it["state"]

    items = load_set(a.set)
    if a.limit:
        items = items[: a.limit]
    for it in items[:2]:  # warm-up (not timed)
        decide(it)
    rows = []
    for it in items:
        t = time.perf_counter()
        probs, probs_o1, canon, n_in, T2, T1, changed = decide(it)
        lat = (time.perf_counter() - t) * 1000
        pred = max(range(len(probs)), key=probs.__getitem__)
        pred_o1 = max(range(len(probs_o1)), key=probs_o1.__getitem__)
        rows.append({"id": it["id"], "category": it["category"], "type": it["type"],
                     "gold": it["gold"], "pred": pred, "correct": pred == it["gold"],
                     "p_pred": probs[pred], "p_gold": probs[it["gold"]], "probs": probs,
                     "pred_order1_only": pred_o1, "p_pred_order1_only": probs_o1[pred_o1], "probs_o1": probs_o1,
                     "probs_per_order_raw": canon, "temperature_o2": T2, "temperature_o1": T1,
                     "state_modified": changed, "latency_ms": lat, "input_tokens": n_in, "output_tokens": 0})
        print(f'{it["id"]} gold={it["gold"]} pred={pred} p={probs[pred]:.3f} {lat:.0f}ms', flush=True)
    meta = {"system": a.model, "hf_revision": rev, "dtype": a.dtype, "device": "mps", "engine": "basal.engine.EagerBackend",
            "basal_version": importlib.metadata.version("basal"), "prompt_format": fmt, "orders": 2,
            "set": a.set, "facts": a.facts, "rule_in_state": a.rule_in_state,
            "calibration_o2": cal2p.name if cal2p.exists() else "CALIBRATION.json",
            "temperatures_o2": {"per_prim": cal2.get("temperature_per_prim"), "per_bucket": cal2.get("temperature_per_bucket")},
            "temperatures_o1": {"per_prim": cal1.get("temperature_per_prim"), "per_bucket": cal1.get("temperature_per_bucket")},
            "thresholds_o2": {k: v.get("confidence") for k, v in (cal2.get("thresholds") or {}).items()},
            "thresholds_o1": {k: v.get("confidence") for k, v in (cal1.get("thresholds") or {}).items()},
            "basal_json": basal_json, "load_s": load_s, "torch": torch.__version__,
            "transformers": importlib.metadata.version("transformers"), "hardware": hardware()}
    write_jsonl(HERE / a.out, rows)
    (HERE / a.out).with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    acc = sum(r["correct"] for r in rows) / len(rows)
    acc1 = sum(r["pred_order1_only"] == r["gold"] for r in rows) / len(rows)
    print(f"load {load_s:.1f}s  acc {acc:.3f}  acc_order1 {acc1:.3f}")


if __name__ == "__main__":
    main()
