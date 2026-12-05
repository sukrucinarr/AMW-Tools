#!/usr/bin/env python3
"""
Run the PQSG pipeline on user-supplied prompts and videos.

  python scripts/run.py --input my_data.json --output results.json

Input format (JSON list of objects):
  [
    {"id": 1, "prompt": "A ball drops onto sand...", "video_path": "videos/v1.mp4"},
    {"id": 2, "prompt": "A car accelerates...", "video_path": "videos/v2.mp4"}
  ]

Required fields per entry:
  - prompt:     text describing the intended scene
  - video_path: path to the video file (.mp4/.mov/.webm/.avi)
Optional fields:
  - id: arbitrary identifier (defaults to list index)
  - model: tag preserved in output (e.g. "sora2", "veo3")

Output: list of input entries augmented with:
  - psg:     generated PQSG (nodes + edges)
  - answers: per-category yes/no answers with reasoning
  - score:   tree-based PQSG score (0-1)

Environment:
  GOOGLE_API_KEY  - required for Gemini QG (default) and Gemini QA
  OPENAI_API_KEY  - required only if --qa gpt5

Resume: re-running with the same --output skips entries already scored.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from pqsg import generate_psg, answer_psg_gemini, answer_psg_gpt5, tree_score  # noqa: E402


def load_or_init(path):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return None


def save_json(obj, path):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", "-i", required=True, help="JSON list of {prompt, video_path}")
    ap.add_argument("--output", "-o", required=True, help="output path for scored results")
    ap.add_argument("--qg", default="gemini-2.5-flash",
                    help="QG model: gemini-2.5-flash (default) or gpt-5")
    ap.add_argument("--qa", default="gemini",
                    choices=["gemini", "gpt5"],
                    help="QA backend: gemini (default, native video) or gpt5 (frame-based)")
    ap.add_argument("--qa-model", default=None,
                    help="QA model override (default: gemini-2.5-flash or gpt-5)")
    args = ap.parse_args()

    with open(args.input) as f:
        entries = json.load(f)
    if not isinstance(entries, list):
        print("ERROR: --input must be a JSON list")
        sys.exit(1)

    # Normalize and assign ids
    for i, e in enumerate(entries):
        e.setdefault("id", i + 1)
        if "prompt" not in e or "video_path" not in e:
            print(f"ERROR: entry {i} missing 'prompt' or 'video_path'")
            sys.exit(1)

    # Load existing output for resume
    out_data = load_or_init(args.output)
    if out_data is None:
        out_data = [{} for _ in entries]
    while len(out_data) < len(entries):
        out_data.append({})

    qa_model = args.qa_model or ("gemini-2.5-flash" if args.qa == "gemini" else "gpt-5")

    print(f"Pipeline: QG={args.qg}  QA={qa_model}  ({len(entries)} entries)")
    for i, entry in enumerate(entries):
        if out_data[i].get("answers"):
            print(f"[{i+1}/{len(entries)}] id={entry.get('id')} already scored, skipping")
            continue

        if not os.path.exists(entry["video_path"]):
            print(f"[{i+1}/{len(entries)}] MISSING VIDEO: {entry['video_path']}")
            out_data[i] = {**entry, "error": "video_not_found"}
            save_json(out_data, args.output)
            continue

        print(f"[{i+1}/{len(entries)}] id={entry.get('id')}  prompt={entry['prompt'][:60]}...")

        # 1. QG
        try:
            psg = generate_psg(entry["prompt"], model=args.qg)
            n_q = sum(len(v) for v in psg.get("nodes", {}).values())
            print(f"    QG: {n_q} questions")
        except Exception as e:
            print(f"    QG FAILED: {e}")
            out_data[i] = {**entry, "error": f"qg_failed: {e}"}
            save_json(out_data, args.output)
            continue

        # 2. QA
        try:
            if args.qa == "gemini":
                qa_result = answer_psg_gemini(entry["video_path"], psg, model=qa_model)
            else:
                qa_result = answer_psg_gpt5(entry["video_path"], psg, model=qa_model)
        except Exception as e:
            print(f"    QA FAILED: {e}")
            out_data[i] = {**entry, "psg": psg, "error": f"qa_failed: {e}"}
            save_json(out_data, args.output)
            continue

        # 3. Score (tree-based)
        score = tree_score(qa_result["answers"], psg.get("edges", []))
        print(f"    Score: {score:.3f}")

        out_data[i] = {
            **entry,
            "psg": psg,
            "answers": qa_result["answers"],
            "score": score,
        }
        save_json(out_data, args.output)
        time.sleep(1)

    n_done = sum(1 for o in out_data if o.get("answers"))
    n_failed = sum(1 for o in out_data if o.get("error"))
    print(f"\nDone. {n_done}/{len(entries)} scored, {n_failed} failed. Output: {args.output}")


if __name__ == "__main__":
    main()
