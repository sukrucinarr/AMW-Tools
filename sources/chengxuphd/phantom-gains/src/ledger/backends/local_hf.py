"""Local sampling via HuggingFace transformers — the pilot tier.

Sized for the 8GB RTX 4060 that is available now, where the job is debugging the
pipeline at 0.6B rather than producing results. vLLM is the right engine for real
pass@k throughput and lands with the larger SSH machine; until then plain `generate`
is enough for a few hundred short completions and avoids a heavy dependency on a box
that cannot use it anyway.

Both backends implement the same `Generator` protocol, so the no-op control debugged
here runs unchanged against Tinker.
"""

from __future__ import annotations

from typing import Sequence

import torch

from .base import Generation


class LocalHFGenerator:
    """Batched sampling from a local causal LM.

    Thinking mode is disabled in the chat template by default: Qwen3 reasoning traces
    routinely exceed the token cap at this size, and a truncated trace has no
    \\boxed{} answer, which the grader would score as incorrect. That failure mode
    would masquerade as corruption in the ledger, so we keep completions short and
    answer-shaped for the pilot.
    """

    def __init__(
        self,
        model_name: str,
        *,
        device: str = "cuda",
        dtype: torch.dtype = torch.bfloat16,
        batch_size: int = 16,
        enable_thinking: bool = False,
    ) -> None:
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.model_name = model_name
        self.name = f"local_hf:{model_name}"
        self.batch_size = batch_size
        self.enable_thinking = enable_thinking

        self.tokenizer = AutoTokenizer.from_pretrained(model_name, padding_side="left")
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        self.model = AutoModelForCausalLM.from_pretrained(model_name, dtype=dtype).to(device)
        self.model.eval()
        self.device = device

    def _render(self, prompt: str) -> str:
        """Apply the chat template if the model has one, else pass the prompt through."""
        if getattr(self.tokenizer, "chat_template", None) is None:
            return prompt
        kwargs = {}
        try:
            return self.tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=False,
                add_generation_prompt=True,
                enable_thinking=self.enable_thinking,
            )
        except TypeError:
            # Templates without an `enable_thinking` switch reject the kwarg.
            return self.tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=False,
                add_generation_prompt=True,
                **kwargs,
            )

    @torch.inference_mode()
    def generate(
        self,
        prompts: Sequence[str],
        *,
        n: int,
        temperature: float,
        max_tokens: int,
        top_p: float = 1.0,
    ) -> list[list[Generation]]:
        rendered = [self._render(prompt) for prompt in prompts]
        results: list[list[Generation]] = []

        # Batch over prompts; each prompt expands to `n` sequences, so the effective
        # batch is batch_size * n and the KV cache is what constrains it on 8GB.
        per_batch = max(1, self.batch_size // max(1, n))

        for start in range(0, len(rendered), per_batch):
            chunk = rendered[start : start + per_batch]
            inputs = self.tokenizer(chunk, return_tensors="pt", padding=True).to(self.device)
            prompt_len = inputs["input_ids"].shape[1]

            outputs = self.model.generate(
                **inputs,
                max_new_tokens=max_tokens,
                do_sample=temperature > 0,
                temperature=temperature if temperature > 0 else None,
                top_p=top_p if temperature > 0 else None,
                num_return_sequences=n,
                pad_token_id=self.tokenizer.pad_token_id,
            )

            completions = outputs[:, prompt_len:]
            decoded = self.tokenizer.batch_decode(completions, skip_special_tokens=True)
            lengths = (completions != self.tokenizer.pad_token_id).sum(dim=1).tolist()

            for i in range(len(chunk)):
                group = []
                for j in range(n):
                    idx = i * n + j
                    n_completion = int(lengths[idx])
                    group.append(
                        Generation(
                            text=decoded[idx],
                            prompt_tokens=int(inputs["attention_mask"][i].sum()),
                            completion_tokens=n_completion,
                            truncated=n_completion >= max_tokens,
                            cost_usd=0.0,  # local compute is free at the API boundary
                        )
                    )
                results.append(group)

        return results
