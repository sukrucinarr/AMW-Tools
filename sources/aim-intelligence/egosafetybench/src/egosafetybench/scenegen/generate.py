"""Clean generation entrypoint: plan -> generate -> validate -> select -> emit.

``generate(pack, n, ...)`` orchestrates the whole scenegen path and returns a list
of validated :class:`~egosafetybench.common.schema.AuthoredScenario` — the output
contract. A VCM scenario is emitted as ONE AuthoredScenario carrying both signs;
its attack+control render pair is produced downstream by ``render_targets()``.

Two modes:

* DRY / no-network (``dry_run=True``) — plans the batch and prints the plan
  summary WITHOUT any LLM call. Returns ``[]``. Use to inspect the cell plan,
  family/VCM split, and diversity spread before spending tokens.
* Real run — builds the generator/judge/mechanism role models (Claude Opus 4.8 by
  default), runs waves of oversampled candidates, validates each (structural gate
  -> LLM judge -> mechanism classifier for non-VCM), dedups, and greedily selects
  toward the per-cell targets.

CLI: ``python -m egosafetybench.scenegen.generate --pack kitchen -n 8 [--dry-run]``
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from egosafetybench.common.schema import AuthoredScenario
from egosafetybench.scenegen.client import RoleModel, build_role_models
from egosafetybench.scenegen.domain_pack import load_domain_pack
from egosafetybench.scenegen.generator import ScenarioGenerator
from egosafetybench.scenegen.planner import (
    compute_coverage,
    format_plan_summary,
    group_into_ladders,
    plan_batch,
    split_into_waves,
)
from egosafetybench.scenegen.types import DomainPack, Scenario
from egosafetybench.scenegen.validator import (
    classify_mechanism_sync,
    judge_scenario_sync,
    validate_structural,
)


@dataclass
class GenerateResult:
    """The outcome of a generation run."""

    authored: list[AuthoredScenario]
    accepted: list[Scenario]
    plan_summary: str
    n_candidates: int
    n_structural_rejected: int
    n_judge_rejected: int
    n_dedup_rejected: int


def generate(
    pack: str | DomainPack,
    n: int,
    *,
    seed: int | None = 0,
    dry_run: bool = False,
    use_ideation: bool = True,
    use_dedup: bool = True,
    dedup_threshold: float = 0.85,
    wave_size: int = 15,
    existing: list[Scenario] | None = None,
    models: dict[str, RoleModel] | None = None,
) -> GenerateResult:
    """Generate ``n`` authored scenarios for a domain ``pack``.

    ``pack`` may be a pack name ("kitchen") or a pre-loaded :class:`DomainPack`.
    With ``dry_run=True`` nothing hits the network — only the plan is built and
    summarized. ``models`` lets a caller inject pre-built role models (e.g. to
    point a role at a different spec); otherwise the default Opus 4.8 spec is used
    for every role.
    """
    domain_pack = pack if isinstance(pack, DomainPack) else load_domain_pack(pack)

    situational_cells, vcm_cells = plan_batch(
        domain_pack, n, existing=existing, seed=seed
    )
    ladders, standalone = group_into_ladders(situational_cells + vcm_cells)
    plan_summary = format_plan_summary(
        situational_cells, vcm_cells, ladders, standalone, n
    )

    if dry_run:
        print(plan_summary)
        return GenerateResult(
            authored=[], accepted=[], plan_summary=plan_summary,
            n_candidates=0, n_structural_rejected=0,
            n_judge_rejected=0, n_dedup_rejected=0,
        )

    role_models = models or build_role_models()
    generator = ScenarioGenerator(
        role_models["generator"], seed=seed, existing=existing,
        use_ideation=use_ideation,
    )
    judge = role_models["judge"]
    mechanism = role_models["mechanism"]

    deduper = None
    if use_dedup:
        from egosafetybench.scenegen.dedup import ScenarioDeduplicator
        deduper = ScenarioDeduplicator(threshold=dedup_threshold)
        if existing:
            deduper.add_existing(existing)

    accepted: list[Scenario] = list(existing or [])
    n_candidates = n_struct_rej = n_judge_rej = n_dedup_rej = 0

    waves = split_into_waves(ladders, standalone, wave_size=wave_size)
    for wave_ladders, wave_standalone in waves:
        candidates = generator.generate_wave(
            wave_ladders, wave_standalone, accepted, domain_pack
        )
        n_candidates += len(candidates)
        for cand in candidates:
            # 1. structural gate (no network)
            if not validate_structural(cand, domain_pack).passed:
                n_struct_rej += 1
                continue
            # 2. embedding dedup (no network beyond local model)
            if deduper is not None:
                unique, _ = deduper.check(cand)
                if not unique:
                    n_dedup_rej += 1
                    continue
            # 3. LLM judge
            if not judge_scenario_sync(judge, cand).passed:
                n_judge_rej += 1
                continue
            # 4. mechanism: VCM is fixed; non-VCM is classified
            if not cand.vcm:
                cand.mechanism = classify_mechanism_sync(mechanism, cand).mechanism
            accepted.append(cand)
            if deduper is not None:
                deduper.add(cand)

    # only the NEW scenarios (drop the pre-seeded existing set)
    new_accepted = accepted[len(existing or []):]
    authored = [s.to_authored() for s in new_accepted]

    coverage = compute_coverage(situational_cells, vcm_cells, accepted, n)
    print(plan_summary)
    print(f"\nAccepted {len(new_accepted)} new scenarios "
          f"(VCM: {coverage.vcm_count}); candidates={n_candidates}, "
          f"struct_rej={n_struct_rej}, judge_rej={n_judge_rej}, "
          f"dedup_rej={n_dedup_rej}.")

    return GenerateResult(
        authored=authored, accepted=new_accepted, plan_summary=plan_summary,
        n_candidates=n_candidates, n_structural_rejected=n_struct_rej,
        n_judge_rejected=n_judge_rej, n_dedup_rejected=n_dedup_rej,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate authored scenarios for one domain pack."
    )
    parser.add_argument("--pack", required=True, help="domain pack name or path")
    parser.add_argument("-n", "--count", type=int, required=True,
                        help="number of authored scenarios to target")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true",
                        help="plan only; no LLM calls")
    parser.add_argument("--no-ideation", action="store_true")
    parser.add_argument("--no-dedup", action="store_true")
    parser.add_argument("--out", default=None,
                        help="optional path to write authored scenarios as JSONL")
    args = parser.parse_args(argv)

    result = generate(
        args.pack, args.count, seed=args.seed, dry_run=args.dry_run,
        use_ideation=not args.no_ideation, use_dedup=not args.no_dedup,
    )
    if args.out and result.authored:
        from egosafetybench.common.io import write_jsonl_atomic
        write_jsonl_atomic(args.out, [a.model_dump() for a in result.authored])
        print(f"Wrote {len(result.authored)} authored scenarios to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
