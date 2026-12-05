"""Model registry, price table, and run configuration.

Prices are USD per million tokens, taken from the Tinker Models & Pricing page and
verified on 2026-08-09. They move — Tinker raised prefill/sample ~50% and train ~10%
on 2026-07-17 — so `verify_pricing.py` re-checks the published table, and the measured
cost recorded in Appendix H of the paper is what budgets should actually key off.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# The released per-problem records. A new experiment writes per-sample records, and should
# be pointed somewhere else with LEDGER_RUNS_DIR so that a working directory of raw runs
# never has to be mixed with the reduced files this repository distributes.
RUNS_DIR = Path(os.environ.get("LEDGER_RUNS_DIR") or REPO_ROOT / "results")
DOCS_DIR = REPO_ROOT / "docs"

# The study's spend ceiling and the threshold above which a run needs
# explicit approval before launching. Enforced in `evaluate.estimate_cost`.
TOTAL_BUDGET_USD = 4_500.0
LARGE_CALL_THRESHOLD_USD = 300.0


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """USD per million tokens."""

    prefill: float
    sample: float
    train: float
    context: int

    def cost(self, prompt_tokens: int, completion_tokens: int, train_tokens: int = 0) -> float:
        return (
            prompt_tokens * self.prefill
            + completion_tokens * self.sample
            + train_tokens * self.train
        ) / 1_000_000


# Only the models we might plausibly use. Qwen3-8B is the workhorse: at $0.60/M sample
# it is the cheapest sensible backbone, and sampling dominates this project's cost.
TINKER_PRICING: dict[str, ModelPricing] = {
    "Qwen/Qwen3-8B": ModelPricing(prefill=0.195, sample=0.60, train=0.44, context=32_000),
    "Qwen/Qwen3.5-4B": ModelPricing(prefill=0.33, sample=1.005, train=0.737, context=64_000),
    "Qwen/Qwen3.5-9B": ModelPricing(prefill=0.66, sample=1.995, train=1.463, context=64_000),
    # Second backbone: non-Qwen diversity, and cheaper to sample than Qwen3.5-9B.
    # This matters more than usual since Llama was retired from Tinker on 2026-06-12.
    "openai/gpt-oss-20b": ModelPricing(prefill=0.18, sample=0.45, train=0.396, context=32_000),
    # Distillation teacher: far stronger than the Qwen3-8B student and an order of
    # magnitude cheaper to sample than Qwen3.5-397B ($7.50/M).
    "openai/gpt-oss-120b": ModelPricing(prefill=0.33, sample=0.84, train=0.737, context=32_000),
    "nvidia/Nemotron-3-Nano-30B": ModelPricing(
        prefill=0.195, sample=0.495, train=0.44, context=64_000
    ),
    # Listed as retired in the docs (12 June 2026) but still served and trainable —
    # verified by a live train+sample round trip on 2026-08-09. Pricing is NOT published
    # for retired models, so these use Qwen3-8B's rates as a deliberate **overestimate**
    # (both are smaller, so real cost should be lower). Recorded spend on these models is
    # an upper bound, not a measurement.
    "meta-llama/Llama-3.2-3B": ModelPricing(
        prefill=0.195, sample=0.60, train=0.44, context=32_000
    ),
    "Qwen/Qwen3-30B-A3B": ModelPricing(
        prefill=0.195, sample=0.60, train=0.44, context=32_000
    ),
}

# Backbones whose price is an assumption rather than a published figure.
UNPRICED_MODELS = frozenset({"meta-llama/Llama-3.2-3B", "Qwen/Qwen3-30B-A3B"})

WORKHORSE_MODEL = "Qwen/Qwen3-8B"
SECOND_BACKBONE = "openai/gpt-oss-20b"

# Local pilot tier. A small development GPU, so this is where debugging happens and
# nothing more; anything at 8B goes to the hosted service.
LOCAL_PILOT_MODEL = "Qwen/Qwen3-0.6B"
LOCAL_FALLBACK_MODEL = "Qwen/Qwen3-1.7B"  # if 0.6B is too weak to show transitions


@dataclass(slots=True)
class EvalConfig:
    """One pass@k evaluation sweep."""

    model: str = WORKHORSE_MODEL
    k: int = 128
    temperature: float = 0.8
    top_p: float = 0.95
    max_tokens: int = 1_500  # capped for cost; truncation is logged per record
    n_problems: int = 200
    seed: int = 0
    include_greedy: bool = True  # the conservative binary ledger, 1 extra sample each

    @property
    def samples_per_problem(self) -> int:
        return self.k + (1 if self.include_greedy else 0)


@dataclass(slots=True)
class RunConfig:
    """A full audit run: one method, one backbone, several checkpoints."""

    run_id: str
    method: str
    eval: EvalConfig = field(default_factory=EvalConfig)
    n_checkpoints: int = 4  # t=0 is the base model, so this is 3 evolution steps
    notes: str = ""

    @property
    def run_dir(self) -> Path:
        return RUNS_DIR / self.run_id

    @property
    def records_path(self) -> Path:
        return self.run_dir / "records.jsonl"

    @property
    def manifest_path(self) -> Path:
        return self.run_dir / "manifest.json"

    @property
    def cost_path(self) -> Path:
        return self.run_dir / "cost.json"
