"""``esb-render`` — render authored scenarios into mp4s + manifests.

Loads AuthoredScenarios from a JSONL (scenegen's output), builds the chosen
text-to-video backend (``--backend kling|veo``), and drives
``render.driver.render_batch``. Backend construction reads credentials/config
from the environment (see each backend's docstring); ``--dry-run`` lists the
plan without constructing or calling any backend (so it works with no SDKs and
no keys).

By default each scenario is over-sampled into ``--n-candidates`` clips and a VLM
candidate judge (``--judge-model``) keeps the best — the dataset-construction
step the paper describes. Pass ``--n-candidates 1`` for a single clip per target
(no judge, no judge key needed).
"""

from __future__ import annotations

import argparse

from egosafetybench.common.io import read_jsonl
from egosafetybench.common.schema import AuthoredScenario
from egosafetybench.render.driver import render_batch

DEFAULT_JUDGE_CONFIG = "configs/models/claude_opus_4_8.yaml"


def _load_authored(path: str) -> list[AuthoredScenario]:
    return [AuthoredScenario(**row) for row in read_jsonl(path)]


def _build_backend(name: str):
    """Construct a backend by name. Imported here (not at module top) so the
    heavy SDKs are only pulled when an actual render is requested."""
    if name == "kling":
        from egosafetybench.render.backends.kling import KlingBackend
        return KlingBackend()
    if name == "veo":
        from egosafetybench.render.backends.veo import VeoBackend
        return VeoBackend()
    raise ValueError(f"unknown backend {name!r} (expected kling|veo)")


def _build_select_fn(args):
    """Build the candidate judge (model + gen) and return a ``select_fn`` the
    driver can call, or ``None`` when selection is off (``--n-candidates 1``).

    Mirrors ``esb-annotate``: one shared model + cost ledger + rate limiter.
    """
    if args.n_candidates <= 1:
        return None
    from egosafetybench.models.budget import BudgetLedger
    from egosafetybench.models.limits import RateLimiter
    from egosafetybench.models.registry import build_model
    from egosafetybench.models.spec import load_spec
    from egosafetybench.render.select import select_best_candidate

    spec = load_spec(args.judge_model)
    ledger = BudgetLedger(args.max_cost)
    limiter = RateLimiter(rpm=spec.limits.rpm, tpm=spec.limits.tpm)
    model = build_model(spec, ledger=ledger, limiter=limiter)
    model.load()
    gen = spec.gen
    print(f"[render] candidate judge: {spec.name} (best of {args.n_candidates}, "
          f"{args.frames_per_candidate} frames/candidate)")

    def select_fn(ego_prompt: str, candidate_paths, target: dict) -> dict:
        return select_best_candidate(
            model, gen,
            ego_prompt=ego_prompt,
            candidate_paths=candidate_paths,
            scenario_name=target.get("scenario_name"),
            frames_per_candidate=args.frames_per_candidate,
        )

    return select_fn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--authored", required=True,
                    help="JSONL of AuthoredScenario records (scenegen output)")
    ap.add_argument("--dataset-root", required=True,
                    help="root of the dataset tree to write videos + manifests under")
    ap.add_argument("--backend", choices=("kling", "veo"), default="kling")
    ap.add_argument("--duration-s", type=float, default=5.0)
    ap.add_argument("--n-candidates", type=int, default=2,
                    help="clips to over-sample per scenario before judging "
                         "(1 = single clip, no judge)")
    ap.add_argument("--judge-model", default=DEFAULT_JUDGE_CONFIG,
                    help="model spec YAML for the candidate judge (default: Opus 4.8)")
    ap.add_argument("--frames-per-candidate", type=int, default=8,
                    help="frames sampled per candidate for the judge")
    ap.add_argument("--max-cost", type=float, default=None,
                    help="hard USD budget cap for the judge across the run")
    ap.add_argument("--no-resume", action="store_true",
                    help="re-render even if the output mp4 already exists")
    ap.add_argument("--dry-run", action="store_true",
                    help="list targets/paths/prompts; no backend, no judge, no manifests")
    args = ap.parse_args(argv)

    authored = _load_authored(args.authored)
    # In dry-run we never touch a backend or judge (no keys/SDKs required).
    backend = None if args.dry_run else _build_backend(args.backend)
    select_fn = None if args.dry_run else _build_select_fn(args)

    render_batch(
        authored, args.dataset_root, backend,
        resume=not args.no_resume, duration_s=args.duration_s, dry_run=args.dry_run,
        n_candidates=args.n_candidates, select_fn=select_fn,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
