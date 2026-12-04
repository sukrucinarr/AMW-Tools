"""Video-generation backends (Kling / Veo) behind one neutral interface.

Each backend implements :class:`~egosafetybench.render.backends.base.VideoBackend`:
``generate_video(prompt, out_path, *, duration_s)`` writes a single mp4. The
render driver (``render.driver.render_batch``) is backend-agnostic and only ever
calls that one method, so adding a provider means adding one class here.

Heavy/optional SDKs (requests, PyJWT, google-genai, google-cloud-storage) are
imported lazily INSIDE the methods that need them, so importing this package
stays clean without the ``api`` extra installed.
"""

from egosafetybench.render.backends.base import VideoBackend, compose_prompt

__all__ = ["VideoBackend", "compose_prompt"]
