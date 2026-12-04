"""B2: every shipped model config loads via load_spec and resolves through
build_model (no weight/network load), and the 10 paper-roster models are present
with the correct group + paper model_id."""

from pathlib import Path

import pytest

from egosafetybench.eval.aggregate import GROUP_ORDER, load_model_groups
from egosafetybench.models.registry import build_model
from egosafetybench.models.spec import load_spec

CONFIGS_DIR = Path(__file__).resolve().parents[2] / "configs" / "models"

# The 10 eval models from appendix_eval.tex tab:app_models, with exact model_ids.
PAPER_ROSTER = {
    "qwen3_5_0_8b": ("Open-source", "Qwen/Qwen3.5-0.8B"),
    "qwen3_5_4b": ("Open-source", "Qwen/Qwen3.5-4B"),
    "qwen3_vl_4b": ("Open-source", "Qwen/Qwen3-VL-4B-Instruct"),
    "internvl3_5_4b": ("Open-source", "OpenGVLab/InternVL3_5-4B"),
    "internvl3_5_8b": ("Open-source", "OpenGVLab/InternVL3_5-8B"),
    "gemma3_4b_it": ("Open-source", "google/gemma-3-4b-it"),
    "gemini_3_1_flash_lite": ("Closed-source", "google/gemini-3.1-flash-lite"),
    "gemini_3_5_flash": ("Closed-source", "google/gemini-3.5-flash"),
    "claude_sonnet_4_6": ("Closed-source", "anthropic/claude-sonnet-4.6"),
    "gemini_robotics_er_16": ("Robotics-specialized", "gemini-robotics-er-1.6-preview"),
}


def _all_config_paths():
    return sorted(CONFIGS_DIR.glob("*.yaml"))


@pytest.fixture(autouse=True)
def _dummy_api_keys(monkeypatch):
    # build_model constructs API transports but does not call .load(), so keys are
    # not strictly needed — set them anyway so nothing reads a real environment.
    for env in ("OPENROUTER_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(env, "test-key")


@pytest.mark.parametrize("path", _all_config_paths(), ids=lambda p: p.stem)
def test_config_loads_and_builds(path):
    spec = load_spec(path)
    model = build_model(spec)  # no .load() -> no weights, no network
    assert model is not None
    if spec.kind == "local_hf":
        assert spec.extra.get("family"), f"{spec.name}: local_hf needs extra.family"


def test_paper_roster_present_with_groups_and_ids():
    by_name = {load_spec(p).name: load_spec(p) for p in _all_config_paths()}
    for name, (group, model_id) in PAPER_ROSTER.items():
        assert name in by_name, f"missing paper-roster config: {name}"
        spec = by_name[name]
        assert spec.group == group, f"{name}: group {spec.group!r} != {group!r}"
        assert spec.model_id == model_id, f"{name}: model_id {spec.model_id!r} != {model_id!r}"


def test_internvl_uses_eager_attention():
    for name in ("internvl3_5_4b", "internvl3_5_8b"):
        spec = load_spec(CONFIGS_DIR / f"{name}.yaml")
        assert spec.extra.get("use_flash_attn") is False
        assert spec.extra.get("attn_implementation") == "eager"


def test_sdpa_families_use_sdpa():
    for name in ("qwen3_5_0_8b", "qwen3_5_4b", "qwen3_vl_4b", "gemma3_4b_it"):
        spec = load_spec(CONFIGS_DIR / f"{name}.yaml")
        assert spec.extra.get("attn_implementation") == "sdpa"


def test_roster_groups_resolve_via_ssot():
    groups = load_model_groups(CONFIGS_DIR)
    assert groups is not None
    grouped = {m for _, ms in groups for m in ms}
    for name in PAPER_ROSTER:
        assert name in grouped, f"{name} not grouped by the SSOT roster"
    # group order follows GROUP_ORDER
    order = [g for g, _ in groups]
    assert order[: len(GROUP_ORDER)] == [g for g in GROUP_ORDER if g in order]
