"""Tinker round-trip check: train one step, sample from the result, measure the cost.

Run this before anything else that spends money. It answers three questions that the
published price table cannot:

1. Does the full loop we depend on actually work end to end — LoRA training client,
   `forward_backward`, `optim_step`, `save_weights_and_get_sampling_client`, `sample`?
   Every audited method needs exactly this shape, so a failure here is a hard blocker.
2. What does a completion really cost? Projections assume completions run to the token
   cap; real ones are shorter, and prefill on repeated samples is billed at the cached
   rate. Both push the true cost below the estimate, and budgets should key off the
   measured figure recorded in the study log.
3. How long does a request take? Wall-clock per request sets the concurrency needed to
   keep a pass@k sweep to minutes rather than days.

Usage:
    export TINKER_API_KEY=...
    python -m ledger.verify_tinker --model Qwen/Qwen3-8B
"""

from __future__ import annotations

import argparse
import os
import time

from .config import DOCS_DIR, TINKER_PRICING, WORKHORSE_MODEL
from .records import write_json_atomic


def verify(model: str = WORKHORSE_MODEL, *, n_samples: int = 4, max_tokens: int = 128) -> dict:
    import tinker

    if not os.environ.get("TINKER_API_KEY"):
        raise RuntimeError(
            "TINKER_API_KEY is not set. Export it, then re-run:\n"
            "    export TINKER_API_KEY=<key>\n"
            "    python -m ledger.verify_tinker"
        )

    pricing = TINKER_PRICING[model]
    report: dict = {"model": model, "steps": {}}
    service = tinker.ServiceClient()

    started = time.time()
    training = service.create_lora_training_client(base_model=model, rank=16)
    tokenizer = training.get_tokenizer()
    report["steps"]["create_training_client_s"] = round(time.time() - started, 2)

    # One tiny training step. The content is irrelevant — we are checking that the
    # gradient path is wired up, not teaching the model anything.
    text = "Question: What is 2 + 2?\nAnswer: 4"
    tokens = tokenizer.encode(text)
    datum = tinker.Datum(
        model_input=tinker.ModelInput.from_ints(tokens[:-1]),
        loss_fn_inputs={
            "weights": [1.0] * (len(tokens) - 1),
            "target_tokens": tokens[1:],
        },
    )

    started = time.time()
    fb = training.forward_backward([datum], loss_fn="cross_entropy").result()
    training.optim_step(tinker.AdamParams(learning_rate=1e-4)).result()
    report["steps"]["train_step_s"] = round(time.time() - started, 2)
    report["train_tokens"] = len(tokens)
    # Per-datum loss lives in `loss_fn_outputs` as TensorData; `loss_fn_output_type` is
    # just the record's class name. Averaged across datums so this stays a single number
    # whether we pass one example or a batch.
    losses = []
    for output in fb.loss_fn_outputs:
        value = output.get("loss") if hasattr(output, "get") else None
        if value is not None:
            array = value.to_numpy() if hasattr(value, "to_numpy") else value
            losses.append(float(array.mean() if hasattr(array, "mean") else array))
    report["loss"] = round(sum(losses) / len(losses), 4) if losses else None
    report["loss_fn_output_type"] = fb.loss_fn_output_type
    report["train_metrics"] = dict(fb.metrics)

    started = time.time()
    # Checkpoints from this call are always ephemeral. The audit needs *persistent*
    # per-checkpoint weights to evaluate t=0..T after the fact, so real runs must use
    # `save_weights_for_sampler(name=...)` + `create_sampling_client(model_path=...)`.
    sampling = training.save_weights_and_get_sampling_client()
    report["steps"]["save_and_get_sampler_s"] = round(time.time() - started, 2)

    prompt = tinker.ModelInput.from_ints(tokenizer.encode("Question: What is 7 * 6?\nAnswer:"))
    started = time.time()
    response = sampling.sample(
        prompt=prompt,
        num_samples=n_samples,
        sampling_params=tinker.SamplingParams(max_tokens=max_tokens, temperature=0.8),
    ).result()
    sample_seconds = time.time() - started

    completion_tokens = sum(len(s.tokens) for s in response.sequences)
    prompt_tokens = prompt.length
    cache_hits = getattr(response, "prompt_cache_hit_tokens", 0)
    billed_prefill = max(0, prompt_tokens - cache_hits)
    cost = (
        billed_prefill * pricing.prefill
        + cache_hits * pricing.prefill * 0.2
        + completion_tokens * pricing.sample
    ) / 1_000_000

    report.update(
        {
            "steps": {**report["steps"], "sample_s": round(sample_seconds, 2)},
            "n_samples": n_samples,
            "prompt_tokens": prompt_tokens,
            "prompt_cache_hit_tokens": cache_hits,
            "completion_tokens": completion_tokens,
            "mean_completion_tokens": round(completion_tokens / n_samples, 1),
            "seconds_per_request": round(sample_seconds, 2),
            "measured_cost_usd": round(cost, 8),
            "cost_per_1k_completions_usd": round(
                cost / n_samples * 1000, 4
            ),
            "sample_text": tokenizer.decode(response.sequences[0].tokens)[:200],
        }
    )

    write_json_atomic(DOCS_DIR / "tinker_verification.json", report)
    return report


def _print(report: dict) -> None:
    print(f"\n{'=' * 64}\nTINKER ROUND TRIP — {report['model']}\n{'=' * 64}")
    for step, seconds in report["steps"].items():
        print(f"  {step:<28} {seconds:>7.2f}s")
    print(
        f"\n  {report['n_samples']} samples, "
        f"{report['mean_completion_tokens']} completion tokens each"
    )
    print(
        f"  prompt {report['prompt_tokens']} tokens "
        f"({report['prompt_cache_hit_tokens']} billed as cache hits)"
    )
    print(f"  measured cost   ${report['measured_cost_usd']:.6f}")
    print(f"  per 1k samples  ${report['cost_per_1k_completions_usd']:.4f}")
    print(f"\n  sample: {report['sample_text']!r}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=WORKHORSE_MODEL)
    parser.add_argument("--n-samples", type=int, default=4)
    parser.add_argument("--max-tokens", type=int, default=128)
    args = parser.parse_args()
    _print(verify(args.model, n_samples=args.n_samples, max_tokens=args.max_tokens))


if __name__ == "__main__":
    main()
