"""typesafe-local: typed, calibrated decisions from a local model.

This module is imported before anything else in the package, so it is where we
pin every cache Hugging Face would otherwise scatter across your home
directory. Everything this project downloads lands in `.hf_cache/` next to the
code, which means `./cleanup.sh` (or deleting this folder) really does remove
all of it.
"""

import os
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_CACHE = _PROJECT_ROOT / ".hf_cache"

# setdefault, so an explicit HF_HOME in your shell still wins.
os.environ.setdefault("HF_HOME", str(_CACHE))
os.environ.setdefault("HF_HUB_CACHE", str(_CACHE / "hub"))
os.environ.setdefault("XDG_CACHE_HOME", str(_PROJECT_ROOT / ".cache"))

PROJECT_ROOT = _PROJECT_ROOT
CACHE_DIR = _CACHE

__all__ = ["CACHE_DIR", "PROJECT_ROOT"]
