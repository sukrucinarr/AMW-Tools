from __future__ import annotations

import argparse
import base64
import io
import json
import shutil
import subprocess
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageSequence, ImageStat

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import snow_meme as snow  # noqa: E402

ORIGINAL_URLOPEN = urllib.request.urlopen


@pytest.fixture(autouse=True)
def no_external_requests(monkeypatch):
    for prefix in ("SNOW_MEME", "MEME_IMAGE", "OPENAI"):
        for suffix in ("API_KEY", "BASE_URL", "MODEL"):
            monkeypatch.delenv(f"{prefix}_{suffix}", raising=False)

    def local_only(request, *args, **kwargs):
        url = request.full_url if isinstance(request, urllib.request.Request) else str(request)
        assert urlparse(url).hostname in {"127.0.0.1", "localhost"}, "Tests must never call a real image provider"
        return ORIGINAL_URLOPEN(request, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", local_only)


@pytest.fixture
def pack(tmp_path):
    reference = tmp_path / "原图 猫.png"
    Image.new("RGB", (96, 96), "navy").save(reference)
    root = tmp_path / "我的表情包"
    assert snow.main(["init", "--reference", str(reference), "--output", str(root), "--count", "16"]) == 0
    return root, root / "plan.json"


def generation_args(plan_path, **overrides):
    values = dict(plan=plan_path, all=False, limit=3, index=None, dry_run=False,
                  allow_paid=False, force=False, size="1536x1024")
    values.update(overrides)
    return argparse.Namespace(**values)


def sheet(index=1, *, keyposes=False, forward=False):
    rows, cols, cell = (2, 2, 112) if keyposes else (2, 4, 128)
    image = Image.new("RGBA", (cols * cell, rows * cell), (255, 0, 255, 255))
    draw = ImageDraw.Draw(image)
    for frame in range(rows * cols):
        x, y = (frame % cols) * cell, (frame // cols) * cell
        color = ((70 + index * 9) % 180, 112, 220, 255)
        if keyposes:
            shift = [0, 1, -1, 0][frame]
            draw.rounded_rectangle((x + 34, y + 28 + shift, x + 78, y + 82 + shift), radius=16, fill=color)
            draw.ellipse((x + 45, y + 46 + shift, x + 52, y + 53 + shift), fill="white")
            draw.ellipse((x + 61, y + 46 + shift, x + 68, y + 53 + shift), fill="white")
            if frame == 1:
                draw.arc((x + 46, y + 54, x + 66, y + 70), 20, 160, fill="white", width=3)
            if frame == 2:
                draw.ellipse((x + 74, y + 18, x + 90, y + 34), fill=(170, 150, 235, 255))
        else:
            shift = frame * 2 if forward else [0, 3, 6, 3, 0, -3, -6, -3][frame]
            draw.rounded_rectangle((x + 30, y + 30, x + 98, y + 98), radius=18, fill=color)
            draw.ellipse((x + 44 + shift, y + 54, x + 58 + shift, y + 68), fill="white")
            draw.ellipse((x + 70 + shift, y + 54, x + 84 + shift, y + 68), fill="white")
    return image


GIF_DELAYS = [200, 80, 90, 100, 110, 120, 130, 140]


def save_animation(target, index):
    source = sheet(index, forward=True)
    frames = [source.crop((x, y, x + 128, y + 128))
              for y in (0, 128) for x in (0, 128, 256, 384)]
    frames[0].save(target, "GIF", save_all=True, append_images=frames[1:],
                   duration=GIF_DELAYS, loop=0)


def import_sheets(root, plan_path, count=3, *, keyposes=False):
    _, plan = snow.load_plan(plan_path)
    for index in range(1, count + 1):
        image_path = root / f"fixture-{index}.png"
        sheet(index, keyposes=keyposes).save(image_path)
        snow.accept_image(root, plan, index, image_path)
    return plan


def test_init_snapshots_reference_and_prompts_without_calls(pack):
    root, path = pack
    _, plan = snow.load_plan(path)
    assert plan["layout"] == "2x4"
    assert plan["source_mode"] == "dense_frames"
    assert len(plan["items"]) == len(plan["image_prompts"]) == 16
    assert plan["ending_pose"] == "result"
    assert "keep the thumb raised" in plan["items"][10]["motion"]
    assert "#FF00FF" in plan["image_prompts"][0]
    assert "2x4" in plan["image_prompts"][0] or "2-row" in plan["image_prompts"][0]
    assert (root / "reference.png").is_file()
    assert not (root / "accepted.json").exists()


def test_photo_orientation_is_applied_before_metadata_removal(tmp_path):
    reference = tmp_path / "phone.jpg"
    photo = Image.new("RGB", (80, 40), "red")
    exif = Image.Exif()
    exif[274] = 6
    exif[305] = "private metadata"
    photo.save(reference, exif=exif)
    root = tmp_path / "pack"
    assert snow.main(["init", "--reference", str(reference), "--output", str(root)]) == 0
    with Image.open(root / "reference.png") as image:
        assert image.size == (40, 80)
        assert not image.getexif()


def test_dry_run_and_fee_gate_precede_credentials(pack):
    _, path = pack
    result = snow.generate(generation_args(path, dry_run=True))
    assert result["pending_indices"] == [1, 2, 3]
    assert result["requests"] == 3
    assert result["endpoint"] == "/images/edits"
    with pytest.raises(ValueError, match="allow-paid"):
        snow.generate(generation_args(path))
    with pytest.raises(ValueError, match="Approve"):
        snow.generate(generation_args(path, all=True, allow_paid=True))
    with pytest.raises(ValueError, match="Approve"):
        snow.generate(generation_args(path, index=[4], allow_paid=True))


def test_init_refuses_existing_work_and_invalid_wechat_count(pack):
    root, _ = pack
    original = (root / "plan.json").read_bytes()
    assert snow.main(["init", "--reference", str(root / "reference.png"), "--output", str(root)]) == 1
    assert original == (root / "plan.json").read_bytes()
    assert snow.main(["init", "--reference", str(root / "reference.png"),
                      "--output", str(root / "invalid"), "--count", "18"]) == 1
    assert not (root / "invalid").exists()


def test_accept_provenance_duplicate_rejection_and_invalidations(pack):
    root, path = pack
    plan = import_sheets(root, path)
    status = snow.status(argparse.Namespace(plan=path))
    assert status["accepted_indices"] == [1, 2, 3]
    image_path = root / "fixture-1.png"
    with pytest.raises(ValueError, match="already accepted"):
        snow.accept_image(root, plan, 1, image_path)
    with pytest.raises(ValueError, match="same source"):
        snow.accept_image(root, plan, 4, image_path)
    plan["items"][1]["motion"] = "deliberately changed"
    snow.write_json(path, plan)
    assert snow.status(argparse.Namespace(plan=path))["accepted_indices"] == [1, 3]
    Image.new("RGBA", (96, 96), "green").save(root / "reference.png")
    assert snow.status(argparse.Namespace(plan=path))["accepted_indices"] == []


def test_changed_or_missing_raw_image_is_not_reused(pack):
    root, path = pack
    import_sheets(root, path)
    records = snow.accepted_records(root)
    (root / records["1"]["path"]).write_bytes(b"corrupt")
    (root / records["2"]["path"]).unlink()
    assert snow.status(argparse.Namespace(plan=path))["pending_indices"][:2] == [1, 2]
    _, plan = snow.load_plan(path)
    snow.accept_image(root, plan, 1, root / "fixture-1.png")
    assert 1 in snow.status(argparse.Namespace(plan=path))["accepted_indices"]


def test_accept_rejects_gif_and_traversal(pack):
    root, path = pack
    _, plan = snow.load_plan(path)
    gif = root / "not-a-sheet.gif"
    Image.new("RGB", (128, 128)).save(gif)
    with pytest.raises(ValueError, match="single PNG"):
        snow.accept_image(root, plan, 1, gif)
    plan["reference"] = "../outside.png"
    snow.write_json(path, plan)
    with pytest.raises(ValueError, match="inside"):
        snow.load_plan(path)


@pytest.fixture
def fake_provider(monkeypatch):
    requests = []
    fail_at = {"request": None}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append({"path": self.path, "body": data, "headers": self.headers})
            self.send_response(503 if fail_at["request"] == len(requests) else 200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            if fail_at["request"] == len(requests):
                self.wfile.write(b'{"error":"fixture error test-key-do-not-log"}')
                return
            buffer = io.BytesIO()
            if b'name="output_format"\r\n\r\ngif\r\n' in data:
                save_animation(buffer, len(requests))
            else:
                sheet(len(requests)).save(buffer, "PNG")
            self.wfile.write(json.dumps({"data": [{"b64_json": base64.b64encode(buffer.getvalue()).decode()}]}).encode())

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    monkeypatch.setenv("SNOW_MEME_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("SNOW_MEME_API_KEY", "test-key-do-not-log")
    monkeypatch.setenv("SNOW_MEME_MODEL", "fixture-image-editor")
    try:
        yield requests, fail_at
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


def test_actual_multipart_includes_reference_bytes_and_resume(pack, fake_provider):
    root, path = pack
    requests, _ = fake_provider
    assert snow.generate(generation_args(path, allow_paid=True))["requests"] == 3
    reference_bytes = (root / "reference.png").read_bytes()
    for request in requests:
        assert request["path"] == "/v1/images/edits"
        assert b'name="image[]"' in request["body"]
        assert reference_bytes in request["body"]
        assert b"fixture-image-editor" in request["body"]
    assert snow.generate(generation_args(path, allow_paid=True))["requests"] == 0
    assert len(requests) == 3
    assert "test-key-do-not-log" not in (root / "accepted.json").read_text(encoding="utf-8")
    assert "test-key-do-not-log" not in path.read_text(encoding="utf-8")


def test_failed_batch_persists_success_and_redacts_errors(pack, fake_provider, capsys):
    root, path = pack
    requests, fail_at = fake_provider
    fail_at["request"] = 2
    assert snow.main(["generate", "--plan", str(path), "--allow-paid"]) == 1
    error = capsys.readouterr().err
    assert "test-key-do-not-log" not in error
    assert "HTTP 503" in error
    assert snow.status(argparse.Namespace(plan=path))["accepted_indices"] == [1]
    fail_at["request"] = None
    assert snow.generate(generation_args(path, allow_paid=True))["requests"] == 2
    assert len(requests) == 4


def test_native_gif_edit_uploads_reference_and_keeps_preview_gate(pack, fake_provider):
    root, _ = pack
    native = root / "native"
    assert snow.main(["init", "--reference", str(root / "reference.png"), "--output", str(native),
                      "--source-mode", "native_gif", "--subject", "白猫、蓝眼、红围巾"]) == 0
    path = native / "plan.json"
    _, plan = snow.load_plan(path)
    dry = snow.generate(generation_args(path, size=None, dry_run=True))
    assert dry["requests"] == 3
    assert dry["reference"] == str(native / "reference.png")
    assert dry["endpoint"] == "/images/edits" and dry["output_format"] == "gif"
    assert dry["size"] == "auto"
    with pytest.raises(ValueError, match="allow-paid"):
        snow.generate(generation_args(path))
    with pytest.raises(ValueError, match="Approve"):
        snow.generate(generation_args(path, index=[4], allow_paid=True))
    static = root / "static.gif"
    Image.new("RGB", (64, 64), "red").save(static)
    with pytest.raises(ValueError, match="at least 2 frames"):
        snow.accept_image(native, plan, 1, static)
    requests, _ = fake_provider
    assert snow.generate(generation_args(path, size=None, allow_paid=True))["requests"] == 3
    reference_bytes = (native / "reference.png").read_bytes()
    for index, request in enumerate(requests):
        assert request["path"] == "/v1/images/edits"
        assert b'name="image[]"' in request["body"]
        assert reference_bytes in request["body"]
        assert b'name="output_format"\r\n\r\ngif\r\n' in request["body"]
        assert b'name="size"\r\n\r\nauto\r\n' in request["body"]
        assert plan["image_prompts"][index].encode() in request["body"]
    assert "白猫、蓝眼、红围巾" in plan["image_prompts"][0]
    assert snow.generate(generation_args(path, allow_paid=True))["requests"] == 0
    assert all(record["path"].endswith(".gif") for record in snow.accepted_records(native).values())


@pytest.mark.parametrize("url", ["http://remote.invalid/v1", "file:///path", "https://u:p@host/v1", "https://host/v1?key=abc"])
def test_provider_rejects_unsafe_urls(monkeypatch, url):
    monkeypatch.setenv("SNOW_MEME_BASE_URL", url)
    monkeypatch.setenv("SNOW_MEME_API_KEY", "fixture")
    monkeypatch.setenv("SNOW_MEME_MODEL", "fixture")
    with pytest.raises(ValueError):
        snow.provider_config()


def test_dense_preview_is_real_animation_and_approval_is_bound(pack):
    root, path = pack
    import_sheets(root, path)
    result = snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=False))
    output = Path(result["output"])
    assert (output / "preview.html").is_file()
    assert len(list((output / "named-gifs").glob("*.gif"))) == 3
    with Image.open(output / "wechat-submit/main/01.gif") as gif:
        assert gif.size == (240, 240)
        assert gif.n_frames > 1
        assert "loop" not in gif.info
        delays = [frame.info["duration"] for frame in ImageSequence.Iterator(gif)]
        assert sum(delays) == 2400
        assert delays[-1] > delays[0] > delays[1]
    assert snow.approve(argparse.Namespace(plan=path))["approved"]
    assert snow.status(argparse.Namespace(plan=path))["preview_approved"]
    plan = snow.read_json(path)
    plan["name"] = "new plan name"
    snow.write_json(path, plan)
    assert not snow.status(argparse.Namespace(plan=path))["preview_approved"]


def test_legacy_plan_retimes_accepted_sources_and_requires_fresh_preview(pack):
    root, path = pack
    import_sheets(root, path)
    plan = snow.read_json(path)
    del plan["play_count"], plan["min_duration_ms"], plan["ending_pose"]
    snow.write_json(path, plan)
    args = argparse.Namespace(plan=path, preview=True, relaxed_preview=False)
    original = snow.build(args)
    first = snow.read_json(Path(original["output"]) / "manifest.json")["items"][0]
    assert (first["gif_play_count"], first["gif_total_duration_ms"]) == (1, 2400)
    plan.update(play_count=2, min_duration_ms=3500, end_frames={"1": 5})
    snow.write_json(path, plan)
    with pytest.raises(ValueError, match="rebuild"):
        snow.approve(argparse.Namespace(plan=path))
    revised = snow.build(args)
    folder = Path(revised["output"])
    item = snow.read_json(folder / "manifest.json")["items"][0]
    with Image.open(folder / item["named_gif"]) as gif:
        assert gif.n_frames == 5
        assert gif.info["loop"] == 1
        assert sum(frame.info["duration"] for frame in ImageSequence.Iterator(gif)) == 3500
        gif.seek(4)
        last = gif.convert("RGB")
        with Image.open(Path(original["output"]) / first["named_gif"]) as prior:
            prior.seek(4)
            target_error = ImageStat.Stat(ImageChops.difference(last, prior.convert("RGB"))).mean
            assert 5 < prior.n_frames < 8
            prior.seek(prior.n_frames - 1)
            reset_error = ImageStat.Stat(ImageChops.difference(last, prior.convert("RGB"))).mean
            assert sum(target_error) < sum(reset_error)


def test_draft_cannot_approve_and_builds_never_overwrite(pack):
    root, path = pack
    import_sheets(root, path)
    one = snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=True))
    with pytest.raises(ValueError, match="draft"):
        snow.approve(argparse.Namespace(plan=path))
    two = snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=True))
    assert one["output"] != two["output"]
    assert (Path(one["output"]) / "preview.html").is_file()
    with pytest.raises(ValueError, match="only"):
        snow.build(argparse.Namespace(plan=path, preview=False, relaxed_preview=True))


def test_incomplete_pack_and_qc_failure_cannot_be_delivered(pack):
    root, path = pack
    with pytest.raises(ValueError, match="Approve"):
        snow.build(argparse.Namespace(plan=path, preview=False, relaxed_preview=False))
    with pytest.raises(ValueError, match="missing"):
        snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=False))
    _, plan = snow.load_plan(path)
    for index in range(1, 4):
        image = root / f"blank-{index}.png"
        Image.new("RGBA", (512, 256), (255, 0, 255 - index, 255)).save(image)
        snow.accept_image(root, plan, index, image)
    with pytest.raises(ValueError):
        snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=False))
    assert not (root / "latest-preview.json").exists()
    assert list((root / "builds").glob("*/FAILED.json"))


@pytest.mark.parametrize("source_mode", ["keyposes", "dense_frames", "native_gif"])
def test_full_16_pack_exports_wechat_assets(tmp_path, source_mode):
    reference = tmp_path / "reference.png"
    Image.new("RGB", (80, 80), "blue").save(reference)
    root = tmp_path / "keypose-pack"
    assert snow.main(["init", "--reference", str(reference), "--output", str(root),
                      "--mode", "wechat", "--source-mode", source_mode, "--subject", "蓝色方脸卡通角色"]) == 0
    path = root / "plan.json"
    if source_mode == "native_gif":
        _, plan = snow.load_plan(path)
        for index in range(1, 17):
            source = root / f"fixture-{index}.gif"
            save_animation(source, index)
            snow.accept_image(root, plan, index, source)
    else:
        import_sheets(root, path, count=16, keyposes=source_mode == "keyposes")
    snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=False))
    snow.approve(argparse.Namespace(plan=path))
    result = snow.build(argparse.Namespace(plan=path, preview=False, relaxed_preview=False))
    output = Path(result["output"])
    assert len(list((output / "wechat-submit/main").glob("*.gif"))) == 16
    assert len(list((output / "wechat-submit/thumbs").glob("*.png"))) == 16
    for name, size in [("cover", (240, 240)), ("icon", (50, 50)), ("banner", (750, 400))]:
        with Image.open(output / "wechat-submit" / f"{name}.png") as image:
            assert image.size == size
    for name in ("manifest.json", "manifest.csv", "qc_report.json", "preview.html"):
        assert (output / name).is_file()
    for gif in (output / "wechat-submit/main").glob("*.gif"):
        assert gif.stat().st_size < 500_000
    manifest = snow.read_json(output / "manifest.json")
    assert all(Path(item["source"]).is_file() for item in manifest["items"])
    wordless = [item for item in manifest["items"] if not item["text"]]
    assert [item["name"] for item in wordless] == ["摇屁股", "挠头疑惑", "小丑打扮", "闪身步"]
    assert all(item["caption_reserved_height"] == 0 for item in wordless)
    if source_mode == "native_gif":
        for item in manifest["items"]:
            assert item["animation_source"] == "animated_gif"
            assert item["gif_frame_count"] == len(GIF_DELAYS)
            with Image.open(output / item["named_gif"]) as gif:
                assert "loop" not in gif.info
                delays = [frame.info["duration"] for frame in ImageSequence.Iterator(gif)]
                assert sum(delays) == 2400
                for delay, original in zip(delays, GIF_DELAYS):
                    assert abs(delay - original * 2400 / sum(GIF_DELAYS)) <= 10
    with pytest.raises(ValueError, match="separately"):
        snow.generate(generation_args(path, all=True, force=True, allow_paid=True))


def test_preview_gif_must_exist_before_approval(pack):
    root, path = pack
    import_sheets(root, path)
    result = snow.build(argparse.Namespace(plan=path, preview=True, relaxed_preview=False))
    gif = next((Path(result["output"]) / "named-gifs").glob("*.gif"))
    gif.unlink()
    with pytest.raises(ValueError, match="missing or changed"):
        snow.approve(argparse.Namespace(plan=path))


def test_copied_skill_runs_from_unrelated_directory(tmp_path):
    copied = tmp_path / "独立 安装" / "snow-meme"
    shutil.copytree(SKILL, copied, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"))
    reference = tmp_path / "照片.png"
    Image.new("RGB", (100, 100), "orange").save(reference)
    output = tmp_path / "新作品"
    cli = [sys.executable, str(copied / "scripts/snow_meme.py")]
    run = subprocess.run(cli + ["init", "--reference", str(reference), "--output", str(output)],
                         cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    status = subprocess.run(cli + ["status", "--plan", str(output / "plan.json")],
                            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert status.returncode == 0, status.stderr
    assert json.loads(status.stdout)["pending_indices"] == list(range(1, 17))
    _, plan = snow.load_plan(output / "plan.json")
    assert plan["mode"] == "self_use"
    assert [item["text"] for item in plan["items"]] == [
        "忠诚", "收到", "谢谢你", "笑死我了", "已躺平", "谢谢老板",
        "我已急哭", "你能成大事", "", "？？？", "这是好事啊", "靓仔语塞",
        "", "激烈鼓掌", "", "",
    ]
    assert [item["name"] for item in plan["items"][-4:]] == ["挠头疑惑", "激烈鼓掌", "小丑打扮", "闪身步"]
    assert (copied / "assets/fonts/ZCOOLKuaiLe-Regular.ttf").is_file()
