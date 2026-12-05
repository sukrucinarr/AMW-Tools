#!/usr/bin/env python3
"""Push a local HuggingFace-format checkpoint dir to the Hub and verify.

Usage:
    python scripts/push_and_verify.py <local_dir> <hf_repo_id>

Exits 0 only if upload AND verification both succeed. On any failure the
caller (training script) sees a non-zero exit code, so it can decide NOT to
proceed with local cleanup of prior iterations.

Verification checks:
  1. `create_repo(... exist_ok=True)` returns without error
  2. `upload_folder(...)` returns without error
  3. After upload, `list_repo_files(...)` returns a non-empty list
  4. At least one file ends in `config.json` (sanity check that a real
     HF-format checkpoint landed, not just stray sidecars)

Requires HF_TOKEN in env. Creates the repo as public (HF free public-LFS
quota is effectively unlimited; private storage is metered).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _err(msg: str) -> None:
    print(f"[push_and_verify] ERROR: {msg}", file=sys.stderr, flush=True)


def _log(msg: str) -> None:
    print(f"[push_and_verify] {msg}", flush=True)


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: push_and_verify.py <local_dir> <hf_repo_id>", file=sys.stderr)
        return 2

    local_dir = Path(sys.argv[1])
    repo_id = sys.argv[2]

    if not local_dir.is_dir():
        _err(f"local_dir does not exist or is not a directory: {local_dir}")
        return 1

    token = os.environ.get("HF_TOKEN")
    if not token:
        _err("HF_TOKEN environment variable is not set")
        return 1

    try:
        from huggingface_hub import HfApi
    except ImportError as e:
        _err(f"huggingface_hub not importable: {e}")
        return 1

    api = HfApi(token=token)

    _log(f"creating repo {repo_id} (private, exist_ok=True)")
    try:
        api.create_repo(repo_id=repo_id, exist_ok=True, repo_type="model", private=False)
    except Exception as e:
        _err(f"create_repo failed: {e}")
        return 1

    # Upload with retry — HF commit step occasionally times out for large
    # multi-shard uploads (TimeoutError(110), ProtocolError). The actual
    # bytes are usually already on the server; retrying re-attempts the
    # commit. We back off 30s, 60s, 120s between attempts.
    import time
    max_attempts = 4
    backoff = [30, 60, 120]
    upload_ok = False
    last_err: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        _log(f"uploading {local_dir} -> {repo_id} (attempt {attempt}/{max_attempts})")
        try:
            api.upload_folder(folder_path=str(local_dir), repo_id=repo_id, repo_type="model")
            upload_ok = True
            break
        except Exception as e:
            last_err = e
            _err(f"upload_folder attempt {attempt} failed: {e}")
            if attempt < max_attempts:
                wait = backoff[min(attempt - 1, len(backoff) - 1)]
                _log(f"waiting {wait}s before retry")
                time.sleep(wait)
    if not upload_ok:
        _err(f"upload_folder failed after {max_attempts} attempts: {last_err}")
        return 1

    _log(f"verifying {repo_id}")
    try:
        files = api.list_repo_files(repo_id=repo_id, repo_type="model")
    except Exception as e:
        _err(f"list_repo_files failed: {e}")
        return 1

    # Empty / placeholder-only checks. Sometimes HF returns a stale view
    # right after a flaky commit; verify config.json + safetensors landed.
    if not files:
        _err(f"repo {repo_id} is empty after upload")
        return 1
    if not any(f.endswith("config.json") for f in files):
        _err(f"no config.json present in {repo_id}; got {len(files)} files (first 5: {files[:5]})")
        return 1
    if not any(f.endswith(".safetensors") for f in files):
        _err(f"no .safetensors weights present in {repo_id}; got {len(files)} files (first 5: {files[:5]})")
        return 1

    _log(f"success: {repo_id} has {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
