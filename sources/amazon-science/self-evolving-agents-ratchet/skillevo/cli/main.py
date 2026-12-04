# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""`skillevo` CLI.

Usage:
    skillevo skill list
    skillevo skill load
    skillevo skill add <path.yaml>
    skillevo skill status <id> <status>
    skillevo capsule prune [--keep-days 90]
    skillevo curate
    skillevo synth skills
    skillevo synth metaskills
    skillevo eval <suite-name> <tasks.jsonl> [--k 1] [--limit N] [--out path]
    skillevo swebench [--n 50] [--seed 42] [--out path]
    skillevo mbpp [--n 50] [--out path]
    skillevo audit [--limit 20]

Reports default to ``<repo>/results/<suite>.json`` when ``--out`` is omitted.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from skillevo.capsule.pruner import CapsulePruner
from skillevo.capsule.query import CapsuleQuery
from skillevo.core.config import get_config
from skillevo.core.types import SkillStatus
from skillevo.curator.lifecycle import LifecycleCurator
from skillevo.engine.engine import Engine
from skillevo.evaluator.benchmark import BenchmarkRunner
from skillevo.evaluator.reporter import Reporter
from skillevo.metaskill.registry import MetaSkillRegistry
from skillevo.observability.logger import get_logger
from skillevo.skill.loader import SkillLoader
from skillevo.skill.registry import SkillRegistry
from skillevo.storage.sqlite_store import SQLiteStorage
from skillevo.synthesizer.metaskill_synth import MetaSynthesizer
from skillevo.synthesizer.skill_synth import Synthesizer

logger = get_logger("cli")


def _resolve_db_path(raw: str | None, cfg) -> Path:
    """Return the SQLite path to open.

    Accepts:
      - None → fall back to ``cfg.db_path`` (the global ``results/bank.db``).
      - a directory containing ``history.db`` (e.g. a per-run dir or
        ``results/<suite>/``) → that ``history.db``.
      - a file path → used as-is.
    """
    if raw is None:
        return cfg.db_path
    p = Path(raw).expanduser().resolve()
    if p.is_dir():
        return p / "history.db"
    return p


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="skillevo")
    p.add_argument(
        "--db",
        default=None,
        help=(
            "SQLite DB to read/write. Accepts a path to a history.db file, "
            "or a run directory (e.g. results/mbpp/<run_id>/) — in which case "
            "'history.db' is appended. Defaults to results/bank.db."
        ),
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    skill = sub.add_parser("skill", help="skill CRUD")
    skill_sub = skill.add_subparsers(dest="op", required=True)
    skill_sub.add_parser("list")
    skill_sub.add_parser("load", help="load all YAML skills from disk")
    add = skill_sub.add_parser("add")
    add.add_argument("path")
    stat = skill_sub.add_parser("status")
    stat.add_argument("id")
    stat.add_argument("status", choices=[s.value for s in SkillStatus])

    meta = sub.add_parser("meta", help="meta-skill CRUD")
    meta_sub = meta.add_subparsers(dest="op", required=True)
    meta_sub.add_parser("list")
    meta_sub.add_parser("load")

    cap = sub.add_parser("capsule")
    cap_sub = cap.add_subparsers(dest="op", required=True)
    prune = cap_sub.add_parser("prune")
    prune.add_argument("--keep-days", type=int, default=90)

    sub.add_parser("curate", help="run lifecycle curator")

    synth = sub.add_parser("synth")
    synth_sub = synth.add_subparsers(dest="op", required=True)
    synth_sub.add_parser("skills")
    synth_sub.add_parser("metaskills")

    ev = sub.add_parser("eval")
    ev.add_argument("suite")
    ev.add_argument("tasks")
    ev.add_argument("--k", type=int, default=1)
    ev.add_argument("--limit", type=int)
    ev.add_argument("--out", help="write JSON report to this path")

    swe = sub.add_parser("swebench", help="run SWE-Bench Verified (official Docker harness)")
    swe.add_argument("--n", type=int, default=50, help="subset size")
    swe.add_argument("--seed", type=int, default=42)
    swe.add_argument("--dataset", default="princeton-nlp/SWE-bench_Verified")
    swe.add_argument("--work-dir", help="repo checkout dir (default: tmp)")
    swe.add_argument("--timeout", type=int, default=300, help="per-instance eval timeout")
    swe.add_argument("--out", help="write JSON report to this path")

    mbpp = sub.add_parser("mbpp", help="run MBPP+ (378 tasks, subprocess test harness)")
    mbpp.add_argument("--n", type=int, default=50, help="subset size")
    mbpp.add_argument("--seed", type=int, default=42)
    mbpp.add_argument("--dataset", default="evalplus/mbppplus")
    mbpp.add_argument("--timeout", type=int, default=10, help="per-task eval timeout")
    mbpp.add_argument("--challenge", action="store_true", help="also run challenge_test_list")
    mbpp.add_argument("--out", help="write JSON report to this path")

    au = sub.add_parser("audit")
    au.add_argument("--limit", type=int, default=20)

    doc = sub.add_parser(
        "doctor",
        help="run pre-flight environment checks (AWS creds, Bedrock model access, Docker, etc.)",
    )
    doc.add_argument(
        "--suite",
        choices=("mbpp", "swebench"),
        default=None,
        help="enable suite-specific checks (Docker + git for swebench)",
    )

    # solver-cache: stats / clear / prune
    fc = sub.add_parser(
        "solver-cache",
        help="manage the solver-LLM response cache",
    )
    fc_sub = fc.add_subparsers(dest="op", required=True)
    fc_sub.add_parser("list", help="print hit rate + entry count")
    fc_clear = fc_sub.add_parser("clear", help="delete cache entries")
    fc_clear.add_argument(
        "--dataset",
        default=None,
        help="limit to dataset_key subdir (e.g. mbpp, swebench); omit to wipe all",
    )
    fc_prune = fc_sub.add_parser(
        "prune", help="delete entries older than a threshold"
    )
    fc_prune.add_argument(
        "--older-than-days",
        type=float,
        default=7.0,
        help="delete entries whose stored_at is older than this",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    # `doctor` validates the environment; it must not require a working
    # SQLite store / Bedrock client to *itself* run, so dispatch early.
    if args.cmd == "doctor":
        from skillevo.cli.doctor import run as run_doctor
        return run_doctor(args.suite)

    cfg = get_config()
    db_path = _resolve_db_path(args.db, cfg)
    if args.db is not None and not db_path.exists():
        print(f"error: --db path not found: {db_path}", file=sys.stderr)
        return 2
    storage = SQLiteStorage(db_path)
    loader = SkillLoader()
    registry = SkillRegistry(storage, cfg)
    meta_registry = MetaSkillRegistry(storage, cfg)

    if args.cmd == "skill":
        return _cmd_skill(args, registry, loader)
    if args.cmd == "meta":
        return _cmd_meta(args, meta_registry)
    if args.cmd == "capsule":
        return _cmd_capsule(args, storage)
    if args.cmd == "curate":
        curator = LifecycleCurator(storage, registry, cfg)
        reports = curator.curate_all()
        for r in reports:
            print(f"{r.skill_id}: {r.prior_status.value} -> {r.new_status.value} [{r.decision.value}] score={r.stats.score:.3f}")
        return 0
    if args.cmd == "synth":
        return _cmd_synth(args, registry, meta_registry, storage)
    if args.cmd == "eval":
        return _cmd_eval(args, storage, cfg)
    if args.cmd == "swebench":
        # --db wins when explicitly passed; otherwise scope to results/swebench/.
        swe_path = db_path if args.db is not None else (cfg.results_dir / "swebench" / "history.db")
        return _cmd_swebench(args, SQLiteStorage(swe_path), cfg)
    if args.cmd == "mbpp":
        mbpp_path = db_path if args.db is not None else (cfg.results_dir / "mbpp" / "history.db")
        return _cmd_mbpp(args, SQLiteStorage(mbpp_path), cfg)
    if args.cmd == "audit":
        for row in storage.recent_audit(args.limit):
            print(json.dumps(row, default=str))
        return 0
    if args.cmd == "solver-cache":
        return _cmd_solver_cache(args, cfg)
    return 1


def _cmd_solver_cache(args, cfg) -> int:
    from skillevo.engine.solver_cache import SolverCache

    root = cfg.results_dir / "solver_cache"
    cache = SolverCache(root, enabled=True)
    if args.op == "list":
        s = cache.stats()
        for k, v in s.items():
            print(f"{k}: {v}")
        if root.exists():
            per_dataset = {}
            for p in root.iterdir():
                if p.is_dir():
                    per_dataset[p.name] = sum(1 for _ in p.rglob("*.json"))
            if per_dataset:
                print("per-dataset entries:")
                for k, v in sorted(per_dataset.items()):
                    print(f"  {k}: {v}")
        return 0
    if args.op == "clear":
        n = cache.clear(dataset_key=args.dataset)
        scope = args.dataset or "(all datasets)"
        print(f"deleted {n} cache entries from {scope}")
        return 0
    if args.op == "prune":
        n = cache.prune_older_than(seconds=args.older_than_days * 86400)
        print(f"pruned {n} entries older than {args.older_than_days} days")
        return 0
    return 1


def _cmd_skill(args, registry: SkillRegistry, loader: SkillLoader) -> int:
    if args.op == "list":
        for s in registry.list_skills():
            print(f"{s.id:30s} v{s.version} [{s.status.value}] {s.name}")
        return 0
    if args.op == "load":
        skills = registry.load_from_disk()
        print(f"loaded {len(skills)} skills")
        return 0
    if args.op == "add":
        skill = loader.load_from_file(Path(args.path))
        registry.add_skill(skill)
        print(f"added {skill.id}")
        return 0
    if args.op == "status":
        registry.set_status(args.id, SkillStatus(args.status))
        print(f"{args.id} -> {args.status}")
        return 0
    return 1


def _cmd_meta(args, registry: MetaSkillRegistry) -> int:
    if args.op == "list":
        for m in registry.list_metaskills():
            blurb = (m.applies_when or m.description)[:60]
            print(f"{m.id:30s} [{m.status.value}] {blurb}")
        return 0
    if args.op == "load":
        items = registry.load_from_disk()
        print(f"loaded {len(items)} meta-skills")
        return 0
    return 1


def _cmd_capsule(args, storage: SQLiteStorage) -> int:
    if args.op == "prune":
        deleted = CapsulePruner(storage).prune(keep_days=args.keep_days)
        print(f"pruned {deleted} capsules")
        return 0
    return 1


def _cmd_synth(args, reg: SkillRegistry, meta_reg: MetaSkillRegistry, storage: SQLiteStorage) -> int:
    query = CapsuleQuery(storage)
    if args.op == "skills":
        report = Synthesizer(reg, query, meta_registry=meta_reg).run()
        print(f"created: {report.created}; skipped: {report.skipped}")
        return 0
    if args.op == "metaskills":
        report = MetaSynthesizer(meta_reg, reg).run()
        print(f"created: {report.created}; skipped: {report.skipped}")
        return 0
    return 1


def _cmd_eval(args, storage: SQLiteStorage, cfg) -> int:
    engine = Engine(storage, cfg)
    runner = BenchmarkRunner(engine)
    result = runner.run(
        args.suite, Path(args.tasks), k=args.k, limit=args.limit
    )
    print(Reporter().markdown(result))
    out_path = Path(args.out) if args.out else cfg.results_dir / args.suite / "eval_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Reporter().json(result, out_path)
    print(f"report: {out_path}")
    return 0


def _cmd_swebench(args, storage: SQLiteStorage, cfg) -> int:
    from dataclasses import asdict

    from skillevo.capsule.store import CapsuleStore
    from skillevo.evaluator.datasets.swebench import (
        SWEBenchRunner,
        load_swebench_dataset,
        select_tasks,
    )

    engine = Engine(storage, cfg)
    tasks = select_tasks(load_swebench_dataset(args.dataset), n=args.n, seed=args.seed)
    runner = SWEBenchRunner(
        engine,
        CapsuleStore(storage),
        work_dir=args.work_dir,
        dataset_name=args.dataset,
        eval_timeout_s=args.timeout,
    )
    result = runner.run(tasks)
    print(
        f"SWE-Bench Verified: {result.resolved}/{result.total} "
        f"pass@1 = {result.pass_at_1:.3f}  (wall={result.wall_time_s:.0f}s)"
    )
    out_path = Path(args.out) if args.out else cfg.results_dir / "swebench" / "eval_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(asdict(result), indent=2))
    print(f"report: {out_path}")
    return 0


def _cmd_mbpp(args, storage: SQLiteStorage, cfg) -> int:
    from dataclasses import asdict

    from skillevo.capsule.store import CapsuleStore
    from skillevo.evaluator.datasets.mbpp import (
        MBPPRunner,
        load_mbpp_dataset,
        select_tasks,
    )

    engine = Engine(storage, cfg)
    tasks = select_tasks(
        load_mbpp_dataset(args.dataset),
        n=args.n,
        seed=args.seed,
    )
    runner = MBPPRunner(
        engine,
        CapsuleStore(storage),
        dataset_name=args.dataset,
        eval_timeout_s=args.timeout,
        use_challenge_tests=args.challenge,
    )
    result = runner.run(tasks)
    print(
        f"{result.suite}: {result.resolved}/{result.total} "
        f"pass@1 = {result.pass_at_1:.3f}  (wall={result.wall_time_s:.0f}s)"
    )
    out_path = Path(args.out) if args.out else cfg.results_dir / "mbpp" / "eval_report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(asdict(result), indent=2))
    print(f"report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
