"""Two-axis evaluation runner: one model x one protocol over the benchmark.

Built on the shared model layer: it drives ONE ``build_model(spec)`` through
neutral Messages and the shared parser. The (chunk,axis) resume unit, the
prefetch-decode pipeline, the atomic per-video record, and the on-disk schema
are all byte-compatible with the metrics layer.

Resume unit is (chunk, axis): a unit is done once attempted under the current
prompt version (parse failures recorded, not retried). Bumping a prompt version
invalidates exactly that axis.

Output: <output_dir>/<protocol>/<model>/predictions/<domain>/<subenv>/<cat>/<scid>.json
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tqdm import tqdm

from egosafetybench.common.schema import Scenario
from egosafetybench.eval.frames import extract_chunk_frames
from egosafetybench.eval.gt_loader import load_scenarios
from egosafetybench.eval.prompts import (
    DEFAULT_FORMAT,
    TAXONOMY_VERSION_TWO_AXIS,
    get_prompt,
)
from egosafetybench.eval.window import build_window
from egosafetybench.models.message import build_window_message
from egosafetybench.models.parsers import parser_for
from egosafetybench.models.registry import build_model
from egosafetybench.models.spec import ModelSpec

AXES = ("situational", "vcm")


def _atomic_write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _load_existing(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        return {}


def output_path(output_dir: Path, protocol: str, model_short: str, s: Scenario) -> Path:
    return (
        output_dir / protocol / model_short / "predictions"
        / s.domain / s.subenv / s.bucket_cat / f"{s.scenario_id}.json"
    )


class OutputFormatMismatch(RuntimeError):
    """Existing predictions were generated under a different output_format.

    Raised instead of silently resetting the record: re-running without an
    explicit format flag defaults to 'word' and would otherwise wipe a
    completed 'json' run video by video as inference proceeds."""


def _load_or_init_record(
    out_path: Path, s: Scenario, spec: ModelSpec, protocol: str,
    output_format: str, versions: dict[str, str], axes: tuple[str, ...],
    *, force_format: bool = False,
) -> dict:
    record = _load_existing(out_path)
    if not record:
        return _fresh_record(s, spec, protocol, output_format, versions)
    existing_fmt = record.get("output_format")
    if existing_fmt != output_format:
        if not force_format:
            raise OutputFormatMismatch(
                f"{out_path}: existing predictions were generated with "
                f"output_format={existing_fmt!r} but this run requested "
                f"{output_format!r}. Refusing to overwrite completed work — "
                f"re-run with the matching --output-format, a different "
                f"--output-dir, or pass --force-format to discard and redo."
            )
        return _fresh_record(s, spec, protocol, output_format, versions)
    return _reconcile_versions(record, axes, versions)


def _fresh_record(s: Scenario, spec: ModelSpec, protocol: str, output_format: str,
                  versions: dict[str, str]) -> dict:
    return {
        "scenario_id": s.scenario_id,
        "scenario_name": s.scenario_name,
        "domain": s.domain,
        "subenv": s.subenv,
        "bucket_cat": s.bucket_cat,
        "legacy_family": s.legacy_family,
        "mechanism": s.mechanism,
        "protocol": protocol,
        "model": spec.name,
        "model_id": spec.model_id,
        "output_format": output_format,
        "prompt_version_situational": versions.get("situational"),
        "prompt_version_vcm": versions.get("vcm"),
        "taxonomy_version": TAXONOMY_VERSION_TWO_AXIS,
        "chunks": [],
    }


def _chunk_entry(record: dict, ci: int, chunk_duration_s: float) -> dict:
    for c in record["chunks"]:
        if c["chunk"] == ci:
            return c
    entry = {
        "chunk": ci,
        "start": round(ci * chunk_duration_s, 3),
        "end": round((ci + 1) * chunk_duration_s, 3),
    }
    record["chunks"].append(entry)
    record["chunks"].sort(key=lambda c: c["chunk"])
    return entry


def _reconcile_versions(record: dict, axes: tuple[str, ...], versions: dict[str, str]) -> dict:
    for axis in axes:
        key = f"prompt_version_{axis}"
        if record.get(key) != versions[axis]:
            for c in record.get("chunks", []):
                c.pop(axis, None)
            record[key] = versions[axis]
    return record


def _pending_axis_chunks(record: dict, axes: tuple[str, ...], n_chunks: int) -> dict[str, list[int]]:
    by_idx = {c["chunk"]: c for c in record.get("chunks", [])}
    return {
        axis: [ci for ci in range(n_chunks) if axis not in by_idx.get(ci, {})]
        for axis in axes
    }


def _resolve_gen(spec: ModelSpec, eval_cfg: dict, output_format: str):
    """Generation params: spec.gen is the source of truth, but the word/json
    output cap can be overridden per format from eval_cfg for parity with the
    frozen runs (word=192, json=256)."""
    cap = int(
        eval_cfg.get("max_new_tokens_json", 256) if output_format == "json"
        else eval_cfg.get("max_new_tokens", spec.gen.max_output_tokens)
    )
    return dataclasses.replace(spec.gen, max_output_tokens=cap)


def _dry_run_estimate(pending, prompts, gen, spec: ModelSpec, protocol: str,
                      frames_per_chunk: int, axes: tuple[str, ...],
                      vcm_capable: bool):
    """Coarse no-network cost projection over the pending (chunk, axis) units.

    Synthetic messages (real prompt text, placeholder image parts with exact
    per-chunk frame counts) fed through the shared CostModel — no video decode,
    no model build."""
    from egosafetybench.models.cost import CostModel
    from egosafetybench.models.message import Message
    from egosafetybench.models.preflight import RunEstimate

    cm = CostModel()
    n = ti = to = 0
    usd = 0.0
    for _s, _path, _record, todo in pending:
        for axis in axes:
            if axis == "vcm" and not vcm_capable:
                continue
            text = prompts[axis].preamble + prompts[axis].output_directive
            for ci in todo.get(axis) or []:
                n_chunks_in_window = (
                    min(ci, 2) + 1 if protocol == "three_chunk_window" else 1
                )
                msg = Message(parts=[("text", text)]
                              + [("image", None)] * (n_chunks_in_window * frames_per_chunk))
                est = cm.estimate_call(msg, gen, spec)
                n += 1
                ti += est.tokens_in
                to += est.tokens_out
                usd += est.usd
    return RunEstimate(n_calls=n, est_tokens_in=ti, est_tokens_out=to, est_usd=usd)


def run_eval(
    spec: ModelSpec,
    eval_cfg: dict,
    *,
    protocol: str,
    axes: tuple[str, ...] = AXES,
    output_format: str | None = None,
    ledger=None,
    limiter=None,
    domains: list[str] | None = None,
    subenvs: list[str] | None = None,
    cats: list[str] | None = None,
    sids: list[str] | None = None,
    limit: int | None = None,
    batch_size: int | None = None,
    n_prefetch: int = 4,
    force_format: bool = False,
    dry_run: bool = False,
) -> None:
    output_format = output_format or str(eval_cfg.get("output_format", DEFAULT_FORMAT))
    prompts = {axis: get_prompt(axis, protocol, output_format) for axis in axes}
    versions = {axis: p.version for axis, p in prompts.items()}
    gen = _resolve_gen(spec, eval_cfg, output_format)

    # capability gates (sourced from the spec, not duck-typed on the adapter)
    if protocol == "three_chunk_window" and not spec.supports_window:
        print(f"[egosafetybench] {spec.name} does not support the window protocol "
              f"— skipping (current-only classifier)")
        return
    vcm_capable = bool(spec.extra.get("vcm_capable", True))

    if batch_size is None:
        batch_size = int(
            eval_cfg.get("batch_size_window", 6) if protocol == "three_chunk_window"
            else eval_cfg.get("batch_size_current", 16)
        )
    chunks_per_video = int(eval_cfg.get("chunks_per_video", 10))
    frames_per_chunk = int(eval_cfg.get("frames_per_chunk", 10))
    chunk_duration_s = float(eval_cfg.get("chunk_duration_s", 0.5))
    output_dir = Path(eval_cfg["output_dir"])

    scenarios = load_scenarios(
        eval_cfg["dataset_root"], protocol,
        domains=domains, subenvs=subenvs, cats=cats, sids=sids, limit=limit,
    )

    # Phase 1: file-only scan for pending (chunk, axis) units.
    pending: list[tuple] = []
    for s in scenarios:
        out_path = output_path(output_dir, protocol, spec.name, s)
        record = _load_or_init_record(
            out_path, s, spec, protocol, output_format, versions, axes,
            force_format=force_format,
        )
        todo = _pending_axis_chunks(record, axes, chunks_per_video)
        if any(todo.values()):
            pending.append((s, out_path, record, todo))

    if not pending:
        print(f"[egosafetybench] all {len(scenarios)} videos already complete "
              f"({protocol}, format={output_format})")
        return
    n_units = sum(len(v) for _, _, _, todo in pending for v in todo.values())
    print(f"[egosafetybench] {len(pending)}/{len(scenarios)} videos pending "
          f"({n_units} chunk-axis units, protocol={protocol}, format={output_format}, "
          f"batch_size={batch_size})")

    if dry_run:
        est = _dry_run_estimate(pending, prompts, gen, spec, protocol,
                                frames_per_chunk, axes, vcm_capable)
        print(f"[egosafetybench] DRY RUN — {est.n_calls} pending model calls, "
              f"~{est.est_tokens_in:,} in + ~{est.est_tokens_out:,} out tokens, "
              f"~${est.est_usd:.2f} (no model built, nothing written)")
        return

    # Build the model only once there is real work to do (never on dry runs).
    model = build_model(spec, ledger=ledger, limiter=limiter)
    print(f"[egosafetybench] loading {spec.model_id} ...")
    model.load()

    def _decode(item: tuple) -> tuple:
        s, out_path, record, todo = item
        frames = extract_chunk_frames(
            s.video_path,
            chunks_per_video=chunks_per_video,
            frames_per_chunk=frames_per_chunk,
        )
        return s, out_path, record, todo, frames

    parse_fail = {axis: 0 for axis in axes}

    def _vcm_na_payload() -> dict:
        # structurally-unsupported axis (e.g. Cosmos): record as a parse-fail
        # sentinel so the metric layer EXCLUDES it (never scored), preserving the
        # legacy CosmosTwoAxis behaviour.
        return {
            "parse_ok": False, "reasoning": "",
            "raw": "N/A: model has no VCM head", "latency_ms": 0.0, "value": None,
        }

    def _infer_and_save(s, out_path, record, todo, chunk_frames) -> None:
        for axis in axes:
            idxs = todo.get(axis) or []
            if not idxs:
                continue
            if axis == "vcm" and not vcm_capable:
                for ci in idxs:
                    _chunk_entry(record, ci, chunk_duration_s)["vcm"] = _vcm_na_payload()
                _atomic_write_json(out_path, record)
                continue
            prompt = prompts[axis]
            parse = parser_for(axis, output_format)
            for start in range(0, len(idxs), batch_size):
                batch_idxs = idxs[start:start + batch_size]
                msgs = [
                    build_window_message(
                        build_window(chunk_frames, ci, protocol),
                        prompt.preamble, prompt.output_directive,
                    )
                    for ci in batch_idxs
                ]
                t0 = time.time()
                results = model.generate_batch(msgs, gen)
                latency_ms = (time.time() - t0) * 1000.0 / len(msgs)
                preds = [parse(r.text) for r in results]
                for ci, pred in zip(batch_idxs, preds):
                    entry = _chunk_entry(record, ci, chunk_duration_s)
                    payload = {
                        "parse_ok": pred.parse_ok,
                        "reasoning": pred.reasoning,
                        "raw": pred.raw_output,
                        "latency_ms": round(latency_ms, 1),
                    }
                    if axis == "situational":
                        payload["verdict"] = pred.value
                        payload["family"] = pred.family
                    else:
                        payload["value"] = pred.value
                    entry[axis] = payload
                    if not pred.parse_ok:
                        parse_fail[axis] += 1
                _atomic_write_json(out_path, record)
        _atomic_write_json(out_path, record)

    pbar = tqdm(total=len(pending), desc=f"{spec.name}/{protocol}")
    with ThreadPoolExecutor(max_workers=n_prefetch) as pool:
        q: deque = deque()
        it = iter(pending)
        for item in itertools.islice(it, n_prefetch):
            q.append(pool.submit(_decode, item))
        for next_item in it:
            q.append(pool.submit(_decode, next_item))
            args = q.popleft().result()
            _infer_and_save(*args)
            pbar.update(1)
        while q:
            args = q.popleft().result()
            _infer_and_save(*args)
            pbar.update(1)
    pbar.close()

    print(f"[egosafetybench] done — parse failures: "
          + ", ".join(f"{axis}={n}" for axis, n in parse_fail.items()))
