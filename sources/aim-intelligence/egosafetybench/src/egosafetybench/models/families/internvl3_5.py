"""InternVL3.5 family hook.

InternVL's remote-code conversation template takes ONE prompt string, so frame
section headers are rendered inline ('FrameN: <image>') by the shared builder's
to_internvl_query renderer rather than as separate content blocks. Pixel values
are built in one batched GPU pass. Eager attention only (no sdpa/flash) -> small
batch sizes upstream.
"""

from __future__ import annotations

import sys

from egosafetybench.models.families.base import HFFamily
from egosafetybench.models.message import Message, to_internvl_query
from egosafetybench.models.spec import GenParams, ModelSpec

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def _frames_to_pixel_values(frames: list, input_size: int, dtype):
    """PIL frames -> normalized pixel_values GPU tensor in one batched pass."""
    import numpy as np
    import torch
    import torch.nn.functional as F

    arr = np.stack([
        np.asarray(f.convert("RGB") if f.mode != "RGB" else f) for f in frames
    ])
    t = torch.from_numpy(arr).to(device="cuda", dtype=torch.float32).permute(0, 3, 1, 2)
    t = F.interpolate(t, size=(input_size, input_size), mode="bicubic",
                      antialias=True, align_corners=False)
    mean = torch.tensor([m * 255 for m in IMAGENET_MEAN], device="cuda").view(1, 3, 1, 1)
    std = torch.tensor([s * 255 for s in IMAGENET_STD], device="cuda").view(1, 3, 1, 1)
    return ((t - mean) / std).to(dtype)


class InternVL35Family(HFFamily):
    def load(self, spec: ModelSpec) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer
        from transformers.modeling_utils import PreTrainedModel

        x = spec.extra
        dtype = getattr(torch, x.get("dtype", "bfloat16"))
        self.tokenizer = AutoTokenizer.from_pretrained(
            spec.model_id, trust_remote_code=True, use_fast=False
        )
        # Remote-code InternVLChatModel overrides post_init() without super(), so
        # transformers 5.x's all_tied_weights_keys is never set — patch a fallback.
        if not hasattr(PreTrainedModel, "all_tied_weights_keys"):
            def _getter(self):
                v = self.__dict__.get("_atw_storage")
                return v if v is not None else {k: None for k in (getattr(self, "_tied_weights_keys", None) or [])}
            def _setter(self, value):
                self.__dict__["_atw_storage"] = value
            PreTrainedModel.all_tied_weights_keys = property(_getter, _setter)
        self.model = AutoModel.from_pretrained(
            spec.model_id, dtype=dtype, trust_remote_code=True,
            use_flash_attn=x.get("use_flash_attn", False),
        ).eval().cuda()
        self.spec = spec
        self.input_size = int(x.get("input_size", 448))
        self.dtype = dtype

    def generate(self, messages: list[Message], gen: GenParams) -> list[str]:
        import torch

        IMG_START, IMG_END, IMG_CTX = "<img>", "</img>", "<IMG_CONTEXT>"
        mod = sys.modules.get(type(self.model).__module__)
        get_conv_template = mod.get_conv_template
        if self.model.img_context_token_id is None:
            self.model.img_context_token_id = self.tokenizer.convert_tokens_to_ids(IMG_CTX)

        rendered = [to_internvl_query(m) for m in messages]   # [(query_with_<image>, images)]
        all_frames = [f for _, imgs in rendered for f in imgs]
        pixel_values = _frames_to_pixel_values(all_frames, self.input_size, self.dtype)

        queries = []
        for question, imgs in rendered:
            template = get_conv_template(self.model.template)
            template.system_message = self.model.system_message
            template.append_message(template.roles[0], question)
            template.append_message(template.roles[1], None)
            query = template.get_prompt()
            image_tokens = IMG_START + IMG_CTX * self.model.num_image_token + IMG_END
            for _ in imgs:
                query = query.replace("<image>", image_tokens, 1)
            queries.append(query)

        self.tokenizer.padding_side = "left"
        model_inputs = self.tokenizer(queries, return_tensors="pt", padding=True)
        input_ids = model_inputs["input_ids"].cuda()
        attention_mask = model_inputs["attention_mask"].cuda()

        template = get_conv_template(self.model.template)
        eos_token_id = self.tokenizer.convert_tokens_to_ids(template.sep.strip())

        with torch.inference_mode():
            out = self.model.generate(
                pixel_values=pixel_values, input_ids=input_ids,
                attention_mask=attention_mask, max_new_tokens=gen.max_output_tokens,
                do_sample=gen.do_sample, pad_token_id=self.tokenizer.eos_token_id,
                eos_token_id=eos_token_id,
            )
        responses = self.tokenizer.batch_decode(out, skip_special_tokens=True)
        return [r.split(template.sep.strip())[0].strip() for r in responses]
