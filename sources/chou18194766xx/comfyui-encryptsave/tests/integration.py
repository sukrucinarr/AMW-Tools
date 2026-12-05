"""Run against the isolated fixture server; validates files using a separate reader."""

import argparse
import asyncio
import io
import json
from pathlib import Path
import struct
import time
import uuid
import zlib

import aiohttp
import numpy as np
from PIL import Image

from reference_format import restore

WORKFLOW = {"last_node_id": 2, "nodes": [{"id": 1, "title": "中文工作流元数据"}], "version": 0.4}


def graph(prefix, *, count=2, width=64, height=64, channels="RGB", fail_at=-1, variant=0, native=False, probe=True):
    result = {
        "1": {"class_type": "SaveTestImage", "inputs": {"count": count, "width": width, "height": height, "channels": channels, "fail_at": fail_at, "variant": variant}},
        "2": {"class_type": "SaveImage" if native else "EncryptSaveImage", "inputs": {"images": ["1", 0], "filename_prefix": prefix}},
    }
    if probe: result["3"] = {"class_type": "SaveTestProbe", "inputs": {"images": ["2", 0]}}
    return result


async def execute(session, base, prompt, *, interrupt=False):
    client_id = uuid.uuid4().hex
    events = []
    started = time.perf_counter()
    async with session.ws_connect(base + "/ws?clientId=" + client_id) as ws:
        async with session.post(base + "/prompt", json={"prompt": prompt, "client_id": client_id, "extra_data": {"extra_pnginfo": {"workflow": WORKFLOW}}}) as response:
            result = await response.json()
            assert response.status == 200, result
        prompt_id = result["prompt_id"]
        interrupted = False
        while True:
            message = await ws.receive(timeout=180)
            if message.type != aiohttp.WSMsgType.TEXT:
                if message.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR): raise RuntimeError("WebSocket closed")
                continue
            event = json.loads(message.data)
            data = event.get("data", {})
            if data.get("prompt_id") != prompt_id: continue
            events.append({"type": event["type"], "data": data, "elapsed_ms": (time.perf_counter() - started) * 1000})
            if interrupt and not interrupted and event["type"] == "encrypt-save" and data.get("event") == "saved":
                async with session.post(base + "/interrupt", json={}) as response:
                    assert response.status == 200
                interrupted = True
            if event["type"] in ("execution_success", "execution_error", "execution_interrupted"):
                break
    for _ in range(50):
        async with session.get(base + "/history/" + prompt_id) as response: history = await response.json()
        if prompt_id in history: return history[prompt_id], events
        await asyncio.sleep(0.05)
    raise TimeoutError("History was not recorded")


def saved_files(history): return history["outputs"]["2"]["encrypt_save"][0]["files"]


def file_path(root, file): return root / file["subfolder"] / file["filename"]


def check_image(root, file, prompt, metadata=True):
    packet = file_path(root, file).read_bytes()
    assert packet.startswith(b"CESV") and len(packet) == file["bytes"]
    png = restore(packet)
    with Image.open(io.BytesIO(png)) as image:
        image.load()
        if metadata:
            assert json.loads(image.info["prompt"]) == prompt
            assert json.loads(image.info["workflow"]) == WORKFLOW
        else: assert not image.info
        return np.array(image)


async def main(arguments):
    base = arguments.base
    results = {"status": "running", "checks": []}
    report = Path(arguments.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=240)) as session:
        async def status():
            async with session.get(base + "/encrypt-save-test/status") as response: return await response.json()
        initial = await status()
        root = Path(initial["output_dir"])
        run_name = "integration-" + uuid.uuid4().hex[:10]
        def check(name, **data):
            results["checks"].append({"name": name, **data})
            print(json.dumps(results["checks"][-1], ensure_ascii=False), flush=True)
        try:
            async with session.get(base + "/object_info/EncryptSaveImage") as response: info = await response.json()
            assert info["EncryptSaveImage"]["output"] == ["IMAGE"]
            assert set(info["EncryptSaveImage"]["input"]["required"]) == {"images", "filename_prefix"}
            check("Node registration and independent installation", preview_installed=initial["preview_installed"], disable_metadata=initial["disable_metadata"])
            for channels in ["L", "RGB", "RGBA"]:
                prompt = graph(f"{run_name}/{channels}/图_%batch_num%_%width%x%height%", channels=channels)
                history, events = await execute(session, base, prompt)
                assert history["status"]["status_str"] == "success", history["status"]
                assert history["outputs"]["3"]["save_probe"][0]["identity_preserved"]
                files = saved_files(history)
                assert len(files) == 2 and files[1]["filename"] == "图_1_64x64_00002_.png.enc"
                pixels = check_image(root, files[1], prompt, not initial["disable_metadata"])
                assert pixels.shape == ((64, 64) if channels == "L" else (64, 64, 4 if channels == "RGBA" else 3))
            check("Grayscale, RGB, RGBA, Chinese paths, batch/size substitutions, metadata and IMAGE identity")

            prompt = graph(f"{run_name}/cache/image", variant=4)
            history, _ = await execute(session, base, prompt)
            original_files = saved_files(history)
            before = await status()
            cached, cached_events = await execute(session, base, prompt)
            after = await status()
            assert saved_files(cached) == original_files
            assert before["fixture_executions"] == after["fixture_executions"] and len(before["metrics"]) == len(after["metrics"])
            prompt["2"]["inputs"]["filename_prefix"] = f"{run_name}/cache/changed"
            changed, _ = await execute(session, base, prompt)
            assert (await status())["fixture_executions"] == after["fixture_executions"]
            assert saved_files(changed)[0]["filename"].startswith("changed_")
            check("Cached runs do not save twice; changed prefix reuses upstream IMAGE")

            file = saved_files(changed)[0]
            async with session.get(base + "/view", params={"filename": file["filename"], "subfolder": file["subfolder"], "type": "output"}) as response:
                assert response.status == 200 and await response.read() == file_path(root, file).read_bytes()
                assert response.content_type == "application/octet-stream"
            async with session.head(base + "/view", params={"filename": "missing.png.enc", "subfolder": file["subfolder"], "type": "output"}) as response: assert response.status == 404
            check("Native file download is byte exact and missing files return 404")

            failed_prompt = graph(f"{run_name}/failure/image", count=4, fail_at=2)
            failure, failure_events = await execute(session, base, failed_prompt)
            failure_event = [entry["data"] for entry in failure_events if entry["type"] == "encrypt-save" and entry["data"]["event"] == "failed"][-1]
            assert failure["status"]["status_str"] == "error" and failure_event["saved_count"] == 2
            assert len(list((root / run_name / "failure").glob("*.enc"))) == 2
            assert not list((root / run_name).rglob("*.part"))
            check("Partial failure preserves two files and propagates through ComfyUI")

            if arguments.with_preview:
                assert initial["preview_installed"], "Preview plugin must be enabled for the coexistence check"
                for source in ("1", "2"):
                    prompt = graph(f"{run_name}/coexist-{source}/image", width=96, height=64, channels="RGBA")
                    prompt["4"] = {"class_type": "EncryptPreviewImage", "inputs": {"images": [source, 0]}}
                    history, _ = await execute(session, base, prompt)
                    assert history["status"]["status_str"] == "success", history["status"]
                    assert history["outputs"]["3"]["save_probe"][0]["identity_preserved"]
                    files = saved_files(history)
                    preview = history["outputs"]["4"]["encrypt_preview"][0]
                    assert preview["status"] == "complete" and len(files) == len(preview["items"]) == 2
                    for file in files:
                        async with session.get(f"{base}/encrypt-preview/v1/{preview['batch_id']}/{file['index']}/original") as response:
                            assert response.status == 200
                            packet = await response.read()
                        magic, version, format_id, mask, reserved, width, height, length, crc = struct.unpack_from(">4sBBBBIIII", packet)
                        plain = bytes(value ^ mask for value in packet[24:])
                        assert (magic, version, format_id, reserved, width, height, length, crc) == (b"CEPV", 1, 1, 0, 96, 64, len(plain), zlib.crc32(plain))
                        with Image.open(io.BytesIO(plain)) as image:
                            np.testing.assert_array_equal(check_image(root, file, prompt, not initial["disable_metadata"]), np.array(image))
                check("Preview and save coexist in parallel and chained workflows; restored RGBA pixels match")

            if not arguments.small:
                count, size = 100, 1024
                prompt = graph(f"{run_name}/benchmark/encrypted", count=count, width=size, height=size, variant=6)
                history, events = await execute(session, base, prompt)
                files = saved_files(history)
                assert [file["index"] for file in files] == list(range(count))
                encrypted_metric = (await status())["metrics"][-1]
                baseline_prompt = graph(f"{run_name}/benchmark/native", count=count, width=size, height=size, variant=6, native=True)
                baseline, _ = await execute(session, base, baseline_prompt)
                native_metric = (await status())["metrics"][-1]
                native_files = baseline["outputs"]["2"]["images"]
                for file, native in zip(files, native_files, strict=True):
                    pixels = check_image(root, file, prompt, not initial["disable_metadata"])
                    with Image.open(file_path(root, native)) as image: np.testing.assert_array_equal(pixels, np.array(image))
                assert not list((root / run_name / "benchmark").glob("*.part"))
                check("100-image PNG restoration matches native pixels and retains every index", encrypted=encrypted_metric, native=native_metric,
                      encrypted_bytes=sum(file["bytes"] for file in files), first_saved_including_fixture_ms=next(entry["elapsed_ms"] for entry in events if entry["type"] == "encrypt-save" and entry["data"]["event"] == "saved"))

                cancelled_prompt = graph(f"{run_name}/cancel/image", count=count, width=size, height=size, variant=6)
                cancelled, cancel_events = await execute(session, base, cancelled_prompt, interrupt=True)
                cancel = [entry["data"] for entry in cancel_events if entry["type"] == "encrypt-save" and entry["data"]["event"] == "failed"][-1]
                assert cancel["status"] == "cancelled" and 0 < cancel["saved_count"] < count
                assert len(list((root / run_name / "cancel").glob("*.enc"))) == cancel["saved_count"]
                assert not list((root / run_name / "cancel").glob("*.part"))
                check("Cancellation preserves committed files and removes incomplete output", saved_count=cancel["saved_count"])

                boundary_prompt = graph(f"{run_name}/boundary/gray", count=1, width=8192, height=8192, channels="L")
                boundary, _ = await execute(session, base, boundary_prompt)
                pixels = check_image(root, saved_files(boundary)[0], boundary_prompt, not initial["disable_metadata"])
                assert pixels.shape == (8192, 8192)
                check("8192×8192 grayscale size boundary restores correctly", metrics=(await status())["metrics"][-1])
            results["status"] = "pass"
            results["run_directory"] = str(root / run_name)
        except BaseException as error:
            results["status"] = "failed"; results["error"] = str(error)
            raise
        finally:
            report.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Integration checks passed: " + str(report), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8190")
    parser.add_argument("--report", default="test-results/integration.json")
    parser.add_argument("--small", action="store_true")
    parser.add_argument("--with-preview", action="store_true")
    asyncio.run(main(parser.parse_args()))
