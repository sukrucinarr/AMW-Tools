# gpu_monitor.py
import threading, time, csv, os
from pathlib import Path
from datetime import datetime
try:
    import pynvml
    _HAS_NVML = True
except ImportError:
    _HAS_NVML = False


def resolve_data_path(data_path):
    """Resolve a dataset-relative media path against DATA_ROOT."""
    path = Path(os.path.expandvars(os.path.expanduser(str(data_path))))
    if path.is_absolute() and path.exists():
        return str(path)

    data_root = Path(os.environ.get("DATA_ROOT", Path.cwd() / "3D-RFT-data"))
    relative_path = str(data_path).lstrip("/\\")
    return str(data_root / relative_path)

class GPUMonitor:
    def __init__(self, device_index=0, interval_sec=0.2, csv_path="gpu_monitor.csv"):
        self.device_index = device_index
        self.interval_sec = interval_sec
        self.csv_path = csv_path
        self._stop = threading.Event()
        self._thread = None
        self._phase = "idle"  # set by training loop

        if _HAS_NVML:
            pynvml.nvmlInit()
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(device_index)
        else:
            print("[GPUMonitor] pynvml not installed; pip install nvidia-ml-py3")

        # create header
        if not os.path.exists(self.csv_path):
            with open(self.csv_path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["ts", "phase", "util_pct", "mem_used_MB", "mem_total_MB", "power_W"])

    def set_phase(self, name: str):
        self._phase = name

    def start(self):
        if not _HAS_NVML:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join()
        if _HAS_NVML:
            pynvml.nvmlShutdown()

    def _run(self):
        while not self._stop.is_set():
            ts = datetime.utcnow().isoformat()
            util = pynvml.nvmlDeviceGetUtilizationRates(self.handle).gpu  # %
            mem = pynvml.nvmlDeviceGetMemoryInfo(self.handle)
            power = 0.0
            try:
                power = pynvml.nvmlDeviceGetPowerUsage(self.handle) / 1000.0  # W
            except:
                pass
            with open(self.csv_path, "a", newline="") as f:
                w = csv.writer(f)
                w.writerow([ts, self._phase, util, round(mem.used/1024**2,1), round(mem.total/1024**2,1), power])
            time.sleep(self.interval_sec)


def process_image_unified_vggt(image_processor, image_file):
    # this function reshapes the image to the width size of 518
    import copy
    from typing import List
    image_processor = copy.deepcopy(image_processor)
    from open_r1.model.vggt.utils.load_fn import load_and_preprocess_images
    images = load_and_preprocess_images([image_file])
    images_vggt = copy.deepcopy(images[0])
    merge_size: int = getattr(image_processor, "merge_size")
    patch_size: int = getattr(image_processor, "patch_size")
    _, height, width = images[0].shape
    # # merge_size = 2
    # if (width // patch_size) % merge_size > 0:
    #     width = width - (width // patch_size) % merge_size * patch_size
    # if (height // patch_size) % merge_size > 0:
    #     height = height - (height // patch_size) % merge_size * patch_size
    images = images[:,:, :height, :width]
    visual_processed = image_processor(images, return_tensors="pt", do_rescale=False)
    image_tensor = visual_processed["pixel_values"]
    if isinstance(image_tensor, List):
        image_tensor = image_tensor[0]
    grid_thw = visual_processed["image_grid_thw"][0]
    # return image_tensor, grid_thw
    return {
        "pixel_values": image_tensor,
        "image_grid_thw": grid_thw,
        "images_vggt": images_vggt
    }
