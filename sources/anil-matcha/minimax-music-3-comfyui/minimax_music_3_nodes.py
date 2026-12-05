"""
MuAPI MiniMax Music 3.0 ComfyUI Nodes
=======================================
Focused nodes for MiniMax Music 3.0 text-to-music generation via muapi.ai.

  MiniMaxMusic3ApiKey     — stores one MuAPI API key for the workflow
  MiniMaxMusic3Generate   — POST /api/v1/minimax-music-3.0

Auth:     x-api-key header
Polling:  GET /api/v1/predictions/{request_id}/result

MiniMax Music 3.0 is a text-to-music model: it takes a style prompt plus a
formatted lyrics block and returns one fully mixed song (or its instrumental
twin) as a hosted MP3 URL. There is no audio input — every generation starts
from text.
"""

import os
import time

import requests

BASE_URL = os.getenv(
    "MINIMAX_MUSIC_3_API_BASE_URL",
    os.getenv("MUAPI_API_BASE_URL", "https://api.muapi.ai/api/v1"),
)
POLL_INTERVAL = float(os.getenv("MINIMAX_MUSIC_3_POLL_INTERVAL", "5"))
MAX_WAIT = float(os.getenv("MINIMAX_MUSIC_3_MAX_WAIT", "300"))

BITRATES = [256000, 128000, 64000, 32000, 60000]
SAMPLE_RATES = [44100, 32000, 24000, 16000]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load_api_key(api_key_input):
    """Return api_key_input if set, otherwise fall back to ~/.muapi/config.json."""
    if api_key_input and api_key_input.strip():
        return api_key_input.strip()
    config_path = os.path.expanduser("~/.muapi/config.json")
    if os.path.isfile(config_path):
        try:
            import json as _json
            with open(config_path) as f:
                key = _json.load(f).get("api_key", "")
            if key:
                return key
        except Exception:
            pass
    env_key = os.getenv("MUAPI_API_KEY")
    if env_key:
        return env_key
    raise RuntimeError(
        "No API key found. Either paste your key into the api_key field, "
        "set MUAPI_API_KEY, or run `muapi auth configure --api-key YOUR_KEY`."
    )


def _submit(api_key, payload):
    resp = requests.post(
        f"{BASE_URL}/minimax-music-3.0",
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        json=payload,
        timeout=60,
    )
    _check(resp)
    rid = resp.json().get("request_id")
    if not rid:
        raise RuntimeError(f"No request_id: {resp.json()}")
    return rid


def _poll(api_key, request_id):
    deadline = time.time() + MAX_WAIT
    while time.time() < deadline:
        resp = requests.get(
            f"{BASE_URL}/predictions/{request_id}/result",
            headers={"x-api-key": api_key},
            timeout=30,
        )
        _check(resp)
        data = resp.json()
        status = data.get("status")
        print(f"[MiniMax Music 3.0] {status}  {request_id}")
        if status in ("completed", "success"):
            return data
        if status in ("failed", "cancelled"):
            raise RuntimeError(f"Failed: {data.get('error', 'unknown')}")
        time.sleep(POLL_INTERVAL)
    raise RuntimeError(f"Timeout: {request_id}")


def _audio_url(result):
    output = result.get("output")
    if isinstance(output, dict) and output.get("audio"):
        return str(output["audio"])
    if isinstance(output, str):
        return output
    if result.get("audio"):
        return str(result["audio"])
    return ""


def _check(resp):
    if resp.status_code == 401:
        raise RuntimeError("Auth failed — check API key.")
    if resp.status_code == 402:
        raise RuntimeError("Insufficient credits — top up at muapi.ai")
    if resp.status_code == 429:
        raise RuntimeError("Rate limited — retry later.")
    if not resp.ok:
        print(f"[MiniMax Music 3.0] API ERROR {resp.status_code}: {resp.text[:500]}")
        try:
            err = resp.json()
            raise RuntimeError(f"API {resp.status_code}: {err}")
        except Exception:
            raise RuntimeError(f"API {resp.status_code}: {resp.text[:300]}")


# ── Nodes ──────────────────────────────────────────────────────────────────────

class MiniMaxMusic3ApiKey:
    """
    Store your MuAPI API key once and wire it to the generation node.
    Leave the node's api_key field empty and it auto-reads from this node,
    from MUAPI_API_KEY, or from ~/.muapi/config.json.
    """
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "api_key": ("STRING", {"multiline": False, "default": "",
                "tooltip": "Your muapi.ai API key. Get one at muapi.ai -> Dashboard -> API Keys"}),
        }}
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("api_key",)
    FUNCTION = "run"
    CATEGORY = "🎵 MiniMax Music 3.0"

    def run(self, api_key):
        return (_load_api_key(api_key),)


class MiniMaxMusic3Generate:
    """
    MiniMax Music 3.0 — Text to Music
    -----------------------------------
    Generate a fully arranged, mixed song from a style prompt and lyrics.

    `lyrics` formatting:
      - single newline  -> new line within a section
      - double newline  -> pause / section break
      - "##"            -> marks a point where instrumental accompaniment
                           should be layered in (e.g. right before a chorus)

    Set is_instrumental=True to render the same arrangement without vocals.
    """
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "prompt": ("STRING", {"multiline": True,
                "default": "an upbeat synth-pop anthem with driving drums and a soaring chorus"}),
            "lyrics": ("STRING", {"multiline": True,
                "default": "[Verse]\nWalking through the city lights\n\n##\n[Chorus]\nWe are shining, we are free"}),
            "is_instrumental": ("BOOLEAN", {"default": False}),
            "bitrate": (BITRATES, {"default": 256000}),
            "sample_rate": (SAMPLE_RATES, {"default": 44100}),
        }, "optional": {
            "api_key": ("STRING", {"multiline": False, "default": ""}),
        }}
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("audio_url", "request_id")
    FUNCTION = "run"
    CATEGORY = "🎵 MiniMax Music 3.0"

    def run(self, prompt, lyrics, is_instrumental, bitrate, sample_rate, api_key=""):
        api_key = _load_api_key(api_key)
        if not (10 <= len(lyrics) <= 3000):
            raise ValueError("lyrics must be 10-3000 characters")

        payload = {
            "prompt": prompt,
            "lyrics": lyrics,
            "is_instrumental": is_instrumental,
            "bitrate": int(bitrate),
            "sample_rate": int(sample_rate),
        }

        print(f"[MiniMax Music 3.0] Submitting (instrumental={is_instrumental})...")
        rid = _submit(api_key, payload)
        result = _poll(api_key, rid)
        url = _audio_url(result)
        print(f"[MiniMax Music 3.0] Done -> {url}")
        return (url, rid)


NODE_CLASS_MAPPINGS = {
    "MiniMaxMusic3ApiKey":   MiniMaxMusic3ApiKey,
    "MiniMaxMusic3Generate": MiniMaxMusic3Generate,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "MiniMaxMusic3ApiKey":   "🔑 MiniMax Music 3.0 API Key",
    "MiniMaxMusic3Generate": "🎵 MiniMax Music 3.0 Generate",
}
