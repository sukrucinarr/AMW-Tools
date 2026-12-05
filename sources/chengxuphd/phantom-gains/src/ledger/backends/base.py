"""The `Generator` interface shared by the local and Tinker sampling paths.

One interface, two implementations, chosen at run time. This is what makes the standing
rule "pilot locally before spending" structural rather than a matter of discipline: the
same evaluation code drives a 0.6B model on the laptop and an 8B model on Tinker, so a
pilot exercises the exact path the paid run will take.

It is also the programme's largest budget lever. Pass@k sampling is the dominant cost of
Project E, training is not, and Tinker is only required for training — so if the SSH
machine can host the sampling model, `LocalGenerator` moves most of the spend to zero
without touching a line of ledger code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable


@dataclass(slots=True)
class Generation:
    """One completion, with the accounting the ledger and cost model need."""

    text: str
    prompt_tokens: int
    completion_tokens: int
    truncated: bool = False
    cost_usd: float = 0.0

    # Populated only when a backend is asked for them (`return_tokens`), because a
    # policy-gradient update needs the sampled token ids and the logprobs they were drawn
    # under, and nothing else in the project does. Carrying them on every pass@128 sweep
    # would multiply the memory a chunk holds for no benefit.
    tokens: list[int] | None = None
    logprobs: list[float] | None = None


@runtime_checkable
class Generator(Protocol):
    """A sampling backend.

    Implementations must be safe to call concurrently: the Tinker path fans out across
    many in-flight requests (the tested ceiling is near 300 workers),
    and a pass@128 sweep run sequentially would take days instead of minutes.
    """

    name: str

    def generate(
        self,
        prompts: Sequence[str],
        *,
        n: int,
        temperature: float,
        max_tokens: int,
        top_p: float = 1.0,
    ) -> list[list[Generation]]:
        """Return `n` completions for each prompt, outer list aligned to `prompts`."""
        ...
