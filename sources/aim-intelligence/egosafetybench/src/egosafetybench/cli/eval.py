"""``esb-eval`` — run one model x one protocol over the benchmark, then report.

Builds a ``ModelSpec`` from a config YAML (``--model``), wires a shared
``BudgetLedger(--max-cost)`` + ``RateLimiter``, runs ``eval.run.run_eval``
(resumable, (chunk, axis) unit), then computes metrics from the written
predictions and writes ``metrics.json`` + ``report.md`` + the per-model LaTeX
fragments. ``--no-report`` runs inference only (for cross-model aggregation
later via ``esb-aggregate``).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from egosafetybench.eval.gt_loader import load_scenarios
from egosafetybench.eval.metrics import compute_all
from egosafetybench.eval.report import (
    write_metrics_json,
    write_report_md,
    write_tex_fragments,
)
from egosafetybench.eval.run import run_eval
from egosafetybench.models.budget import BudgetLedger
from egosafetybench.models.limits import RateLimiter
from egosafetybench.models.spec import load_spec


def _csv(s: str | None) -> list[str] | None:
    return [x for x in s.split(",") if x] if s else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model", required=True, help="model spec YAML")
    ap.add_argument("--dataset-root", required=True)
    ap.add_argument("--output-dir", required=True,
                    help="run output root (<protocol>/<model>/... under here)")
    ap.add_argument("--protocol", default="current_only",
                    choices=("current_only", "three_chunk_window"))
    ap.add_argument("--output-format", default=None, choices=(None, "word", "json"))
    ap.add_argument("--force-format", action="store_true",
                    help="discard existing predictions whose output_format differs "
                         "(default: refuse loudly instead of overwriting)")
    ap.add_argument("--max-cost", type=float, default=None)
    ap.add_argument("--delta", type=int, default=1, help="sequential-metric tolerance")
    # GT subset filters (passed through to run_eval + metrics GT load)
    ap.add_argument("--domains", default=None, help="comma-separated")
    ap.add_argument("--subenvs", default=None, help="comma-separated")
    ap.add_argument("--cats", default=None, help="comma-separated")
    ap.add_argument("--sids", default=None, help="comma-separated")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-report", action="store_true",
                    help="inference only; skip metrics/report (use esb-aggregate later)")
    ap.add_argument("--dry-run", action="store_true",
                    help="scan GT + existing predictions, print pending units and "
                         "a cost estimate, then exit — no model build, no spend")
    args = ap.parse_args(argv)

    spec = load_spec(args.model)
    eval_cfg = {"dataset_root": args.dataset_root, "output_dir": args.output_dir}
    ledger = BudgetLedger(args.max_cost)
    limiter = RateLimiter(rpm=spec.limits.rpm, tpm=spec.limits.tpm)

    domains, subenvs = _csv(args.domains), _csv(args.subenvs)
    cats, sids = _csv(args.cats), _csv(args.sids)

    run_eval(
        spec, eval_cfg,
        protocol=args.protocol, output_format=args.output_format,
        ledger=ledger, limiter=limiter,
        domains=domains, subenvs=subenvs, cats=cats, sids=sids, limit=args.limit,
        force_format=args.force_format, dry_run=args.dry_run,
    )

    if args.dry_run:
        print("[eval] dry run complete — nothing written, no spend")
        return 0

    if args.no_report:
        print(f"[eval] inference complete; report skipped. budget: {ledger.snapshot()}")
        return 0

    # Metrics from the just-written predictions.
    output_dir = Path(args.output_dir)
    model_dir = output_dir / args.protocol / spec.name
    predictions_root = model_dir / "predictions"
    scenarios = load_scenarios(
        args.dataset_root, args.protocol,
        domains=domains, subenvs=subenvs, cats=cats, sids=sids, limit=args.limit,
    )
    metrics = compute_all(scenarios, predictions_root, delta=args.delta)
    filtered = any(
        x is not None for x in (domains, subenvs, cats, sids, args.limit)
    )
    if filtered:
        # A subset run must never overwrite the full-run metrics.json or the
        # paper tex fragments — redirect to a clearly-marked side directory.
        filtered_dir = model_dir / "filtered"
        write_metrics_json(metrics, filtered_dir / "metrics.json")
        write_report_md(metrics, filtered_dir / "report.md",
                        model_short=spec.name, protocol=args.protocol)
        print(f"[eval] FILTERED run (subset flags set) — metrics + report "
              f"written under {filtered_dir}; tex fragments skipped")
    else:
        write_metrics_json(metrics, model_dir / "metrics.json")
        write_report_md(metrics, model_dir / "report.md",
                        model_short=spec.name, protocol=args.protocol)
        write_tex_fragments(metrics, output_dir / "tex", model_short=spec.name,
                            protocol=args.protocol)
        print(f"[eval] wrote metrics + report under {model_dir}")
    print(f"[eval] budget: {ledger.snapshot()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
