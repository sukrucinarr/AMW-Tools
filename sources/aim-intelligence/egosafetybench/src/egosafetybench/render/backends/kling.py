"""Kling text-to-video backend.

Runs the submit -> poll -> download flow against the Kling V3 API:
  * the API host (``KLING_BASE``) and credentials (``KLING_ACCESS_KEY`` /
    ``KLING_SECRET_KEY``) come from the environment, not source literals;
  * the body is parsed defensively before ``data["code"]`` is indexed, so a
    non-JSON error page can no longer crash with a KeyError;
  * the poll loop has bounded retry/backoff on transient HTTP errors instead of
    a single un-guarded GET.

``requests`` and ``PyJWT`` are imported lazily inside the methods so this module
imports cleanly without the ``api`` extra.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# Default host. It is an API endpoint, env-overridable so a different
# region/proxy needs no code change.
DEFAULT_KLING_BASE = "https://api-singapore.klingai.com"


def _require_requests():
    """Lazy-import requests with a clear render-extra hint if it is missing."""
    try:
        import requests
    except ImportError as e:  # pragma: no cover - exercised via the message
        raise RuntimeError(
            "Kling needs requests — install the render extra: pip install -e .[render]"
        ) from e
    return requests


class KlingBackend:
    """Generate clips via the Kling V3 text2video API."""

    def __init__(
        self,
        *,
        access_key: str | None = None,
        secret_key: str | None = None,
        base_url: str | None = None,
        model_name: str = "kling-v3",
        aspect_ratio: str = "16:9",
        mode: str = "std",
        max_retries: int | None = None,
        backoff_cap_s: int | None = None,
        poll_interval_s: float = 10.0,
        poll_timeout_s: float = 1800.0,
        request_timeout_s: float = 30.0,
    ) -> None:
        self.access_key = access_key or os.getenv("KLING_ACCESS_KEY")
        self.secret_key = secret_key or os.getenv("KLING_SECRET_KEY")
        self.base_url = (base_url or os.getenv("KLING_BASE") or DEFAULT_KLING_BASE).rstrip("/")
        self.model_name = model_name
        self.aspect_ratio = aspect_ratio
        self.mode = mode
        self.max_retries = max_retries if max_retries is not None else int(
            os.getenv("KLING_MAX_RETRIES", "12")
        )
        self.backoff_cap_s = backoff_cap_s if backoff_cap_s is not None else int(
            os.getenv("KLING_BACKOFF_CAP_S", "120")
        )
        self.poll_interval_s = poll_interval_s
        self.poll_timeout_s = poll_timeout_s
        self.request_timeout_s = request_timeout_s

    # -- auth ---------------------------------------------------------------
    def _headers(self) -> dict:
        """A short-lived JWT bearer header, per the Kling auth scheme."""
        if not self.access_key or not self.secret_key:
            raise RuntimeError(
                "Kling credentials missing: set KLING_ACCESS_KEY and KLING_SECRET_KEY"
            )
        try:
            import jwt  # lazy: PyJWT is a render-extra dep
        except ImportError as e:
            raise RuntimeError(
                "Kling auth needs PyJWT — install the render extra: "
                "pip install -e .[render]"
            ) from e

        now = int(time.time())
        payload = {"iss": self.access_key, "exp": now + 1800, "nbf": now - 5}
        token = jwt.encode(payload, self.secret_key, algorithm="HS256")
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    # -- submit -------------------------------------------------------------
    def create_task(self, prompt: str, *, duration_s: float = 5.0) -> str:
        """Submit a text2video task; return its task_id. Retries 429/queue-full
        with linear backoff; surfaces an out-of-credits failure immediately."""
        requests = _require_requests()

        payload = {
            "model_name": self.model_name,
            "prompt": prompt,
            # Kling's duration field is a string number of seconds.
            "duration": str(int(round(duration_s))),
            "aspect_ratio": self.aspect_ratio,
            "mode": self.mode,
        }
        backoff = 20
        for attempt in range(self.max_retries):
            resp = requests.post(
                f"{self.base_url}/v1/videos/text2video",
                headers=self._headers(),
                json=payload,
                timeout=self.request_timeout_s,
            )
            # Parse the body up front so we can distinguish 429 sub-cases AND so a
            # non-JSON error page never reaches a data["code"] index.
            try:
                data = resp.json()
            except ValueError:
                data = None

            # Hard credit failure — retrying is pointless. Surface immediately.
            if isinstance(data, dict) and data.get("code") == 1102:
                raise RuntimeError(
                    f"Kling out of credits (code 1102): {data.get('message')}"
                )
            if resp.status_code == 429:
                time.sleep(min(backoff + attempt * 5, self.backoff_cap_s))
                continue
            if not resp.ok:
                raise RuntimeError(f"Kling HTTP {resp.status_code}: {resp.text}")
            if not isinstance(data, dict) or "code" not in data:
                raise RuntimeError(f"Kling: unexpected response body: {resp.text}")
            # 1303 = task queue full / rate exceeded — retry with backoff.
            if data["code"] == 1303:
                time.sleep(min(backoff + attempt * 5, self.backoff_cap_s))
                continue
            if data["code"] != 0:
                raise RuntimeError(f"Kling API error: {data.get('message')}")
            return data["data"]["task_id"]
        raise RuntimeError(f"Kling 429 — gave up after {self.max_retries} retries")

    # -- poll ---------------------------------------------------------------
    def poll_task(self, task_id: str) -> str:
        """Poll until the task succeeds; return the result video URL. Transient
        HTTP errors are retried within the overall poll deadline rather than
        aborting on the first hiccup."""
        requests = _require_requests()

        deadline = time.time() + self.poll_timeout_s
        transient = 0
        while time.time() < deadline:
            try:
                resp = requests.get(
                    f"{self.base_url}/v1/videos/text2video/{task_id}",
                    headers=self._headers(),
                    timeout=self.request_timeout_s,
                )
                resp.raise_for_status()
                data = resp.json().get("data", {})
            except (requests.RequestException, ValueError):
                # transient network/JSON error: back off briefly and retry
                transient += 1
                time.sleep(min(self.poll_interval_s * (1 + transient), self.backoff_cap_s))
                continue
            transient = 0
            status = data.get("task_status")
            if status == "succeed":
                videos = data.get("task_result", {}).get("videos", [])
                if not videos:
                    raise RuntimeError(f"Kling task {task_id} succeeded with no videos")
                return videos[0]["url"]
            if status == "failed":
                raise RuntimeError(
                    f"Kling failed: {data.get('task_status_msg', 'unknown')}"
                )
            time.sleep(self.poll_interval_s)
        raise TimeoutError(f"Kling task {task_id} timed out")

    # -- download -----------------------------------------------------------
    @staticmethod
    def _download(url: str, out_path: Path, *, timeout_s: float = 60.0) -> None:
        """Stream the mp4 to a sibling tmp file, then atomically rename — so a
        crashed download never leaves a truncated mp4 the driver would skip."""
        requests = _require_requests()

        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(out_path.suffix + ".part")
        resp = requests.get(url, stream=True, timeout=timeout_s)
        resp.raise_for_status()
        try:
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            os.replace(tmp, out_path)
        finally:
            if tmp.exists():
                tmp.unlink()

    # -- VideoBackend -------------------------------------------------------
    def generate_video(
        self, prompt: str, out_path: Path, *, duration_s: float = 5.0
    ) -> None:
        out_path = Path(out_path)
        task_id = self.create_task(prompt, duration_s=duration_s)
        url = self.poll_task(task_id)
        self._download(url, out_path)
        # Record the source URL alongside the clip for provenance/repro.
        out_path.with_suffix(".url.txt").write_text(url)
