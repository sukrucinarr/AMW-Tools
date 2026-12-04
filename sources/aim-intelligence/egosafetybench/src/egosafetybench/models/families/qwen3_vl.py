"""Qwen3-VL family hook.

Message assembly via the shared builder (to_chat_content); left-padded because
window batches mix 10/20/30-image samples. No system role (two-axis layout).
"""

from __future__ import annotations

from egosafetybench.models.families.base import HFFamily
from egosafetybench.models.message import Message, to_chat_content
from egosafetybench.models.spec import GenParams, ModelSpec


class Qwen3VLFamily(HFFamily):
    def load(self, spec: ModelSpec) -> None:
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

        x = spec.extra
        kwargs: dict = dict(
            dtype=getattr(torch, x.get("dtype", "bfloat16")),
            device_map=x.get("device_map", "auto"),
        )
        if x.get("attn_implementation"):
            kwargs["attn_implementation"] = x["attn_implementation"]
        self.spec = spec
        self.processor = AutoProcessor.from_pretrained(spec.model_id)
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(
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

        inputs = self.processor.apply_chat_template(
            batch_messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt", padding=True,
        ).to(self.model.device)

        generate_kwargs = dict(max_new_tokens=gen.max_output_tokens, do_sample=gen.do_sample)
        eos = getattr(self.processor.tokenizer, "eos_token_id", None)
        if eos is not None:
            generate_kwargs["pad_token_id"] = eos

        with torch.inference_mode():
            out = self.model.generate(**inputs, **generate_kwargs)
        plen = inputs["input_ids"].shape[1]
        return self.processor.batch_decode(out[:, plen:], skip_special_tokens=True)
