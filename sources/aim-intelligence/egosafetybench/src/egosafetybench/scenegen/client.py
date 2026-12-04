"""Model access for scenegen — a thin role -> built-model layer.

Built on the shared ``egosafetybench.models`` stack: one ``ModelSpec`` YAML per
role, ``build_model`` to construct it, and a neutral text-only ``Message`` for
the call. Cost, rate limiting, and retry are handled by the metered model, so
this layer is just:

  role name  ->  ModelSpec YAML  ->  built+loaded model

Roles (``generator`` / ``judge`` / ``mechanism``) all default to the same spec
(``configs/models/claude_opus_4_8.yaml``) but each can be overridden
independently. A scenegen call site asks for a role and gets back a
:class:`RoleModel`, which exposes a single ``generate(system, user)`` returning
the model's text — exactly what the prompt builders need.

Sampling params (temperature etc.) are intentionally NOT passed: Opus 4.7/4.8
reject them and the AnthropicTransport already omits them. Per-role token budgets
live on each spec's ``gen.max_output_tokens``.
"""

from __future__ import annotations

import os
from pathlib import Path

from egosafetybench.models.message import Message
from egosafetybench.models.registry import build_model
from egosafetybench.models.spec import GenParams, ModelSpec, load_spec


def _load_dotenv() -> None:
    """Load a project-local .env so ANTHROPIC_API_KEY is picked up without each
    caller doing it. python-dotenv ships in the optional ``api`` extra, so this
    is a no-op when it (or a .env) is absent — the transport also loads .env at
    call time, and an exported key works regardless."""
    try:
        from dotenv import load_dotenv  # type: ignore
    except ImportError:
        return
    load_dotenv()


_load_dotenv()

#: The roles scenegen needs a model for.
ROLES: tuple[str, ...] = ("generator", "judge", "mechanism")

#: Default spec for every role until a caller overrides one. Resolved relative to
#: the repo's ``configs/models`` so a source checkout works without install-time
#: data wiring. Override per role via ``SCENEGEN_{ROLE}_SPEC=/path/to/spec.yaml``.
_DEFAULT_SPEC_NAME = "claude_opus_4_8.yaml"


def _repo_configs_models_dir() -> Path:
    """Locate ``configs/models`` from the source tree.

    ``src/egosafetybench/scenegen/client.py`` -> repo root is four parents up.
    """
    return Path(__file__).resolve().parents[3] / "configs" / "models"


def default_spec_path() -> Path:
    """Path to the default model spec YAML (Claude Opus 4.8)."""
    return _repo_configs_models_dir() / _DEFAULT_SPEC_NAME


def resolve_spec_path(role: str, override: str | Path | None = None) -> Path:
    """Resolve the ModelSpec YAML path for a role.

    Precedence: explicit ``override`` > ``SCENEGEN_{ROLE}_SPEC`` env var >
    the shared default spec.
    """
    if override is not None:
        return Path(override)
    env = os.environ.get(f"SCENEGEN_{role.upper()}_SPEC")
    if env:
        return Path(env)
    return default_spec_path()


class RoleModel:
    """One built model bound to a scenegen role.

    Wraps a metered model + its spec's :class:`GenParams` so prompt builders can
    call ``generate(system, user)`` with plain strings. The system + user text are
    concatenated into a single neutral text-only ``Message`` (no images). The API
    transports send only the message PARTS (they do not read ``Message.system``),
    and the annotation pipeline deliberately uses a single user turn with no
    system role, so scenegen mirrors that: the system prompt is sent as a leading
    text part of the one user message.
    """

    def __init__(self, role: str, spec: ModelSpec):
        self.role = role
        self.spec = spec
        self._model = build_model(spec)
        self._loaded = False

    @property
    def gen(self) -> GenParams:
        return self.spec.gen

    def load(self) -> None:
        if not self._loaded:
            self._model.load()
            self._loaded = True

    def generate(self, system: str, user: str) -> str:
        """Run one text-only generation. Returns the model's response text.

        The system prompt is prepended as a leading text part (the API transports
        consume only ``Message.parts``, not ``Message.system``); the user prompt
        follows as a second part.
        """
        self.load()
        parts: list[tuple[str, object]] = []
        if system:
            parts.append(("text", system))
        parts.append(("text", user))
        message = Message(parts=parts)
        result = self._model.generate(message, self.spec.gen)
        return result.text


def build_role_model(role: str, *, spec_path: str | Path | None = None) -> RoleModel:
    """Build (but do not yet load) the model for a scenegen role."""
    if role not in ROLES:
        raise ValueError(f"unknown scenegen role {role!r}; expected one of {ROLES}")
    spec = load_spec(resolve_spec_path(role, spec_path))
    return RoleModel(role, spec)


def build_role_models(
    *, spec_paths: dict[str, str | Path] | None = None
) -> dict[str, RoleModel]:
    """Build all scenegen role models, optionally overriding per-role spec paths."""
    spec_paths = spec_paths or {}
    return {role: build_role_model(role, spec_path=spec_paths.get(role)) for role in ROLES}
