"""Install only in an isolated ComfyUI instance; never ship in the plugin ZIP."""

import functools
import os
from pathlib import Path
import threading
import time
import weakref

from aiohttp import web
import numpy as np
from PIL import Image, ImageOps
import psutil
import torch

from comfy.cli_args import args
import folder_paths
from server import PromptServer

METRICS = []
TRACE = threading.local()


class SaveTestImage:
    executions = 0
    latest = lambda: None

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "count": ("INT", {"default": 2, "min": 1, "max": 256}),
            "width": ("INT", {"default": 1024, "min": 1, "max": 8192}),
            "height": ("INT", {"default": 1024, "min": 1, "max": 8192}),
            "channels": (["RGB", "RGBA", "L"],),
            "fail_at": ("INT", {"default": -1, "min": -1, "max": 255}),
            "variant": ("INT", {"default": 0, "min": 0, "max": 9999}),
        }}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "create"
    CATEGORY = "testing"

    def create(self, count, width, height, channels, fail_at, variant):
        type(self).executions += 1
        with Image.open(os.environ["ENCRYPT_SAVE_TEST_IMAGE"]) as source:
            with ImageOps.fit(source.convert("RGB" if channels == "RGBA" else channels), (width, height)) as image:
                base = np.asarray(image, dtype=np.float32) / 255.0
        if channels == "L": base = base[..., None]
        if channels == "RGBA":
            alpha = np.broadcast_to(np.linspace(0, 1, width, dtype=np.float32)[None, :, None], (height, width, 1))
            base = np.concatenate((base, alpha), axis=2)
        images = torch.empty((count, height, width, base.shape[-1]), dtype=torch.float32)
        for index in range(count):
            images[index] = torch.from_numpy(np.roll(base, (index + variant) % 4, axis=1).copy())
            images[index, 0, 0, 0] = index / 255.0
        if 0 <= fail_at < count: images[fail_at, 0, 0, 0] = float("nan")
        type(self).latest = weakref.ref(images)
        return (images,)


class SaveTestProbe:
    @classmethod
    def INPUT_TYPES(cls): return {"required": {"images": ("IMAGE",)}}
    RETURN_TYPES = ()
    FUNCTION = "check"
    OUTPUT_NODE = True
    CATEGORY = "testing"

    def check(self, images):
        return {"ui": {"save_probe": [{"identity_preserved": images is SaveTestImage.latest(), "shape": list(images.shape)}]}}


def timed_phase(name, function):
    @functools.wraps(function)
    def wrapped(*positional, **keyword):
        active = getattr(TRACE, "active", None)
        if active is None: return function(*positional, **keyword)
        start = time.perf_counter()
        try: return function(*positional, **keyword)
        finally:
            active["phase_ms"][name] = active["phase_ms"].get(name, 0) + (time.perf_counter() - start) * 1000
            if name == "publish" and "first_publish_ms" not in active:
                active["first_publish_ms"] = (time.perf_counter() - active["started"]) * 1000
    return wrapped


def measured_node(name, function):
    @functools.wraps(function)
    def wrapped(self, images, *positional, **keyword):
        process = psutil.Process()
        record = {"node": name, "count": len(images), "shape": list(images.shape), "phase_ms": {},
                  "rss_start": process.memory_info().rss, "started": time.perf_counter(), "status": "failed"}
        cpu_start = sum(process.cpu_times()[:2])
        record["rss_peak"] = record["rss_start"]
        stop = threading.Event()
        def sample():
            while not stop.wait(0.01): record["rss_peak"] = max(record["rss_peak"], process.memory_info().rss)
        sampler = threading.Thread(target=sample, daemon=True); sampler.start()
        TRACE.active = record
        try:
            result = function(self, images, *positional, **keyword)
            record["status"] = "complete"
            return result
        finally:
            record["duration_ms"] = (time.perf_counter() - record["started"]) * 1000
            record["cpu_ms"] = (sum(process.cpu_times()[:2]) - cpu_start) * 1000
            record["rss_peak"] = max(record["rss_peak"], process.memory_info().rss)
            record["rss_growth"] = record["rss_peak"] - record["rss_start"]
            stop.set(); sampler.join(timeout=1)
            TRACE.active = None
            record.pop("started")
            METRICS.append(record)
    return wrapped


async def instrument(_app):
    import nodes
    import sys
    save_class = nodes.NODE_CLASS_MAPPINGS["EncryptSaveImage"]
    core = sys.modules[save_class.__module__ + ".save_core"]
    for name, function in [("png_encode", "encode_png"), ("cesv_total", "write_cesv"), ("file_writes", "write_all"), ("atomic_total", "write_atomic"), ("publish", "publish_no_replace")]:
        setattr(core, function, timed_phase(name, getattr(core, function)))
    save_class.save_images = measured_node("EncryptSaveImage", save_class.save_images)
    nodes.SaveImage.save_images = measured_node("SaveImage", nodes.SaveImage.save_images)


@PromptServer.instance.routes.get("/encrypt-save-test/status")
async def status(request):
    import nodes
    return web.json_response({"fixture_executions": SaveTestImage.executions, "metrics": METRICS,
                              "preview_installed": "EncryptPreviewImage" in nodes.NODE_CLASS_MAPPINGS,
                              "disable_metadata": args.disable_metadata,
                              "output_dir": str(Path(folder_paths.get_output_directory()).resolve())})


PromptServer.instance.app.on_startup.append(instrument)
WEB_DIRECTORY = "./web"
NODE_CLASS_MAPPINGS = {"SaveTestImage": SaveTestImage, "SaveTestProbe": SaveTestProbe}
