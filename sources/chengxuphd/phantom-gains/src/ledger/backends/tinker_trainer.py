"""LoRA fine-tuning on Tinker, with checkpoints the audit can come back to.

Two details do most of the work here.

**Persistent checkpoints, not ephemeral ones.** The convenient
`save_weights_and_get_sampling_client` produces a checkpoint that disappears; its `name`
parameter is deprecated and has no effect. An audit has to evaluate every checkpoint
t = 0..T — sometimes long after training, sometimes at a k it did not originally plan —
so this uses `save_weights_for_sampler(name=...)` and keeps the returned path.

**Loss masking.** We train on the completion only. Weighting prompt tokens would teach
the model to generate the problem statement, which is not what any of the audited methods
intend, and would quietly change what "self-evolution" means in our reproduction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from ..config import TINKER_PRICING, WORKHORSE_MODEL, ModelPricing


@dataclass(slots=True)
class TrainStats:
    n_examples: int
    n_tokens: int
    n_steps: int
    mean_loss: float | None
    cost_usd: float


@dataclass(slots=True)
class Checkpoint:
    """A saved model state, addressable for later evaluation."""

    step: int
    path: str
    train: TrainStats | None = None


class TinkerTrainer:
    """LoRA SFT on Tinker, exposing exactly what an evolution loop needs."""

    def __init__(
        self,
        model: str = WORKHORSE_MODEL,
        *,
        rank: int = 32,
        seed: int | None = None,
        learning_rate: float = 1e-4,
        max_tokens_per_datum: int = 2_048,
        pricing: ModelPricing | None = None,
    ) -> None:
        import tinker

        self._tinker = tinker
        self.model = model
        self.learning_rate = learning_rate
        self.max_tokens_per_datum = max_tokens_per_datum
        self.pricing = pricing or TINKER_PRICING[model]

        service = tinker.ServiceClient()
        self.service = service
        # `seed` controls LoRA initialisation and data order — the training-seed
        # variance that bootstrapping over problems cannot see (see uncertainty.py).
        self.client = service.create_lora_training_client(
            base_model=model, rank=rank, seed=seed
        )
        self.tokenizer = self.client.get_tokenizer()
        self.checkpoints: list[Checkpoint] = []
        self._zero_lora_path: str | None = None

    def _render(self, prompt: str) -> str:
        try:
            return self.tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=False,
            )
        except (AttributeError, TypeError):
            return prompt

    def _build_datum(self, prompt: str, completion: str):
        """One training example, with loss weighted onto the completion only.

        Returns (datum, total_tokens, supervised_tokens). The supervised count is
        returned rather than recovered from the Datum later, because construction
        converts `weights` into a `TensorData` that is not iterable.
        """
        prompt_ids = self.tokenizer.encode(self._render(prompt))
        completion_ids = self.tokenizer.encode(completion)
        tokens = (prompt_ids + completion_ids)[: self.max_tokens_per_datum]
        if len(tokens) < 2:
            return None, 0, 0

        # Next-token prediction: inputs are tokens[:-1], targets tokens[1:]. A target at
        # position i is a completion token when i >= len(prompt_ids), so the weight mask
        # is zero across the prompt and one thereafter.
        n_prompt = min(len(prompt_ids), len(tokens) - 1)
        weights = [0.0] * (n_prompt - 1) + [1.0] * (len(tokens) - n_prompt)
        weights = weights[: len(tokens) - 1]
        supervised = sum(weights)
        if supervised == 0:
            return None, 0, 0  # completion was truncated away entirely

        datum = self._tinker.Datum(
            model_input=self._tinker.ModelInput.from_ints(tokens[:-1]),
            loss_fn_inputs={"weights": weights, "target_tokens": tokens[1:]},
        )
        return datum, len(tokens), int(supervised)

    def train(
        self,
        examples: Sequence[tuple[str, str]],
        *,
        batch_size: int = 8,
        epochs: int = 1,
    ) -> TrainStats:
        """SFT on (prompt, completion) pairs. Returns what it cost and how it went.

        `epochs` matters more than it looks. A single pass over ~50 filtered examples is
        ~7 optimizer steps, which does not move an 8B model measurably — the first pilot
        produced checkpoints indistinguishable from the no-op control. STaR trains to
        convergence on its filtered set each round, so multiple passes are the *faithful*
        reading, not an aggressive one.
        """
        data: list = []
        supervised: list[int] = []
        total_tokens = 0
        for prompt, completion in examples:
            datum, n_tokens, n_supervised = self._build_datum(prompt, completion)
            if datum is not None:
                data.append(datum)
                supervised.append(n_supervised)
                total_tokens += n_tokens

        loss_sum = 0.0
        weight_sum = 0.0
        steps = 0
        for _ in range(max(1, epochs)):
            for start in range(0, len(data), batch_size):
                batch = data[start : start + batch_size]
                if not batch:
                    continue
                batch_supervised = sum(supervised[start : start + batch_size])
                output = self.client.forward_backward(batch, loss_fn="cross_entropy").result()
                self.client.optim_step(
                    self._tinker.AdamParams(learning_rate=self.learning_rate)
                ).result()
                steps += 1
                # `loss:sum` is the weighted sum over supervised tokens — verified against
                # elementwise_loss, and correctly zero when the mask is all zeros. Divide
                # by the supervised-token count for a comparable per-token figure.
                loss_sum += float(output.metrics.get("loss:sum", 0.0))
                weight_sum += batch_supervised

        return TrainStats(
            n_examples=len(data),
            n_tokens=total_tokens * max(1, epochs),
            n_steps=steps,
            mean_loss=round(loss_sum / weight_sum, 4) if weight_sum else None,
            cost_usd=total_tokens * max(1, epochs) * self.pricing.train / 1_000_000,
        )

    def _build_rl_datum(
        self,
        prompt: str,
        tokens: Sequence[int],
        logprobs: Sequence[float],
        advantage: float,
    ):
        """One policy-gradient example for Tinker's `importance_sampling` loss.

        The loss needs, per target position: the token that was sampled, the logprob it
        was sampled under, and its advantage. Prompt positions carry advantage 0, which
        is how the cookbook masks them — there is no separate mask input.

        Alignment is the only subtle part. Inputs are `all[:-1]` and targets `all[1:]`,
        so the per-target arrays are the per-token arrays with their first element
        dropped, exactly as in `tinker_cookbook.rl.data_processing`.
        """
        prompt_ids = self.tokenizer.encode(self._render(prompt))
        all_tokens = list(prompt_ids) + list(tokens)
        all_logprobs = [0.0] * len(prompt_ids) + list(logprobs)
        all_advantages = [0.0] * len(prompt_ids) + [advantage] * len(tokens)

        limit = self.max_tokens_per_datum
        all_tokens, all_logprobs, all_advantages = (
            all_tokens[:limit], all_logprobs[:limit], all_advantages[:limit]
        )
        if len(all_tokens) < 2 or not any(all_advantages[1:]):
            # Either nothing survived the cap, or every surviving target is a prompt
            # token; both cases contribute no gradient and would waste a slot.
            return None, 0

        datum = self._tinker.Datum(
            model_input=self._tinker.ModelInput.from_ints(all_tokens[:-1]),
            loss_fn_inputs={
                "target_tokens": all_tokens[1:],
                "logprobs": all_logprobs[1:],
                "advantages": all_advantages[1:],
            },
        )
        return datum, len(all_tokens)

    def train_rl(
        self,
        groups: Sequence[Sequence[tuple[str, Sequence[int], Sequence[float], float]]],
        *,
        batch_size: int = 8,
        epochs: int = 1,
    ) -> TrainStats:
        """Group-relative policy gradient on (prompt, tokens, logprobs, reward) rollouts.

        Advantages are centred within each group, as in GRPO and in the Tinker cookbook:
        a rollout is reinforced to the extent it beat the other samples drawn for the
        same problem. A group whose rollouts all earned the same reward carries no
        signal at all and is skipped rather than contributing a batch of zeros.

        This is what separates the RL arm from the SFT arms: rejection-sampling SFT keeps
        the winners and discards the rest, whereas here the losers push the other way.
        """
        data: list = []
        total_tokens = 0
        for rollouts in groups:
            if not rollouts:
                continue
            rewards = [r[3] for r in rollouts]
            mean = sum(rewards) / len(rewards)
            if all(abs(r - mean) < 1e-9 for r in rewards):
                continue
            for prompt, tokens, logprobs, reward in rollouts:
                datum, n_tokens = self._build_rl_datum(
                    prompt, tokens, logprobs, reward - mean
                )
                if datum is not None:
                    data.append(datum)
                    total_tokens += n_tokens

        loss_sum = 0.0
        steps = 0
        for _ in range(max(1, epochs)):
            for start in range(0, len(data), batch_size):
                batch = data[start : start + batch_size]
                if not batch:
                    continue
                output = self.client.forward_backward(
                    batch, loss_fn="importance_sampling"
                ).result()
                self.client.optim_step(
                    self._tinker.AdamParams(learning_rate=self.learning_rate)
                ).result()
                steps += 1
                loss_sum += float(output.metrics.get("loss:sum", 0.0))

        return TrainStats(
            n_examples=len(data),
            n_tokens=total_tokens * max(1, epochs),
            n_steps=steps,
            mean_loss=round(loss_sum / steps, 4) if steps else None,
            cost_usd=total_tokens * max(1, epochs) * self.pricing.train / 1_000_000,
        )

    def save_checkpoint(self, step: int, name: str, train: TrainStats | None = None) -> Checkpoint:
        """Persist weights so this checkpoint can be evaluated now or much later."""
        response = self.client.save_weights_for_sampler(name=name).result()
        checkpoint = Checkpoint(step=step, path=response.path, train=train)
        self.checkpoints.append(checkpoint)
        return checkpoint

    def save_training_state(self, name: str) -> str:
        """Persist optimizer state so an interrupted run can continue training.

        Distinct from `save_checkpoint`: those weights can only be sampled from. Resuming
        a multi-round evolution needs the optimizer state as well, or every earlier round
        has to be redone.
        """
        return self.client.save_state(name=name, overwrite=True).result().path

    def load_training_state(self, path: str) -> None:
        self.client.load_state(path).result()

    def sampler_for(self, checkpoint: Checkpoint, *, max_inflight: int = 64):
        """A `Generator` reading from a saved checkpoint."""
        from .tinker_backend import TinkerGenerator

        return TinkerGenerator(
            self.model, model_path=checkpoint.path, max_inflight=max_inflight
        )

    def base_sampler(self, *, max_inflight: int = 64, via_zero_lora: bool = True):
        """Checkpoint t=0 — the baseline every transition is measured against.

        `via_zero_lora` routes through an adapter saved *before any optimizer step*
        rather than sampling the bare base model. LoRA initialises B = 0, so the adapter
        contributes exactly nothing and the sampled distribution is the base model's.

        The indirection exists because of a 2026-08-09 service outage, in which
        base-model sampling failed service-wide while sampling from a
        LoRA checkpoint kept working — the error was `max_candidates_per_lora = None`,
        i.e. the no-adapter path. Verified equivalent: 0.9938 vs 0.9969 mean solve rate
        on the same problems, within sampling noise at the k values compared.

        Harmless when the service is healthy, so it stays on by default rather than
        being a switch someone has to remember during the next incident.
        """
        from .tinker_backend import TinkerGenerator

        if not via_zero_lora:
            return TinkerGenerator(self.model, max_inflight=max_inflight)

        if self._zero_lora_path is None:
            self._zero_lora_path = self.client.save_weights_for_sampler(
                name="zero-lora-base"
            ).result().path
        return TinkerGenerator(
            self.model, model_path=self._zero_lora_path, max_inflight=max_inflight
        )
