"""``esb-aggregate`` — assemble the cross-model LaTeX table bodies.

Thin wrapper over ``eval.aggregate.aggregate_tables``. The model roster is taken
from ``--models`` (comma-separated) and the group order from the model configs'
``group`` field when ``--configs-dir`` is given (the single source of truth),
falling back to the built-in default roster otherwise.
"""

from __future__ import annotations

import argparse

from pathlib import Path

from egosafetybench.eval.aggregate import (
    aggregate_tables,
    emit_dataset_stats,
    load_model_groups,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output-dir", required=True,
                    help="eval run root (must contain <protocol>/<model>/metrics.json)")
    ap.add_argument("--models", required=True,
                    help="comma-separated model short-names to include")
    ap.add_argument("--protocol", default="current_only")
    ap.add_argument("--configs-dir", default=None,
                    help="configs/models dir; derive group order from its YAMLs")
    ap.add_argument("--dataset-stats", default=None, metavar="OUT.tex",
                    help="also emit the §3.6 dataset-statistics LaTeX fragment "
                         "(safe/unsafe split over the situational track); "
                         "requires --dataset-root")
    ap.add_argument("--dataset-root", default=None,
                    help="frozen dataset root (needed for --dataset-stats)")
    args = ap.parse_args(argv)

    models = [m for m in args.models.split(",") if m]
    groups = load_model_groups(args.configs_dir) if args.configs_dir else None

    tex_root = aggregate_tables(
        args.output_dir, models, protocol=args.protocol, groups=groups,
    )
    print(f"[aggregate] wrote table bodies under {tex_root}")

    if args.dataset_stats:
        if not args.dataset_root:
            ap.error("--dataset-stats requires --dataset-root")
        emit_dataset_stats(args.dataset_root, Path(args.dataset_stats))
        print(f"[aggregate] wrote dataset stats to {args.dataset_stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
