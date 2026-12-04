"""Veo (Google Vertex AI) text-to-video backend.

Same one-method interface as Kling. The GCP ``project`` and ``location`` come
from the environment / constructor — never source literals. Bounded retry/backoff
wraps the submit+poll, and output is written via a tmp file so a failed run
leaves no partial mp4.

``google-genai`` (and, for the GCS-URI fallback, ``google-cloud-storage``) are
imported lazily so this module imports without the ``api`` extra.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# Veo 3.1 valid durations are 4/6/8s; we snap the requested duration to the
# nearest valid value (5s -> 6s).
_VALID_DURATIONS = (4, 6, 8)


def _snap_duration(duration_s: float) -> int:
    # Tie-break toward the LONGER valid duration (5s -> 6s, matching the legacy
    # default) by subtracting a hair of the value as a secondary sort key.
    return min(_VALID_DURATIONS, key=lambda d: (abs(d - duration_s), -d))


class VeoBackend:
    """Generate clips via Google Vertex AI Veo."""

    def __init__(
        self,
        *,
        project: str | None = None,
        location: str | None = None,
        model: str = "veo-3.1-generate-001",
        aspect_ratio: str = "16:9",
        resolution: str = "1080p",
        person_generation: str = "allow_adult",
        max_retries: int | None = None,
        backoff_base_s: float = 5.0,
        backoff_cap_s: float = 120.0,
        poll_interval_s: float = 15.0,
    ) -> None:
        self.project = project or os.getenv("VEO_PROJECT_ID") or os.getenv("GCP_PROJECT_ID")
        self.location = location or os.getenv("VEO_LOCATION") or os.getenv("GCP_LOCATION") or "us-central1"
        self.model = model
        self.aspect_ratio = aspect_ratio
        self.resolution = resolution
        self.person_generation = person_generation
        self.max_retries = max_retries if max_retries is not None else int(
            os.getenv("VEO_MAX_RETRIES", "4")
        )
        self.backoff_base_s = backoff_base_s
        self.backoff_cap_s = backoff_cap_s
        self.poll_interval_s = poll_interval_s
        self._client = None

    def _get_client(self):
        """Lazily build the Vertex AI genai client (cached)."""
        if self._client is None:
            if not self.project:
                raise RuntimeError(
                    "Veo project missing: set VEO_PROJECT_ID (or pass project=...)"
                )
            from google import genai  # lazy: api-extra dep

            self._client = genai.Client(
                vertexai=True, project=self.project, location=self.location
            )
        return self._client

    def _submit_and_poll(self, prompt: str, duration: int):
        """One submit + poll-to-done cycle; returns the completed operation."""
        from google.genai.types import GenerateVideosConfig  # lazy

        client = self._get_client()
        operation = client.models.generate_videos(
            model=self.model,
            prompt=prompt,
            config=GenerateVideosConfig(
                aspect_ratio=self.aspect_ratio,
                duration_seconds=duration,
                number_of_videos=1,
                resolution=self.resolution,
                person_generation=self.person_generation,
            ),
        )
        while not operation.done:
            time.sleep(self.poll_interval_s)
            operation = client.operations.get(operation)
        return operation

    def _write_operation(self, operation, out_path: Path) -> None:
        """Persist the generated clip from the completed operation."""
        if not operation.response or not operation.result.generated_videos:
            raise RuntimeError(f"Veo returned no video: {operation.error}")
        video = operation.result.generated_videos[0]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(out_path.suffix + ".part")

        try:
            # Preferred path: inline bytes in the response.
            if getattr(video.video, "video_bytes", None):
                tmp.write_bytes(video.video.video_bytes)
                os.replace(tmp, out_path)
                return
            # Fallback: the clip lives in a GCS bucket; pull it down.
            uri = getattr(video.video, "uri", None)
            if uri:
                try:
                    from google.cloud import storage as gcs  # lazy
                except ImportError as e:
                    raise RuntimeError(
                        "Veo's GCS-URI fallback needs google-cloud-storage — "
                        "install the render extra: pip install -e .[render]"
                    ) from e

                blob_path = uri.replace("gs://", "")
                bucket_name = blob_path.split("/")[0]
                blob_name = "/".join(blob_path.split("/")[1:])
                gcs_client = gcs.Client(project=self.project)
                bucket = gcs_client.bucket(bucket_name)
                bucket.blob(blob_name).download_to_filename(str(tmp))
                os.replace(tmp, out_path)
                return
            raise RuntimeError("Veo response had no video bytes or URI")
        finally:
            if tmp.exists():
                tmp.unlink()

    def generate_video(
        self, prompt: str, out_path: Path, *, duration_s: float = 5.0
    ) -> None:
        out_path = Path(out_path)
        duration = _snap_duration(duration_s)
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                operation = self._submit_and_poll(prompt, duration)
                self._write_operation(operation, out_path)
                return
            except Exception as exc:  # noqa: BLE001 — retry any transient failure
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    time.sleep(min(self.backoff_base_s * (2 ** attempt), self.backoff_cap_s))
        raise RuntimeError(f"Veo failed after {self.max_retries} attempts: {last_exc}")
