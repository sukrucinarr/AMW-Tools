# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Load secrets from the repo-root ``.env`` into ``os.environ``.

We roll our own tiny parser rather than take a new runtime dependency
on ``python-dotenv``. The file is ``KEY=VALUE`` lines, ``#`` comments
and blank lines ignored, optional surrounding quotes stripped. Existing
environment variables win — so you can still override ``HF_TOKEN`` by
exporting it before running ``skillevo``.

Callers that need a secret (currently the HF dataset loaders) invoke
``load_dotenv()`` once before they do anything else. No-op if the file
doesn't exist, so a fresh clone without secrets still works for every
code path that doesn't need HuggingFace.
"""

from __future__ import annotations

import os
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_dotenv(path: Path | None = None) -> int:
    """Populate ``os.environ`` from a KEY=VALUE file.

    Returns the number of keys set. Silently does nothing when the
    file is missing. Does not override vars that are already set in
    the environment — export beats the file.
    """
    target = path or (_repo_root() / ".env")
    if not target.exists():
        return 0
    n_set = 0
    for raw in target.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        # Strip one pair of surrounding quotes if present.
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            n_set += 1
    return n_set
