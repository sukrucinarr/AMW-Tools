"""ComfyUI nodes for MiniMax H3 video generation through Muapi.

The nodes mirror the current MiniMax H3 API contract:

* text-to-video with aspect ratio, 2K resolution, and 5–15 second duration;
* image-to-video with one uploaded or remote source image; and
* reference-to-video with image, video, and optional audio references.

Every generation node submits a task, polls the standard Muapi prediction
endpoint, and returns the generated video URL, a decoded first frame, and the
request ID.  The implementation is intentionally self-contained so the pack
can be installed into ComfyUI without installing the MiniMax H3 SDK.
"""

import io
import json
import mimetypes
import os
import pathlib
import tempfile
import time
from typing import Any, Dict, Iterable, Optional

import numpy as np
import requests
import torch
from PIL import Image


BASE_URL = os.getenv(
    "MINIMAX_H3_API_BASE_URL",
    os.getenv("MUAPI_API_BASE_URL", "https://api.muapi.ai/api/v1"),
)
POLL_INTERVAL = float(os.getenv("MINIMAX_H3_POLL_INTERVAL", "5"))
MAX_WAIT = float(os.getenv("MINIMAX_H3_MAX_WAIT", "1800"))

_NONE_CHOICE = "(none)"
_ASPECT_RATIOS = ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
_RESOLUTIONS = ["2k"]
_DURATIONS = list(range(5, 16))
_VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v")
_AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus")


def _input_directory() -> Optional[str]:
    try:
        import folder_paths

        return folder_paths.get_input_directory()
    except Exception:
        return None


def _list_input_files(extensions: Iterable[str]):
    """Return ComfyUI input files suitable for a dropdown widget."""
    input_dir = _input_directory()
    if not input_dir or not os.path.isdir(input_dir):
        return [_NONE_CHOICE]
    try:
        names = [
            name
            for name in os.listdir(input_dir)
            if os.path.isfile(os.path.join(input_dir, name))
            and name.lower().endswith(tuple(extensions))
        ]
    except OSError:
        return [_NONE_CHOICE]
    return [_NONE_CHOICE] + sorted(names)


def _load_api_key(api_key_input: str = "") -> str:
    """Resolve a key from the node, environment, or Muapi CLI config."""
    if api_key_input and str(api_key_input).strip():
        return str(api_key_input).strip()

    for env_name in ("MUAPI_API_KEY", "MINIMAX_H3_API_KEY"):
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


def _poll(api_key: str, request_id: str) -> Dict[str, Any]:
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
        print(f"[MiniMax H3] {status or 'unknown'} — {request_id}")
        if status in {"completed", "complete", "succeeded", "success", "done"}:
            return data
        if status in {"failed", "failure", "error", "cancelled", "canceled"}:
            error = data.get("error") or data.get("message") or data
            raise RuntimeError(f"MiniMax H3 generation failed: {error}")

        # Some Muapi-compatible responses omit status when the output is
        # already present. Accept that shape without weakening failure checks.
        if any(_output_value(data.get(key)) for key in ("video", "video_url", "outputs", "output")):
            return data
        time.sleep(POLL_INTERVAL)

    raise RuntimeError(f"Timed out waiting for MiniMax H3 request {request_id}.")


def _output_value(value: Any) -> Optional[str]:
    """Find the first HTTP media URL in a nested API response value."""
    if isinstance(value, str):
        value = value.strip()
        if value.lower().startswith(("http://", "https://")):
            return value
        return None
    if isinstance(value, dict):
        for key in ("url", "video", "video_url", "image_url", "file_url", "output"):
            found = _output_value(value.get(key))
            if found:
                return found
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _output_value(item)
            if found:
                return found
    return None


def _output_url(result: Dict[str, Any]) -> str:
    for key in ("video", "video_url", "outputs", "output", "url", "file_url"):
        found = _output_value(result.get(key))
        if found:
            return found
    raise RuntimeError(f"Muapi result did not contain a video URL: {result}")


def _first_frame(video_url: str):
    """Download the generated video and return its first frame as IMAGE."""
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
        print(f"[MiniMax H3] Could not decode first frame: {exc}")
        return torch.zeros(1, 64, 64, 3)
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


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


def _resolve_media_ref(api_key: str, reference: Any, kind: str) -> Optional[str]:
    """Resolve a URL or local ComfyUI/input path to a remote URL."""
    if not reference or not str(reference).strip() or str(reference).strip() == _NONE_CHOICE:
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
            f"{kind.title()} reference not found: {reference!r}. Use an http(s) URL, "
            "an absolute path, or a file in ComfyUI/input."
        )

    mime = mimetypes.guess_type(path.name)[0]
    if not mime:
        mime = {"image": "image/jpeg", "video": "video/mp4", "audio": "audio/mpeg"}.get(
            kind, "application/octet-stream"
        )
    try:
        with path.open("rb") as handle:
            return _upload_file(api_key, path.name, handle, mime, kind)
    except OSError as exc:
        raise RuntimeError(f"Could not read {kind} reference {path}: {exc}") from exc


def _generation_inputs(include_aspect_ratio: bool):
    required = {
        "prompt": (
            "STRING",
            {
                "multiline": True,
                "default": "A cinematic tracking shot with natural motion and detailed lighting",
            },
        )
    }
    if include_aspect_ratio:
        required["aspect_ratio"] = (_ASPECT_RATIOS, {"default": "16:9"})
    required.update(
        {
            "resolution": (_RESOLUTIONS, {"default": "2k"}),
            "duration": (_DURATIONS, {"default": 5}),
        }
    )
    return required


def _reference_inputs():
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
    for index in range(1, 6):
        optional[f"image_{index}"] = ("IMAGE",)
        optional[f"image_url_{index}"] = (
            "STRING",
            {"multiline": False, "default": "", "tooltip": "Remote URL or local path; used when the IMAGE slot is empty."},
        )
    video_choices = _list_input_files(_VIDEO_EXTS)
    audio_choices = _list_input_files(_AUDIO_EXTS)
    for index in range(1, 4):
        optional[f"video_file_{index}"] = (video_choices, {"default": _NONE_CHOICE})
        optional[f"video_url_{index}"] = (
            "STRING",
            {"multiline": False, "default": "", "tooltip": "Remote URL or local path; overrides the file dropdown."},
        )
    for index in range(1, 3):
        optional[f"audio_file_{index}"] = (audio_choices, {"default": _NONE_CHOICE})
        optional[f"audio_url_{index}"] = (
            "STRING",
            {"multiline": False, "default": "", "tooltip": "Remote URL or local path; overrides the file dropdown."},
        )
    return optional


class _MiniMaxH3GenerationNode:
    def _complete(self, api_key: str, endpoint: str, payload: Dict[str, Any], label: str):
        print(f"[{label}] Submitting to {endpoint}...")
        request_id = _submit(api_key, endpoint, payload)
        result = _poll(api_key, request_id)
        video_url = _output_url(result)
        print(f"[{label}] Done — request_id={request_id}")
        return video_url, _first_frame(video_url), request_id


class MiniMaxH3ApiKey:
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
    CATEGORY = "🎬 MiniMax H3"

    def run(self, api_key):
        return (_load_api_key(api_key),)


class MiniMaxH3TextToVideo(_MiniMaxH3GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(include_aspect_ratio=True),
            "optional": {"api_key": ("STRING", {"multiline": False, "default": ""})},
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 MiniMax H3"

    def run(self, prompt, aspect_ratio, resolution, duration, api_key=""):
        payload = {
            "prompt": prompt.strip(),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": int(duration),
        }
        return self._complete(
            _load_api_key(api_key),
            "minimax-h3-text-to-video",
            payload,
            "MiniMax H3 T2V",
        )


class MiniMaxH3ImageToVideo(_MiniMaxH3GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(include_aspect_ratio=False),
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
    CATEGORY = "🎬 MiniMax H3"

    def run(self, prompt, resolution, duration, api_key="", image=None, image_url=""):
        key = _load_api_key(api_key)
        if image is not None:
            source_url = _upload_image(key, image)
        else:
            source_url = _resolve_media_ref(key, image_url, "image")
        if not source_url:
            raise ValueError(
                "Connect an IMAGE or provide image_url to the MiniMax H3 Image-to-Video node."
            )

        payload = {
            "prompt": prompt.strip(),
            "image_url": source_url,
            "resolution": resolution,
            "duration": int(duration),
        }
        return self._complete(
            key,
            "minimax-h3-image-to-video",
            payload,
            "MiniMax H3 I2V",
        )


class MiniMaxH3ReferenceToVideo(_MiniMaxH3GenerationNode):
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": _generation_inputs(include_aspect_ratio=True),
            "optional": _reference_inputs(),
        }

    RETURN_TYPES = ("STRING", "IMAGE", "STRING")
    RETURN_NAMES = ("video_url", "first_frame", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎬 MiniMax H3"

    def run(self, prompt, aspect_ratio, resolution, duration, api_key="", **kwargs):
        key = _load_api_key(api_key)
        reference_images = []
        for index in range(1, 6):
            image = kwargs.get(f"image_{index}")
            if image is not None:
                print(f"[MiniMax H3 R2V] Uploading reference image {index}...")
                reference_images.append(_upload_image(key, image))
            else:
                image_url = _resolve_media_ref(
                    key, kwargs.get(f"image_url_{index}", ""), "image"
                )
                if image_url:
                    reference_images.append(image_url)

        reference_videos = []
        for index in range(1, 4):
            url_override = kwargs.get(f"video_url_{index}", "")
            selected_file = kwargs.get(f"video_file_{index}") or _NONE_CHOICE
            reference = url_override if str(url_override).strip() else selected_file
            resolved = _resolve_media_ref(key, reference, "video")
            if resolved:
                reference_videos.append(resolved)

        reference_audios = []
        for index in range(1, 3):
            url_override = kwargs.get(f"audio_url_{index}", "")
            selected_file = kwargs.get(f"audio_file_{index}") or _NONE_CHOICE
            reference = url_override if str(url_override).strip() else selected_file
            resolved = _resolve_media_ref(key, reference, "audio")
            if resolved:
                reference_audios.append(resolved)

        if not reference_images and not reference_videos:
            raise ValueError(
                "Connect at least one reference IMAGE or provide at least one reference video."
            )

        payload = {
            "prompt": prompt.strip(),
            "reference_images": reference_images,
            "reference_videos": reference_videos,
            "reference_audios": reference_audios,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "duration": int(duration),
        }
        print(
            "[MiniMax H3 R2V] Submitting "
            f"({len(reference_images)} image(s), {len(reference_videos)} video(s), "
            f"{len(reference_audios)} audio(s))..."
        )
        return self._complete(
            key,
            "minimax-h3-reference-to-video",
            payload,
            "MiniMax H3 R2V",
        )


NODE_CLASS_MAPPINGS = {
    "MiniMaxH3ApiKey": MiniMaxH3ApiKey,
    "MiniMaxH3TextToVideo": MiniMaxH3TextToVideo,
    "MiniMaxH3ImageToVideo": MiniMaxH3ImageToVideo,
    "MiniMaxH3ReferenceToVideo": MiniMaxH3ReferenceToVideo,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "MiniMaxH3ApiKey": "🔑 MiniMax H3 API Key",
    "MiniMaxH3TextToVideo": "🎬 MiniMax H3 Text-to-Video",
    "MiniMaxH3ImageToVideo": "🎬 MiniMax H3 Image-to-Video",
    "MiniMaxH3ReferenceToVideo": "🎬 MiniMax H3 Reference-to-Video",
}
