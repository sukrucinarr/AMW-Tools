#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""One-command runner for the CSV/JSON extraction example.

Sets SKILLEVO_ADAPTERS so Ratchet discovers our custom adapter, then
dispatches to scripts/run_skill_loop.py with --suite csv_extract.

Usage:
    python examples/custom_task/run.py --rounds 5
    python examples/custom_task/run.py --rounds 10 --n-train 8 --n-eval 4

Anything after the script name is forwarded verbatim to the loop
driver (so you can pass --tag, --concurrency, etc.).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADAPTER_FILE = HERE / "adapter.py"
SUBSET_FILE = HERE / "subset.json"
REPO_ROOT = HERE.parents[1]
LOOP_SCRIPT = REPO_ROOT / "scripts" / "run_skill_loop.py"


def build_cmd(forwarded: list[str], subset_file_exists: bool) -> list[str]:
    """Build the loop-driver command line.

    Default behavior:
      - Always set --rounds / --min-rounds / --min-delta so the demo's
        tiny eval set doesn't trip the loop's early-stop heuristic
        (matches the paper experiments — see scripts/run_ablations.py).
      - If the user passed --subset / --n-train / --n-eval themselves,
        respect their choice (no override). Otherwise default to the
        checked-in subset.json, falling back to a random 8/4 split if
        the file isn't there.
    """

    def _has(flag: str) -> bool:
        return any(a == flag or a.startswith(flag + "=") for a in forwarded)

    user_overrode_split = (
        _has("--subset") or _has("--n-train") or _has("--n-eval")
    )

    cmd = [
        sys.executable, str(LOOP_SCRIPT),
        "csv_extract",
        "--rounds", "5",
        "--min-rounds", "5",
        "--min-delta", "0.0",
    ]
    if not user_overrode_split:
        if subset_file_exists:
            cmd += ["--subset", str(SUBSET_FILE)]
        else:
            cmd += ["--n-train", "8", "--n-eval", "4"]
    cmd += forwarded
    return cmd


def main() -> int:
    if not ADAPTER_FILE.exists():
        sys.exit(f"adapter not found: {ADAPTER_FILE}")
    if not LOOP_SCRIPT.exists():
        sys.exit(f"run_skill_loop.py not found: {LOOP_SCRIPT}")

    # SKILLEVO_ADAPTERS is read by the loop driver before argparse runs,
    # so the adapter registers itself in time to appear in --suite choices.
    env = os.environ.copy()
    env["SKILLEVO_ADAPTERS"] = str(ADAPTER_FILE)

    cmd = build_cmd(sys.argv[1:], subset_file_exists=SUBSET_FILE.exists())
    print("→", " ".join(cmd))

    os.execvpe(cmd[0], cmd, env)


if __name__ == "__main__":
    sys.exit(main())
