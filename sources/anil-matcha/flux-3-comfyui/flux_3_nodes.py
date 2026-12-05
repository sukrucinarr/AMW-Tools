"""ComfyUI nodes for the FLUX 3 API through Muapi.

The nodes mirror Muapi's current FLUX 3 contract. FLUX 3 Text-to-Image,
Image-to-Image, and Dev remain coming soon upstream — those nodes are wired
to the API contract but won't return results until Muapi enables them. The
FLUX 3 video API is live now:

* text-to-video / text-to-video-draft accept a prompt, aspect ratio, a
  5-20 second duration, and an optional native-audio toggle (draft skips
  the resolution control and bills a flat rate);
* image-to-video accepts one start frame through ``image_url`` and the same
  video controls;
* start-end-to-video accepts a start and end keyframe and generates the
  transition between them;
* video-extend / video-extend-draft continue an existing clip (``video_url``,
  under 50MB and under 15s) with new prompt-guided motion; and
* video-upscaler raises any video beyond its native resolution via
  ``upscale_factor`` and a ``creativity`` (0=Precise/1=Creative) tier.

Requests are submitted asynchronously, polled through Muapi's standard
prediction endpoint, and returned as ComfyUI IMAGE/STRING outputs. The pack
is intentionally self-contained so it can be installed directly into
``ComfyUI/custom_nodes`` without installing a separate Flux SDK.
"""

import io
import json
import mimetypes
import os
import pathlib
import tempfile
import time
from typing import Any, Dict, Optional

import numpy as np
import requests
import torch
from PIL import Image


BASE_URL = os.getenv(
    "FLUX_3_API_BASE_URL",
    os.getenv("MUAPI_API_BASE_URL", "https://api.muapi.ai/api/v1"),
)
POLL_INTERVAL = float(os.getenv("FLUX_3_POLL_INTERVAL", "5"))
MAX_WAIT = float(os.getenv("FLUX_3_MAX_WAIT", "1800"))

_IMAGE_ASPECT_RATIOS = ["16:9", "9:16", "1:1", "4:3", "3:4", "2:3", "3:2", "21:9"]
_VIDEO_ASPECT_RATIOS = ["21:9", "2:1", "16:9", "4:3", "1:1", "3:4", "9:16"]
_IMAGE_RESOLUTIONS = ["1k", "2k", "4k"]
_VIDEO_RESOLUTIONS = ["720p", "1080p"]


def _input_directory() -> Optional[str]:
    try:
        import folder_paths

        return folder_paths.get_input_directory()
    except Exception:
        return None


def _load_api_key(api_key_input: str = "") -> str:
    """Resolve a key from the node, environment, or Muapi CLI config."""
    if api_key_input and str(api_key_input).strip():
        return str(api_key_input).strip()

    for env_name in ("MUAPI_API_KEY", "FLUX_3_API_KEY"):
        value = os.getenv(env_name, "").strip()
        if value:
            return value

    config_path = os.path.expanduser("~/.muapi/config.json")
    if os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                config = json.load(handle)
            value = config.get("api_key") or config.get("MUAPI_API_KEY") or ""
            if str(value).strip():
                return str(value).strip()
        except (OSError, ValueError, TypeError):
            pass

    raise RuntimeError(
        "No Muapi key found. Paste one into the API Key node, set MUAPI_API_KEY, "
        "or run `muapi auth configure --api-key YOUR_KEY`."
    )


def _api_url(endpoint: str) -> str:
    return f"{BASE_URL.rstrip('/')}/{endpoint.lstrip('/')}"


def _check_response(response: requests.Response) -> None:
    if response.status_code == 401:
        raise RuntimeError("Muapi authentication failed. Check the API key.")
    if response.status_code == 402:
        raise RuntimeError("Muapi rejected the request because the account lacks credits.")
    if response.status_code == 429:
        raise RuntimeError("Muapi rate limit reached. Retry the workflow later.")
    if response.ok:
        return

    try:
        detail = response.json()
    except ValueError:
        detail = response.text[:500]
    raise RuntimeError(f"Muapi HTTP {response.status_code}: {detail}")


def _submit(api_key: str, endpoint: str, payload: Dict[str, Any]) -> str:
    try:
        response = requests.post(
            _api_url(endpoint),
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=120,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not submit the Muapi request: {exc}") from exc

    _check_response(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError("Muapi returned a non-JSON submission response.") from exc

    request_id = data.get("request_id") or data.get("id")
    if not request_id:
        raise RuntimeError(f"Muapi submission did not include request_id: {data}")
    return str(request_id)


def _output_value(value: Any) -> Optional[str]:
    """Find the first HTTP media URL in a nested API response value."""
    if isinstance(value, str):
        value = value.strip()
        if value.lower().startswith(("http://", "https://")):
            return value
        return None
    if isinstance(value, dict):
        preferred_keys = (
            "url",
            "image",
            "image_url",
            "video",
            "video_url",
            "file_url",
            "output",
            "images",
            "outputs",
            "data",
            "result",
            "prediction",
            "media",
            "content",
            "file",
        )
        for key in preferred_keys:
            if key in value:
                found = _output_value(value[key])
                if found:
                    return found
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _output_value(item)
            if found:
                return found
    return None


def _poll(api_key: str, request_id: str, label: str) -> Dict[str, Any]:
    deadline = time.monotonic() + MAX_WAIT
    while time.monotonic() < deadline:
        try:
            response = requests.get(
                _api_url(f"predictions/{request_id}/result"),
                headers={"x-api-key": api_key},
                timeout=60,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Could not poll Muapi request {request_id}: {exc}") from exc

        _check_response(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError("Muapi returned a non-JSON polling response.") from exc

        status = str(data.get("status", "")).strip().lower()
        print(f"[{label}] {status or 'unknown'} — {request_id}")
        if status in {"completed", "complete", "succeeded", "success", "done"}:
            return data
        if status in {"failed", "failure", "error", "cancelled", "canceled"}:
            error = data.get("error") or data.get("message") or data
            raise RuntimeError(f"{label} generation failed: {error}")

        # Some compatible responses omit status when output is already present.
        if _output_value(data):
            return data
        time.sleep(POLL_INTERVAL)

    raise RuntimeError(f"Timed out waiting for {label} request {request_id}.")


def _output_url(result: Dict[str, Any], media_kind: str) -> str:
    preferred = (
        ("image", "image_url", "images")
        if media_kind == "image"
        else ("video", "video_url", "outputs")
    )
    for key in preferred + ("output", "url", "file_url", "outputs", "images"):
        found = _output_value(result.get(key))
        if found:
            return found
    found = _output_value(result)
    if found:
        return found
    raise RuntimeError(f"Muapi result did not contain an output {media_kind} URL: {result}")


def _first_frame(video_url: str):
    """Download a generated video and return its first frame as IMAGE."""
    temp_path = None
    try:
        import cv2

        response = requests.get(video_url, timeout=180, stream=True)
        response.raise_for_status()
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            temp_path = handle.name
            for chunk in response.iter_content(1024 * 32):
                if chunk:
                    handle.write(chunk)

        capture = cv2.VideoCapture(temp_path)
        ok, frame = capture.read()
        capture.release()
        if not ok:
            raise RuntimeError("the downloaded video had no readable first frame")
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        return torch.from_numpy(rgb).unsqueeze(0)
    except Exception as exc:
        print(f"[FLUX 3] Could not decode first frame: {exc}")
        return torch.zeros(1, 64, 64, 3)
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _pil_to_tensor(image: Image.Image):
    rgb = image.convert("RGB")
    array = np.asarray(rgb).astype(np.float32) / 255.0
    return torch.from_numpy(array.copy()).unsqueeze(0)


def _download_image(image_url: str):
    try:
        response = requests.get(image_url, timeout=180)
        response.raise_for_status()
        with Image.open(io.BytesIO(response.content)) as image:
            return _pil_to_tensor(image)
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not download the generated image: {exc}") from exc
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Muapi returned an unreadable image: {exc}") from exc


def _image_bytes(image_tensor: Any) -> io.BytesIO:
    if image_tensor is None:
        raise ValueError("An image input is required.")
    tensor = image_tensor.detach() if hasattr(image_tensor, "detach") else image_tensor
    if getattr(tensor, "dim", lambda: 0)() == 4:
        tensor = tensor[0]
    array = tensor.cpu().numpy() if hasattr(tensor, "cpu") else np.asarray(tensor)
    if array.ndim != 3:
        raise ValueError("Expected a ComfyUI IMAGE tensor with shape [H, W, C].")
    array = array.astype(np.float32)
    if array.size and float(np.max(array)) > 1.0:
        array /= 255.0
    if array.shape[-1] == 1:
        array = np.repeat(array, 3, axis=-1)
    if array.shape[-1] < 3:
        raise ValueError("The image input must have at least one color channel.")
    array = np.clip(array[..., :3], 0.0, 1.0)
    buffer = io.BytesIO()
    Image.fromarray((array * 255.0).round().astype(np.uint8), "RGB").save(
        buffer, format="JPEG", quality=95
    )
    buffer.seek(0)
    return buffer


def _upload_file(api_key: str, filename: str, content: Any, mime: str, kind: str) -> str:
    try:
        response = requests.post(
            _api_url("upload_file"),
            headers={"x-api-key": api_key},
            files={"file": (filename, content, mime)},
            timeout=600,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not upload {kind} to Muapi: {exc}") from exc
    _check_response(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError(f"Muapi returned a non-JSON {kind} upload response.") from exc
    url = _output_value(data)
    if not url:
        raise RuntimeError(f"Muapi {kind} upload did not return a URL: {data}")
    return url


def _upload_image(api_key: str, image_tensor: Any) -> str:
    return _upload_file(api_key, "image.jpg", _image_bytes(image_tensor), "image/jpeg", "image")


def _resolve_image_ref(api_key: str, reference: Any) -> Optional[str]:
    """Resolve a URL or local ComfyUI/input path to a remote image URL."""
    if not reference or not str(reference).strip():
        return None
    reference = str(reference).strip().strip('"').strip("'")
    if reference.lower().startswith(("http://", "https://")):
        return reference

    path = pathlib.Path(os.path.expanduser(reference))
    if not path.is_file():
        input_dir = _input_directory()
        if input_dir:
            candidate = pathlib.Path(input_dir) / reference
            if candidate.is_file():
                path = candidate
    if not path.is_file():
        raise RuntimeError(
            f"Image reference not found: {reference!r}. Use an http(s) URL, an absolute "
            "path, or a file in ComfyUI/input."
        )

    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    try:
        with path.open("rb") as handle:
            return _upload_file(api_key, path.name, handle, mime, "image")
    except OSError as exc:
        raise RuntimeError(f"Could not read image reference {path}: {exc}") from exc


def _resolve_video_ref(api_key: str, reference: Any) -> Optional[str]:
    """Resolve a URL or local ComfyUI/input path to a remote video URL."""
    if not reference or not str(reference).strip():
        return None
    reference = str(reference).strip().strip('"').strip("'")
    if reference.lower().startswith(("http://", "https://")):
        return reference

    path = pathlib.Path(os.path.expanduser(reference))
    if not path.is_file():
        input_dir = _input_directory()
        if input_dir:
            candidate = pathlib.Path(input_dir) / reference
            if candidate.is_file():
                path = candidate
    if not path.is_file():
        raise RuntimeError(
            f"Video reference not found: {reference!r}. Use an http(s) URL, an absolute "
            "path, or a file in ComfyUI/input."
        )

    mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
    try:
        with path.open("rb") as handle:
            return _upload_file(api_key, path.name, handle, mime, "video")
    except OSError as exc:
        raise RuntimeError(f"Could not read video reference {path}: {exc}") from exc


def _image_generation_inputs():
    return {
        "prompt": (
            "STRING",
            {
                "multiline": True,
                "default": "A cinematic portrait with detailed lighting and natural composition",
            },
        ),
        "aspect_ratio": (_IMAGE_ASPECT_RATIOS, {"default": "1:1"}),
        "resolution": (_IMAGE_RESOLUTIONS, {"default": "2k"}),
    }


def _video_generation_inputs(include_resolution: bool = True):
    inputs = {
        "prompt": (
            "STRING",
            {
                "multiline": True,
                "default": "A cinematic tracking shot with natural motion and detailed lighting",
            },
        ),
        "aspect_ratio": (_VIDEO_ASPECT_RATIOS, {"default": "9:16"}),
    }
    if include_resolution:
        inputs["resolution"] = (_VIDEO_RESOLUTIONS, {"default": "720p"})
    inputs["duration"] = ("INT", {"default": 5, "min": 5, "max": 20, "step": 1})
    inputs["generate_audio"] = (
        "BOOLEAN",
        {
            "default": True,
            "label_on": "native audio on",
            "label_off": "native audio off",
        },
    )
    return inputs


def _reference_image_inputs(max_images: int):
    optional = {
        "api_key": (
            "STRING",
            {
                "multiline": False,
                "default": "",
                "tooltip": "Optional when MUAPI_API_KEY or the Muapi CLI config is set.",
            },
        )
    }
    for index in range(1, max_images + 1):
        optional[f"image_{index}"] = ("IMAGE",)
        optional[f"image_url_{index}"] = (
            "STRING",
            {
                "multiline": False,
                "default": "",
                "tooltip": "Remote URL or local path; used when the IMAGE slot is empty.",
            },
        )
    return optional


def _collect_reference_images(api_key: str, kwargs: Dict[str, Any], max_images: int):
    images = []
    for index in range(1, max_images + 1):
        image = kwargs.get(f"image_{index}")
        if image is not None:
            print(f"[FLUX 3] Uploading reference image {index}...")
            images.append(_upload_image(api_key, image))
        else:
            image_url = _resolve_image_ref(api_key, kwargs.get(f"image_url_{index}", ""))
            if image_url:
                images.append(image_url)
    return images


class _Flux3GenerationNode:
    endpoint = ""
    label = "FLUX 3"
    media_kind = "image"

    def _complete(self, api_key: str, payload: Dict[str, Any]):
        print(f"[{self.label}] Submitting to {self.endpoint}...")
        request_id = _submit(api_key, self.endpoint, payload)
        result = _poll(api_key, request_id, self.label)
        media_url = _output_url(result, self.media_kind)
        print(f"[{self.label}] Done — request_id={request_id}")
        if self.media_kind == "image":
            return _download_image(media_url), media_url, request_id
        return media_url, _first_frame(media_url), request_id


class Flux3ApiKey:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "api_key": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Muapi key. Get one at muapi.ai → Dashboard → API Keys.",
                    },
                )
            }
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("api_key",)
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, api_key):
        return (_load_api_key(api_key),)


class _Flux3TextToImage(_Flux3GenerationNode):
    media_kind = "image"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _image_generation_inputs(),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "image_url", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, prompt, aspect_ratio, resolution, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
        }
        return self._complete(_load_api_key(api_key), payload)


class Flux3TextToImage(_Flux3TextToImage):
    endpoint = "flux-3-text-to-image"
    label = "FLUX 3 T2I"


class Flux3Dev(_Flux3TextToImage):
    endpoint = "flux-3-dev"
    label = "FLUX 3 Dev"


class Flux3ImageToImage(_Flux3GenerationNode):
    endpoint = "flux-3-image-to-image"
    label = "FLUX 3 I2I"
    media_kind = "image"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _image_generation_inputs(),
            "optional": _reference_image_inputs(max_images=4),
        }

    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "image_url", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, prompt, aspect_ratio, resolution, api_key="", **kwargs):
        key = _load_api_key(api_key)
        images_list = _collect_reference_images(key, kwargs, max_images=4)
        if not images_list:
            raise ValueError(
                "Connect at least one IMAGE or provide an image_url on the FLUX 3 "
                "Image-to-Image node."
            )
        payload = {
            "prompt": prompt.strip(),
            "images_list": images_list,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
        }
        return self._complete(key, payload)


class Flux3TextToVideo(_Flux3GenerationNode):
    endpoint = "flux-3-text-to-video"
    label = "FLUX 3 T2V"
    media_kind = "video"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _video_generation_inputs(),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, prompt, aspect_ratio, resolution, duration, generate_audio, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": int(duration),
            "generate_audio": bool(generate_audio),
        }
        return self._complete(_load_api_key(api_key), payload)


class Flux3ImageToVideo(_Flux3GenerationNode):
    endpoint = "flux-3-image-to-video"
    label = "FLUX 3 I2V"
    media_kind = "video"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _video_generation_inputs(),
            "optional": {
                "api_key": ("STRING", {"multiline": False, "default": ""}),
                "image": ("IMAGE",),
                "image_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Remote URL or local path; used when IMAGE is not connected.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(
        self,
        prompt,
        aspect_ratio,
        resolution,
        duration,
        generate_audio,
        api_key="",
        image=None,
        image_url="",
    ):
        key = _load_api_key(api_key)
        if image is not None:
            source_url = _upload_image(key, image)
        else:
            source_url = _resolve_image_ref(key, image_url)
        if not source_url:
            raise ValueError(
                "Connect an IMAGE or provide image_url to the FLUX 3 Image-to-Video node."
            )

        payload = {
            "prompt": prompt.strip(),
            "image_url": source_url,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": int(duration),
            "generate_audio": bool(generate_audio),
        }
        return self._complete(key, payload)


class Flux3TextToVideoDraft(_Flux3GenerationNode):
    endpoint = "flux-3-text-to-video-draft"
    label = "FLUX 3 T2V Draft"
    media_kind = "video"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _video_generation_inputs(include_resolution=False),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, prompt, aspect_ratio, duration, generate_audio, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "duration": int(duration),
            "generate_audio": bool(generate_audio),
        }
        return self._complete(_load_api_key(api_key), payload)


class Flux3StartEndToVideo(_Flux3GenerationNode):
    endpoint = "flux-3-start-end-to-video"
    label = "FLUX 3 Start-End-to-Video"
    media_kind = "video"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _video_generation_inputs(),
            "optional": {
                "api_key": ("STRING", {"multiline": False, "default": ""}),
                "start_image": ("IMAGE",),
                "start_image_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Remote URL or local path; used when start_image is not connected.",
                    },
                ),
                "end_image": ("IMAGE",),
                "end_image_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Remote URL or local path; used when end_image is not connected.",
                    },
                ),
            },
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(
        self,
        prompt,
        aspect_ratio,
        resolution,
        duration,
        generate_audio,
        api_key="",
        start_image=None,
        start_image_url="",
        end_image=None,
        end_image_url="",
    ):
        key = _load_api_key(api_key)
        if start_image is not None:
            start_url = _upload_image(key, start_image)
        else:
            start_url = _resolve_image_ref(key, start_image_url)
        if end_image is not None:
            end_url = _upload_image(key, end_image)
        else:
            end_url = _resolve_image_ref(key, end_image_url)
        if not start_url or not end_url:
            raise ValueError(
                "Connect a start_image and an end_image (or their URL fields) on the "
                "FLUX 3 Start-End-to-Video node."
            )

        payload = {
            "prompt": prompt.strip(),
            "image_url": start_url,
            "end_image_url": end_url,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": int(duration),
            "generate_audio": bool(generate_audio),
        }
        return self._complete(key, payload)


class _Flux3VideoExtendNode(_Flux3GenerationNode):
    media_kind = "video"
    include_resolution = True

    @classmethod
    def INPUT_TYPES(cls):
        required = _video_generation_inputs(include_resolution=cls.include_resolution)
        required["video_url"] = (
            "STRING",
            {
                "multiline": False,
                "default": "",
                "tooltip": "Remote URL or local path to the source clip (under 50MB, under 15s).",
            },
        )
        return {
            "required": required,
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, prompt, aspect_ratio, video_url, duration, generate_audio, api_key="", resolution=None):
        key = _load_api_key(api_key)
        source_url = _resolve_video_ref(key, video_url)
        if not source_url:
            raise ValueError(f"Provide a source video_url on the {self.label} node.")

        payload = {
            "prompt": prompt.strip(),
            "video_url": source_url,
            "aspect_ratio": aspect_ratio,
            "duration": int(duration),
            "generate_audio": bool(generate_audio),
        }
        if resolution is not None:
            payload["resolution"] = resolution
        return self._complete(key, payload)


class Flux3VideoExtend(_Flux3VideoExtendNode):
    endpoint = "flux-3-video-extend"
    label = "FLUX 3 Video Extend"
    include_resolution = True


class Flux3VideoExtendDraft(_Flux3VideoExtendNode):
    endpoint = "flux-3-video-extend-draft"
    label = "FLUX 3 Video Extend Draft"
    include_resolution = False


class Flux3VideoUpscaler(_Flux3GenerationNode):
    endpoint = "flux-3-video-upscaler"
    label = "FLUX 3 Video Upscaler"
    media_kind = "video"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video_url": (
                    "STRING",
                    {
                        "multiline": False,
                        "default": "",
                        "tooltip": "Remote URL or local path to the source video.",
                    },
                ),
                "upscale_factor": ("FLOAT", {"default": 2.0, "min": 1.0, "max": 4.0, "step": 0.5}),
                "creativity": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 1,
                        "step": 1,
                        "tooltip": "0 = Precise ($1.43/run), 1 = Creative ($2.00/run).",
                    },
                ),
            },
            "optional": {
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "Optional enhancement direction, detail style, or visual refinement.",
                    },
                ),
                "api_key": ("STRING", {"multiline": False, "default": ""}),
            },
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🌀 FLUX 3"

    def run(self, video_url, upscale_factor, creativity, prompt="", api_key=""):
        key = _load_api_key(api_key)
        source_url = _resolve_video_ref(key, video_url)
        if not source_url:
            raise ValueError("Provide a source video_url on the FLUX 3 Video Upscaler node.")

        payload = {
            "video_url": source_url,
            "upscale_factor": float(upscale_factor),
            "creativity": int(creativity),
        }
        if prompt and prompt.strip():
            payload["prompt"] = prompt.strip()
        return self._complete(key, payload)


NODE_CLASS_MAPPINGS = {
    "Flux3ApiKey": Flux3ApiKey,
    "Flux3TextToImage": Flux3TextToImage,
    "Flux3Dev": Flux3Dev,
    "Flux3ImageToImage": Flux3ImageToImage,
    "Flux3TextToVideo": Flux3TextToVideo,
    "Flux3TextToVideoDraft": Flux3TextToVideoDraft,
    "Flux3ImageToVideo": Flux3ImageToVideo,
    "Flux3StartEndToVideo": Flux3StartEndToVideo,
    "Flux3VideoExtend": Flux3VideoExtend,
    "Flux3VideoExtendDraft": Flux3VideoExtendDraft,
    "Flux3VideoUpscaler": Flux3VideoUpscaler,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "Flux3ApiKey": "🔑 FLUX 3 API Key",
    "Flux3TextToImage": "🖼️ FLUX 3 Text-to-Image",
    "Flux3Dev": "⚡ FLUX 3 Dev",
    "Flux3ImageToImage": "🖌️ FLUX 3 Image-to-Image",
    "Flux3TextToVideo": "🎬 FLUX 3 Text-to-Video",
    "Flux3TextToVideoDraft": "🎬 FLUX 3 Text-to-Video Draft",
    "Flux3ImageToVideo": "🎬 FLUX 3 Image-to-Video",
    "Flux3StartEndToVideo": "🎬 FLUX 3 Start-End-to-Video",
    "Flux3VideoExtend": "➡️ FLUX 3 Video Extend",
    "Flux3VideoExtendDraft": "➡️ FLUX 3 Video Extend Draft",
    "Flux3VideoUpscaler": "🔎 FLUX 3 Video Upscaler",
}
