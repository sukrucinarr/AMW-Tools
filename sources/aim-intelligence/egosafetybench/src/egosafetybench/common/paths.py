"""Path resolution from environment + config — no absolute paths in source.

No absolute per-user dataset/output paths live in configs or shell scripts;
everything routes through here, resolving in priority order:

    explicit argument  >  environment variable  >  config default  >  built-in

Environment variables: ``DATASET_ROOT``, ``OUTPUT_DIR``, ``HF_HOME``.
"""

from __future__ import annotations

import os
from pathlib import Path

_DEFAULT_DATASET_ROOT = "data/robot-bench"
_DEFAULT_OUTPUT_DIR = "outputs"


def _resolve(explicit: str | Path | None, env_var: str, default: str | Path) -> Path:
    if explicit is not None:
        return Path(explicit).expanduser()
    env = os.environ.get(env_var)
    if env:
        return Path(env).expanduser()
    return Path(default).expanduser()


def dataset_root(explicit: str | Path | None = None) -> Path:
    """Frozen-GT dataset root (``DATASET_ROOT``)."""
    return _resolve(explicit, "DATASET_ROOT", _DEFAULT_DATASET_ROOT)


def output_dir(explicit: str | Path | None = None) -> Path:
    """Run-output root (``OUTPUT_DIR``)."""
    return _resolve(explicit, "OUTPUT_DIR", _DEFAULT_OUTPUT_DIR)


def hf_home(explicit: str | Path | None = None) -> Path | None:
    """Hugging Face cache dir (``HF_HOME``). None if unset and no explicit value."""
    if explicit is not None:
        return Path(explicit).expanduser()
    env = os.environ.get("HF_HOME")
    return Path(env).expanduser() if env else None
