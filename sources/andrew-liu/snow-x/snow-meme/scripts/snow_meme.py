#!/usr/bin/env python3
"""Portable reference-image -> independent animated sticker packs."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from PIL import Image, ImageOps, ImageSequence

import imagegen_client
import meme_pack as engine

VERSION = 1
PREVIEW_COUNT = 3
SOURCE_LAYOUTS = {"dense_frames": "2x4", "keyposes": "2x2", "native_gif": "gif"}


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object: {path.name}")
    return data


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def local_path(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if path == root.resolve() or not path.is_relative_to(root.resolve()):
        raise ValueError("Workspace paths must stay inside the pack directory.")
    return path


def load_plan(path: Path) -> tuple[Path, dict]:
    path = path.resolve()
    plan = read_json(path)
    if plan.get("schema_version") != VERSION:
        raise ValueError("Unsupported snow-meme plan version.")
    engine.validate_playback(plan.setdefault("play_count", 1),
                             plan.setdefault("min_duration_ms", engine.DEFAULT_MIN_DURATION_MS))
    if plan.get("ending_pose", "loop") not in ("result", "loop"):
        raise ValueError("ending_pose must be result or loop.")
    if plan["mode"] not in {"wechat", "self_use"}:
        raise ValueError("Pack mode must be wechat or self_use.")
    engine.validate_pack_size(plan["count"], plan["mode"])
    if plan["count"] < PREVIEW_COUNT or len(plan["items"]) != plan["count"]:
        raise ValueError("A pack needs at least 3 items; count must equal the item count.")
    ends = plan.get("end_frames", {})
    if not isinstance(ends, dict) or any(
        key not in {str(i) for i in range(1, plan["count"] + 1)} or type(frame) is not int or frame < 2
        for key, frame in ends.items()
    ):
        raise ValueError("end_frames maps sticker numbers to their last included frame (at least 2).")
    expected = SOURCE_LAYOUTS.get(plan["source_mode"])
    if expected is None:
        raise ValueError(f"Unsupported source mode: {plan['source_mode']}.")
    if plan["layout"] != expected:
        raise ValueError(f"Expected layout {expected} for {plan['source_mode']}.")
    if len(plan["image_prompts"]) != plan["count"]:
        raise ValueError("Each item must have its own animation prompt.")
    for entry, prompt in zip(plan["items"], plan["image_prompts"]):
        engine.MemeEntry(**entry)
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Animation prompts must be nonempty strings.")
    names = [entry["name"] for entry in plan["items"]]
    if len(set(names)) != len(names):
        raise ValueError("Each sticker needs a unique name.")
    reference = local_path(path.parent, plan["reference"])
    with Image.open(reference) as image:
        image.verify()
    return path.parent, plan


def item_signature(root: Path, plan: dict, index: int) -> str:
    signature = {
        "reference": file_digest(local_path(root, plan["reference"])),
        "subject": plan["subject"], "style": plan["style"],
        "source_mode": plan["source_mode"], "layout": plan["layout"],
        "item": plan["items"][index - 1], "prompt": plan["image_prompts"][index - 1],
    }
    if plan["source_mode"] == "native_gif":
        signature["reference_required"] = True
    return digest(signature)


def accepted_records(root: Path) -> dict:
    path = root / "accepted.json"
    return read_json(path).get("items", {}) if path.exists() else {}


def valid_record(root: Path, plan: dict, index: int, records: dict) -> dict | None:
    record = records.get(str(index))
    if not record or record["signature"] != item_signature(root, plan, index):
        return None
    path = local_path(root, record["path"])
    if not path.is_file() or file_digest(path) != record["sha256"]:
        return None
    return record


def source_fingerprint(root: Path, plan: dict, count: int) -> str:
    records = accepted_records(root)
    sources = []
    for index in range(1, count + 1):
        record = valid_record(root, plan, index, records)
        if record is None:
            raise ValueError(f"Sticker {index} is missing or stale; generate/accept it again.")
        sources.append({"index": index, "signature": record["signature"], "sha256": record["sha256"]})
    playback = {key: plan[key] for key in ("play_count", "min_duration_ms", "ending_pose", "end_frames") if key in plan}
    if plan.get("ending_pose", "result" if plan["play_count"] else "loop") == "result":
        playback["result_render_version"] = 2
    return digest({"sources": sources, **playback})


def require_approval(root: Path, plan: dict) -> None:
    path = root / "approval.json"
    if not path.exists():
        raise ValueError("Approve the first 3 GIFs with approve-preview before producing the full pack.")
    approval = read_json(path)
    if approval["plan_digest"] != digest(plan) or approval["sources"] != source_fingerprint(root, plan, PREVIEW_COUNT):
        raise ValueError("Preview approval is stale after plan/reference/source changes; review and approve again.")


def initialize(args: argparse.Namespace) -> dict:
    engine.validate_playback(args.play_count, args.min_duration_ms)
    output = args.output.resolve()
    reference = args.reference.resolve()
    with Image.open(reference) as image:
        snapshot = ImageOps.exif_transpose(image).convert("RGBA")
    snapshot.info.clear()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory is not empty; use a new pack directory.")
    entries = None
    if args.entries:
        entries_data = json.loads(args.entries.read_text(encoding="utf-8"))
        entries = [engine.MemeEntry(**item) for item in entries_data]
    themed = args.persona in engine.PERSONA_ENTRIES
    mode = args.mode
    if mode is None:
        mode = "wechat" if args.count is not None or entries is not None or themed else "self_use"
    count = args.count
    if count is None:
        if entries is not None:
            count = len(entries)
        else:
            count = 16 if mode == "wechat" or themed else len(engine.COMMON_ENTRIES)
    engine.validate_pack_size(count, mode)
    if count < PREVIEW_COUNT:
        raise ValueError("Use at least 3 stickers for the preview workflow.")
    if entries is None:
        entries = engine.default_entries(args.persona, count)
    elif len(entries) != count:
        raise ValueError("Custom entries count must equal --count.")
    if len({entry.name for entry in entries}) != len(entries):
        raise ValueError("Each sticker needs a unique name.")
    layout = SOURCE_LAYOUTS[args.source_mode]
    subject = args.subject
    hold_result = args.play_count != 0
    if hold_result:
        format_rules = {
            "dense_frames": "Draw a 2x4 grid of 8 consecutive frames, read row by row. Use the first cells for anticipation, the middle cells for the gesture and the last two for settling into its completed pose.",
            "keyposes": "Draw a 2x2 grid of four key poses, read row by row: starting pose, anticipation, arriving at the gesture, then its held result.",
            "native_gif": "Make one animated GIF moving forward into the finished gesture. Hold the final expression visibly.",
        }
        entries = [engine.RESULT_ENTRIES.get(entry, entry) for entry in entries]
        prompts = []
        for entry in entries:
            prompts.append(
                f"Use the attached reference character. Identity: {subject}. Style: {engine.style_prompt(args.style)}. "
                f"Sticker: {entry.name}. Chat context: {entry.scene}. Action: {entry.motion}. "
                f"{format_rules[args.source_mode]} Finish on the expressive result pose, distinct from the opening. "
                "Keep the final gesture in place. Keep each movement continuous, with a fixed camera, scale, "
                "identity, outfit and props. Keep the entire subject inside each frame with clear margins. "
                "Use a solid #FF00FF background and keep that color out of the foreground. No text, grid lines, borders or watermark."
            )
    elif layout == "gif":
        prompts = [
            "Animate the character in the attached reference image as one looping chat sticker. "
            f"Preserve their identity, facial features, silhouette, colors, and accessories. Character notes: {subject}. "
            f"Style: {engine.style_prompt(args.style)}. "
            f"Expression: {entry.name}. Action: {entry.motion}. "
            "Keep the character design, palette, scale, and camera consistent. "
            "Use a fixed view, generous margins, and a flat pure #FF00FF background. "
            "Animate one clear action, returning smoothly to the starting pose. "
            "Keep the foreground free of pure magenta. No text, borders, or watermark."
            for entry in entries
        ]
    else:
        card = engine.build_character_card(subject, args.style, "reference.png")
        prompts = [engine.image_prompt_for_entry(
            entry, index, subject, args.persona, args.style, card,
            "日常聊天，高频、清楚、动作有辨识度", "2x4", args.source_mode, "2x2", 16,
        )["prompt"] for index, entry in enumerate(entries, 1)]
    plan = {
        "schema_version": VERSION, "name": args.name, "reference": "reference.png",
        "subject": subject, "persona": args.persona, "style": args.style,
        "count": count, "mode": mode, "source_mode": args.source_mode,
        "play_count": args.play_count, "min_duration_ms": args.min_duration_ms,
        "ending_pose": "result" if hold_result else "loop",
        "layout": layout, "items": [asdict(entry) for entry in entries], "image_prompts": prompts,
    }
    output.mkdir(parents=True, exist_ok=True)
    snapshot.save(output / "reference.png", "PNG")
    write_json(output / "plan.json", plan)
    return {"plan": str(output / "plan.json"), "count": count,
            "next": "Review items and image_prompts, then generate/accept the first 3 animation sources."}


def accept_image(root: Path, plan: dict, index: int, source: Path, *, replace: bool = False) -> dict:
    if not 1 <= index <= plan["count"]:
        raise ValueError("Sticker index is outside the plan.")
    records = accepted_records(root)
    if valid_record(root, plan, index, records) and not replace:
        raise ValueError("Sticker already accepted; use --replace to explicitly supersede it.")
    native_gif = plan["source_mode"] == "native_gif"
    extension = "gif" if native_gif else "png"
    with Image.open(source) as image:
        if image.width < 8 or image.height < 8:
            raise ValueError("Animation source is too small.")
        if native_gif:
            if image.format != "GIF" or getattr(image, "n_frames", 1) < 2:
                raise ValueError("Import an animated GIF with at least 2 frames for native_gif.")
            for frame in ImageSequence.Iterator(image):
                frame.load()
        else:
            if image.format != "PNG" or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Import a single PNG animation sheet, not a GIF or an entire pack contact sheet.")
            image.verify()
    checksum = file_digest(source)
    if any(key != str(index) and value["sha256"] == checksum for key, value in records.items()):
        raise ValueError("The same source image cannot stand in for multiple independent stickers.")
    relative = f"raw/{index:02d}-{checksum}.{extension}"
    target = local_path(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and file_digest(target) != checksum:
        relative = f"raw/{index:02d}-{checksum}-{uuid.uuid4().hex[:12]}.{extension}"
        target = local_path(root, relative)
    if not target.exists():
        shutil.copyfile(source, target)
    record = {"path": relative, "sha256": checksum, "signature": item_signature(root, plan, index)}
    records[str(index)] = record
    write_json(root / "accepted.json", {"items": records})
    return {"index": index, **record, "qc": "not checked until build"}


def provider_config() -> imagegen_client.ImageProviderConfig:
    model = os.getenv("SNOW_MEME_MODEL") or os.getenv("MEME_IMAGE_MODEL") or os.getenv("OPENAI_MODEL")
    if not model:
        raise ValueError("Set SNOW_MEME_MODEL to a model supported by your Images API provider.")
    config = imagegen_client.ImageProviderConfig.from_env(
        base_url=os.getenv("SNOW_MEME_BASE_URL"), api_key=os.getenv("SNOW_MEME_API_KEY"), model=model,
    )
    parsed = urlparse(config.base_url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("API URL must not contain credentials, query strings, or fragments.")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ValueError("Use HTTPS for remote image providers (HTTP is only allowed on loopback).")
    return config


def generate(args: argparse.Namespace) -> dict:
    root, plan = load_plan(args.plan)
    if args.all:
        indices = list(range(1, plan["count"] + 1))
    elif args.index:
        indices = sorted(set(args.index))
    else:
        if not 1 <= args.limit <= plan["count"]:
            raise ValueError("--limit must be between 1 and the pack count.")
        indices = list(range(1, args.limit + 1))
    if any(index < 1 or index > plan["count"] for index in indices):
        raise ValueError("Sticker index is outside the plan.")
    if max(indices) > PREVIEW_COUNT:
        require_approval(root, plan)
        if args.force and min(indices) <= PREVIEW_COUNT:
            raise ValueError("Regenerate the first 3 separately, review and approve them again before forcing the rest.")
    records = accepted_records(root)
    pending = [i for i in indices if args.force or not valid_record(root, plan, i, records)]
    native_gif = plan["source_mode"] == "native_gif"
    reference = local_path(root, plan["reference"])
    size = args.size or ("auto" if native_gif else "1536x1024")
    output_format = "gif" if native_gif else "png"
    if args.dry_run or not pending:
        return {"dry_run": args.dry_run, "pending_indices": pending, "requests": len(pending),
                "reference": str(reference), "endpoint": "/images/edits", "size": size,
                "output_format": output_format}
    if not args.allow_paid:
        raise ValueError("API calls can cost money; pass --allow-paid only after user authorization.")
    config = provider_config()
    extra = {"background": "opaque"}
    if native_gif:
        extra["output_format"] = "gif"
    results = []
    for index in pending:
        if index > PREVIEW_COUNT:
            require_approval(root, plan)
        # Each successful item is persisted immediately; failures never retry or rebill automatically.
        with tempfile.TemporaryDirectory(prefix=".generation-", dir=root) as folder:
            path = Path(folder) / f"animation.{output_format}"
            imagegen_client.edit(
                plan["image_prompts"][index - 1], reference, path, config=config, size=size, extra=extra,
            )
            results.append(accept_image(root, plan, index, path, replace=args.force))
    return {"generated": results, "requests": len(results)}


def build(args: argparse.Namespace) -> dict:
    root, plan = load_plan(args.plan)
    if args.relaxed_preview and not args.preview:
        raise ValueError("Relaxed QC is only available for explicitly labelled draft previews.")
    if not args.preview:
        require_approval(root, plan)
    count = PREVIEW_COUNT if args.preview else plan["count"]
    fingerprint = source_fingerprint(root, plan, count)
    entries = [engine.MemeEntry(**entry) for entry in plan["items"][:count]]
    records = accepted_records(root)
    builds = root / "builds"
    builds.mkdir(exist_ok=True)
    kind = "preview" if args.preview else "pack"
    destination = builds / f"{kind}-{uuid.uuid4().hex[:12]}"
    destination.mkdir()
    native_gif = plan["source_mode"] == "native_gif"
    try:
        with tempfile.TemporaryDirectory(prefix=".sources-", dir=root) as folder:
            source_dir = Path(folder)
            for index in range(1, count + 1):
                source = local_path(root, records[str(index)]["path"])
                shutil.copyfile(source, source_dir / f"{index:02d}{source.suffix}")
            engine.build_pack(
                source_dir, destination, entries,
                mode="preview" if args.preview else plan["mode"], pack_name=plan["name"],
                style=plan["style"], persona=plan["persona"], author="Snow Meme",
                source_layout=plan["layout"], source_mode="motion_sheet" if native_gif else plan["source_mode"],
                quality_mode="preview" if args.relaxed_preview else "submission",
                strict_qc=not args.relaxed_preview, strict_continuity_qc=not args.relaxed_preview,
                allow_qc_warnings=args.relaxed_preview,
                play_count=plan["play_count"], min_duration_ms=plan["min_duration_ms"],
                hold_result=(plan["ending_pose"] == "result") if "ending_pose" in plan else None,
                end_frames=plan.get("end_frames"),
            )
        manifest = read_json(destination / "manifest.json")
        for item in manifest["items"]:
            source = records[str(item["index"])]
            item["source"] = str(local_path(root, source["path"]))
            item["source_sha256"] = source["sha256"]
        write_json(destination / "manifest.json", manifest)
        engine.write_preview_html(destination, manifest)
    except Exception as error:
        write_json(destination / "FAILED.json", {"error": str(error)})
        raise
    record = {
        "path": str(destination.relative_to(root)), "count": count,
        "sources": fingerprint, "draft": args.relaxed_preview,
        "manifest_sha256": file_digest(destination / "manifest.json"),
        "rendered_files": {
            str(path.relative_to(destination)): file_digest(path)
            for path in sorted(destination.rglob("*")) if path.is_file()
        },
    }
    write_json(root / f"latest-{kind}.json", record)
    return {"output": str(destination), "preview": str(destination / "preview.html"), **record}


def approve(args: argparse.Namespace) -> dict:
    root, plan = load_plan(args.plan)
    record_path = root / "latest-preview.json"
    if not record_path.exists():
        raise ValueError("Build and inspect the first 3 GIFs before approving them.")
    record = read_json(record_path)
    if record["draft"]:
        raise ValueError("A relaxed/draft preview cannot authorize full production; fix sources and pass strict QC.")
    if record["sources"] != source_fingerprint(root, plan, PREVIEW_COUNT):
        raise ValueError("Preview sources changed; rebuild and inspect the preview.")
    manifest = local_path(root, record["path"]) / "manifest.json"
    if not manifest.is_file() or file_digest(manifest) != record["manifest_sha256"]:
        raise ValueError("Preview output is missing or changed; rebuild the preview.")
    output = manifest.parent
    for relative, checksum in record["rendered_files"].items():
        artifact = local_path(output, relative)
        if not artifact.is_file() or file_digest(artifact) != checksum:
            raise ValueError("Preview output is missing or changed; rebuild the preview.")
    approval = {"plan_digest": digest(plan), "sources": record["sources"], "preview": record["path"]}
    write_json(root / "approval.json", approval)
    return {"approved": True, "next": "Generate or import remaining animation sources, then build the full pack."}


def status(args: argparse.Namespace) -> dict:
    root, plan = load_plan(args.plan)
    records = accepted_records(root)
    ready = [i for i in range(1, plan["count"] + 1) if valid_record(root, plan, i, records)]
    try:
        require_approval(root, plan)
        approved = True
    except ValueError:
        approved = False
    return {"name": plan["name"], "count": plan["count"], "accepted_indices": ready,
            "pending_indices": [i for i in range(1, plan["count"] + 1) if i not in ready],
            "preview_approved": approved}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Snapshot a reference and write a pack plan (no API calls).")
    init.add_argument("--reference", type=Path, required=True)
    init.add_argument("--output", type=Path, required=True)
    init.add_argument("--name", default="Snow Meme")
    init.add_argument("--subject", default="保留参考图的角色身份、画风、配色和标志特征")
    init.add_argument("--persona", default="日常聊天")
    init.add_argument("--style", default="clean-sticker", choices=sorted(engine.STYLE_PROMPTS))
    init.add_argument("--count", type=int, help="Defaults to the entry count, or 16.")
    init.add_argument("--mode", choices=["wechat", "self_use"], help="Defaults to self_use for the built-in general pack.")
    init.add_argument("--source-mode", choices=SOURCE_LAYOUTS, default="dense_frames",
                      help="native_gif requests GIF output from a provider that supports reference-image GIF edits.")
    init.add_argument("--entries", type=Path, help="JSON array: name, text, keyword, scene, motion.")
    init.add_argument("--play-count", type=int, default=1, help="Total plays per GIF (1 by default, 0 for infinite).")
    init.add_argument("--min-duration-ms", type=int, default=engine.DEFAULT_MIN_DURATION_MS,
                      help="Minimum duration per play in milliseconds (2400 by default, 0 to keep source timing).")
    init.set_defaults(handler=initialize)
    for name, handler in [("generate", generate), ("accept", None), ("build", build),
                          ("approve-preview", approve), ("status", status)]:
        command = commands.add_parser(name)
        command.add_argument("--plan", type=Path, required=True)
        command.set_defaults(handler=handler)
        if name == "generate":
            selection = command.add_mutually_exclusive_group()
            selection.add_argument("--all", action="store_true")
            selection.add_argument("--limit", type=int, default=PREVIEW_COUNT)
            selection.add_argument("--index", type=int, action="append")
            command.add_argument("--allow-paid", action="store_true")
            command.add_argument("--dry-run", action="store_true")
            command.add_argument("--force", action="store_true", help="Explicitly regenerate selected valid items.")
            command.add_argument("--size", help="Default: 1536x1024 for sheets, auto for native GIF.")
        elif name == "accept":
            command.add_argument("--index", type=int, required=True)
            command.add_argument("--image", type=Path, required=True)
            command.add_argument("--replace", action="store_true")
        elif name == "build":
            command.add_argument("--preview", action="store_true")
            command.add_argument("--relaxed-preview", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "accept":
            root, plan = load_plan(args.plan)
            result = accept_image(root, plan, args.index, args.image, replace=args.replace)
        else:
            result = args.handler(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
        message = str(error)
        for variable in ("SNOW_MEME_API_KEY", "MEME_IMAGE_API_KEY", "OPENAI_API_KEY"):
            if os.getenv(variable):
                message = message.replace(os.environ[variable], "***")
        print(f"snow-meme: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
