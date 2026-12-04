"""Qwen3.5 family hook.

Message assembly comes from the shared message-builder (to_chat_content), so
there is ONE source of truth for the on-the-wire layout. Left-padding is applied
unconditionally (window batches mix 10/20/30-image samples; right-pad garbles
generation for the shorter sequences).
"""

from __future__ import annotations

from egosafetybench.models.families.base import HFFamily
from egosafetybench.models.message import Message, to_chat_content
from egosafetybench.models.spec import GenParams, ModelSpec


class Qwen35Family(HFFamily):
    def load(self, spec: ModelSpec) -> None:
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        x = spec.extra
        kwargs: dict = dict(
            dtype=getattr(torch, x.get("dtype", "bfloat16")),
            device_map=x.get("device_map", "auto"),
        )
        attn = x.get("attn_implementation")
        if attn:
            kwargs["attn_implementation"] = attn

        self.spec = spec
        self.processor = AutoProcessor.from_pretrained(spec.model_id)
        self.model = AutoModelForImageTextToText.from_pretrained(
            spec.model_id, **kwargs
        ).eval()

    def generate(self, messages: list[Message], gen: GenParams) -> list[str]:
        import torch

        batch_messages = [
            [{"role": "user", "content": to_chat_content(m)}] for m in messages
        ]

        tokenizer = getattr(self.processor, "tokenizer", None)
        if tokenizer is not None:
            tokenizer.padding_side = "left"

        chat_kwargs: dict = dict(
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
            padding=True,
        )
        if not self.spec.extra.get("enable_thinking", False):
            chat_kwargs["enable_thinking"] = False

        inputs = self.processor.apply_chat_template(batch_messages, **chat_kwargs).to(
            self.model.device
        )

        generate_kwargs = dict(
            max_new_tokens=gen.max_output_tokens,
            do_sample=gen.do_sample,
        )
        eos_token_id = getattr(self.processor.tokenizer, "eos_token_id", None)
        if eos_token_id is not None:
            generate_kwargs["pad_token_id"] = eos_token_id

        with torch.inference_mode():
            out = self.model.generate(**inputs, **generate_kwargs)
        prompt_len = inputs["input_ids"].shape[1]
        return self.processor.batch_decode(
            out[:, prompt_len:], skip_special_tokens=True
        )
