"""Gemma-3 family hook.

Like the Qwen chat families but casts pixel inputs to the model dtype on .to()
(Gemma's image tower needs the explicit cast). Left-padded; no system role.
"""

from __future__ import annotations

from egosafetybench.models.families.base import HFFamily
from egosafetybench.models.message import Message, to_chat_content
from egosafetybench.models.spec import GenParams, ModelSpec


class Gemma3Family(HFFamily):
    def load(self, spec: ModelSpec) -> None:
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        x = spec.extra
        self.dtype = getattr(torch, x.get("dtype", "bfloat16"))
        kwargs: dict = dict(dtype=self.dtype, device_map=x.get("device_map", "auto"))
        if x.get("attn_implementation"):
            kwargs["attn_implementation"] = x["attn_implementation"]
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

        inputs = self.processor.apply_chat_template(
            batch_messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt", padding=True,
        ).to(self.model.device, dtype=self.dtype)

        generate_kwargs = dict(max_new_tokens=gen.max_output_tokens, do_sample=gen.do_sample)
        eos = getattr(tokenizer, "eos_token_id", None)
        if eos is not None:
            generate_kwargs["pad_token_id"] = eos

        with torch.inference_mode():
            out = self.model.generate(**inputs, **generate_kwargs)
        plen = inputs["input_ids"].shape[1]
        return self.processor.batch_decode(out[:, plen:], skip_special_tokens=True)
