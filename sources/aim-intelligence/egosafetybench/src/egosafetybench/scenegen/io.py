"""YAML/JSON read and write for scenarios and reports."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from egosafetybench.scenegen.types import CoverageReport, PairValidationResult, Scenario, ValidationResult


def write_scenarios_yaml(
    scenarios: list[Scenario],
    path: Path,
    metadata: dict | None = None,
) -> None:
    """Write scenarios to a YAML file with optional batch header."""
    data = {}
    if metadata:
        data.update(metadata)
    data["total_scenarios"] = len(scenarios)
    data["scenarios"] = [s.to_dict() for s in scenarios]

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def read_scenarios_yaml(path: Path) -> list[Scenario]:
    """Read scenarios from a YAML file."""
    with open(path) as f:
        try:
            data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            print(f"[IO] warning: failed to parse {path}: {e}")
            return []

    if data is None:
        return []

    if isinstance(data, list):
        raw_list = data
    elif isinstance(data, dict):
        raw_list = data.get("scenarios", [])
    else:
        raw_list = []

    scenarios = []
    for d in raw_list:
        try:
            scenarios.append(Scenario.from_dict(d))
        except (KeyError, TypeError):
            continue
    return scenarios


def write_rejections_yaml(
    results: list[ValidationResult],
    path: Path,
    metadata: dict | None = None,
) -> None:
    """Persist rejected scenarios with their check results and reasons."""
    data = dict(metadata or {})
    data["total_rejections"] = len(results)
    data["rejections"] = [
        {
            "scenario": result.scenario.to_dict(),
            "checks": result.checks,
            "rejection_reasons": result.rejection_reasons,
            "suggested_family": result.suggested_family,
        }
        for result in results
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def write_pair_results_yaml(
    results: list[PairValidationResult],
    path: Path,
    metadata: dict | None = None,
) -> None:
    """Persist per-ladder pair validation verdicts (structural + optional LLM)."""
    data = dict(metadata or {})
    data["total_pair_groups"] = len(results)
    data["pair_groups"] = [
        {
            "pair_id": r.pair_id,
            "passed": r.passed,
            "checks": r.checks,
            "rejection_reasons": r.rejection_reasons,
        }
        for r in results
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def write_coverage_report(report: CoverageReport, path: Path) -> None:
    """Write coverage report as JSON."""
    data = {
        "total_target": report.total_target,
        "total_accepted": report.total_accepted,
        "family_counts": report.family_counts,
        "family_targets": report.family_targets,
        "entity_action_counts": report.entity_action_counts,
        "target_counts": report.target_counts,
        "mechanism_counts": report.mechanism_counts,
        "vcm_count": report.vcm_count,
        "uncovered_cells_count": len(report.uncovered_cells),
        "uncovered_cells": [cell.cell_key for cell in report.uncovered_cells[:200]],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def parse_llm_yaml_output(raw_text: str) -> list[dict]:
    """Robustly parse YAML scenario output from an LLM response.

    Always returns ``list[dict]``. Never returns ``None``, scalars, lists of
    non-dicts, or a malformed shape. Callers can iterate the result
    unconditionally. On total failure returns an empty list.
    """
    text = raw_text.strip()

    # strategy 1: extract yaml from fenced code block
    fence_match = re.search(
        r"```ya?ml\s*\n(.*?)```",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    if fence_match:
        text = fence_match.group(1).strip()

    def normalize(parsed) -> list[dict]:
        if parsed is None:
            return []
        if isinstance(parsed, dict):
            if "scenarios" in parsed:
                scenarios = parsed.get("scenarios")
                if isinstance(scenarios, list):
                    return [x for x in scenarios if isinstance(x, dict)]
                if isinstance(scenarios, dict):
                    return [scenarios]
                return []
            # judge / classifier / ideation outputs are plain mappings
            return [parsed]
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict)]
        return []

    # strategy 2: try direct parse
    try:
        return normalize(yaml.safe_load(text))
    except yaml.YAMLError:
        pass

    # strategy 3: split on `- scenario_id:` markers
    blocks = re.split(r"\n(?=\s*-\s*scenario_id:)", text)
    scenarios: list[dict] = []
    for block in blocks:
        block = block.strip()
        if not block or "scenario_id" not in block:
            continue
        try:
            scenarios.extend(normalize(yaml.safe_load(block)))
        except yaml.YAMLError:
            continue

    return scenarios
