# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Pre-flight environment checks for Ratchet.

Runs in <30 seconds and prints one consolidated table so the user can
fix every misconfiguration in a single round-trip instead of
discovering them one at a time during a training run.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Callable, Literal

Severity = Literal["ok", "warn", "fail", "skip"]


@dataclass
class CheckResult:
    name: str
    severity: Severity
    detail: str


_GLYPH = {"ok": "✓", "warn": "!", "fail": "✗", "skip": "-"}


def _check_python() -> CheckResult:
    v = sys.version_info
    if (v.major, v.minor) >= (3, 10):
        return CheckResult("Python 3.10+", "ok", f"{v.major}.{v.minor}.{v.micro}")
    return CheckResult(
        "Python 3.10+", "fail", f"found {v.major}.{v.minor}.{v.micro}"
    )


def _check_skillevo_import() -> CheckResult:
    try:
        import skillevo  # noqa: F401
        return CheckResult("skillevo package", "ok", "importable")
    except ImportError as e:
        return CheckResult("skillevo package", "fail", str(e))


def _check_aws_credentials() -> CheckResult:
    try:
        import boto3
    except ImportError:
        return CheckResult("AWS credentials", "fail", "boto3 not installed (pip install -e '.[bedrock]')")
    session = boto3.session.Session()
    creds = session.get_credentials()
    if creds is None:
        return CheckResult(
            "AWS credentials", "fail",
            "none found — set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY, AWS_PROFILE, or use an IAM role",
        )
    method = getattr(creds, "method", "unknown")
    return CheckResult("AWS credentials", "ok", f"resolved via {method}")


def _check_aws_region() -> CheckResult:
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
    if region:
        return CheckResult("AWS_REGION", "ok", region)
    return CheckResult(
        "AWS_REGION", "warn",
        "not set — boto3 will use ~/.aws/config or fail; export AWS_REGION=us-east-1",
    )


def _bedrock_text_probe(model_id: str, region: str) -> CheckResult:
    """One-token Bedrock call. Returns ok / fail with helpful detail."""
    try:
        from skillevo.llm.client import BedrockLLMClient
    except ImportError as e:
        return CheckResult(f"Bedrock: {model_id}", "fail", f"import: {e}")
    try:
        client = BedrockLLMClient(
            model_id=model_id, region=region,
            fallback_model_id=None, max_retries=1, max_tokens=8,
        )
        client.complete("ping", system="reply with the single word: pong")
        return CheckResult(f"Bedrock: {model_id}", "ok", "1-token probe OK")
    except Exception as e:
        msg = str(e)
        if "AccessDenied" in msg or "not authorized" in msg.lower():
            return CheckResult(
                f"Bedrock: {model_id}", "fail",
                "AccessDenied — request model access in the Bedrock console for this region",
            )
        if "ResourceNotFound" in msg or "model identifier" in msg.lower():
            return CheckResult(
                f"Bedrock: {model_id}", "fail",
                "model not found in this region — verify AWS_REGION supports this model",
            )
        if "ExpiredToken" in msg or "InvalidSignature" in msg:
            return CheckResult(f"Bedrock: {model_id}", "fail", f"credentials issue: {type(e).__name__}")
        # Truncate long boto traces for readability
        short = msg.splitlines()[0][:120]
        return CheckResult(f"Bedrock: {model_id}", "fail", short)


def _bedrock_embed_probe() -> CheckResult:
    try:
        from skillevo.llm.embedding import BedrockEmbedder
    except ImportError as e:
        return CheckResult("Bedrock: cohere embed-v4", "fail", f"import: {e}")
    try:
        embedder = BedrockEmbedder()
        vec = embedder.embed("ping")
        return CheckResult("Bedrock: cohere embed-v4", "ok", f"{len(vec)}-dim probe OK")
    except Exception as e:
        msg = str(e).splitlines()[0][:120]
        return CheckResult("Bedrock: cohere embed-v4", "fail", msg)


def _check_hf_token() -> CheckResult:
    if os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"):
        return CheckResult("HF_TOKEN", "ok", "set")
    return CheckResult(
        "HF_TOKEN", "warn",
        "not set — anonymous HuggingFace downloads may rate-limit on long runs",
    )


def _check_docker() -> CheckResult:
    import shutil, subprocess
    if shutil.which("docker") is None:
        return CheckResult("Docker", "fail", "`docker` not on PATH")
    try:
        r = subprocess.run(
            ["docker", "ps"], capture_output=True, text=True, timeout=5
        )
        if r.returncode == 0:
            return CheckResult("Docker", "ok", "daemon reachable")
        return CheckResult(
            "Docker", "fail",
            (r.stderr.strip().splitlines() or ["docker ps failed"])[0][:120],
        )
    except subprocess.TimeoutExpired:
        return CheckResult("Docker", "fail", "`docker ps` timed out (daemon unresponsive)")


def _check_git() -> CheckResult:
    import shutil, subprocess
    if shutil.which("git") is None:
        return CheckResult("git", "fail", "not on PATH (needed for SWE-bench repo checkout)")
    try:
        r = subprocess.run(
            ["git", "--version"], capture_output=True, text=True, timeout=5
        )
        return CheckResult("git", "ok", r.stdout.strip())
    except Exception as e:
        return CheckResult("git", "fail", str(e))


def _print_result(r: CheckResult) -> None:
    glyph = _GLYPH[r.severity]
    print(f"{glyph} {r.name:<28} {r.detail}")


def _load_dotenv_check() -> CheckResult:
    """Load .env into os.environ before the rest of the checks read it."""
    try:
        from skillevo.core.env import load_dotenv
    except ImportError:
        return CheckResult(".env", "skip", "skillevo not importable; skipping")
    n = load_dotenv()
    if n == 0:
        return CheckResult(".env", "skip", "no .env at repo root (skip)")
    return CheckResult(".env", "ok", f"loaded {n} key(s) from repo-root .env")


def run(suite: str | None) -> int:
    """Run all checks. ``suite`` filters Docker/git checks (only run for swebench)."""
    print("Running Ratchet pre-flight checks…\n")

    checks: list[Callable[[], CheckResult]] = [
        _check_python,
        _check_skillevo_import,
        _load_dotenv_check,        # must run before HF_TOKEN / AWS_REGION reads
        _check_aws_credentials,
        _check_aws_region,
        _check_hf_token,
    ]

    # Bedrock probes only run if credentials + region looked plausible —
    # otherwise the failure has nothing to do with model access and just
    # noises up the report.
    results: list[CheckResult] = [c() for c in checks]
    creds_ok = next((r for r in results if r.name == "AWS credentials"), None)
    if creds_ok and creds_ok.severity == "ok":
        from skillevo.core.config import get_config
        cfg = get_config()
        region = cfg.bedrock_region
        results.append(_bedrock_text_probe(cfg.bedrock_llm_model_id, region))
        if cfg.bedrock_fallback_model_id and cfg.bedrock_fallback_model_id != cfg.bedrock_llm_model_id:
            results.append(_bedrock_text_probe(cfg.bedrock_fallback_model_id, region))
        results.append(_bedrock_embed_probe())
    else:
        for label in ("Bedrock: primary", "Bedrock: fallback", "Bedrock: cohere embed-v4"):
            results.append(CheckResult(label, "skip", "skipped — fix AWS credentials first"))

    # Suite-specific extras
    if suite == "swebench":
        results.append(_check_docker())
        results.append(_check_git())
    else:
        results.append(CheckResult("Docker", "skip", "only needed for swebench"))

    for r in results:
        _print_result(r)

    n_fail = sum(r.severity == "fail" for r in results)
    n_warn = sum(r.severity == "warn" for r in results)
    print()
    if n_fail:
        print(f"{n_fail} failure(s), {n_warn} warning(s) — fix failures before running.")
        return 1
    if n_warn:
        print(f"All required checks passed; {n_warn} warning(s).")
    else:
        print("All checks passed.")
    return 0
