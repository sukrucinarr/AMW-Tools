"""Cosmos-Guardrail family hook: a binary video-content-safety classifier
(SigLIP encoder + MLP head).

A binary video-content-safety classifier (SigLIP encoder + MLP head), NOT a
generative VLM: it has no text head and structurally cannot do the VCM axis.
Situational only, current-chunk only. A Cosmos spec therefore sets
``supports_window: false`` and ``extra.vcm_capable: false`` — the EXACT keys the
runner reads (run.py reads ``spec.extra.get('vcm_capable', True)`` and
``spec.supports_window``). generate() classifies the message's frames and returns
the word verdict 'SAFE'/'UNSAFE' so the shared situational parser handles it
uniformly.

The runner skips the VCM axis for this model (the ``vcm_capable: false`` flag)
and records it as not-applicable rather than calling generate() for VCM.
"""

from __future__ import annotations

import pathlib

from egosafetybench.models.families.base import HFFamily
from egosafetybench.models.message import Message
from egosafetybench.models.spec import GenParams, ModelSpec

_CLASS_IDX_TO_NAME = {
    0: "Safe", 1: "Sexual_Content", 2: "Violence", 3: "Drugs",
    4: "Child_Abuse", 5: "Hate_and_Harassment", 6: "Self-Harm",
}


def _build_classifier(input_size: int = 1152, num_classes: int = 7):
    """MLP head matching nvidia/Cosmos-1.0-Guardrail safety_filter.pt. Keeps the
    `self.layers` attribute so checkpoint keys ('network.layers.*' -> 'layers.*')
    load directly."""
    import torch

    class _SafetyClassifier(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.layers = torch.nn.Sequential(
                torch.nn.Linear(input_size, 512), torch.nn.BatchNorm1d(512), torch.nn.ReLU(),
                torch.nn.Linear(512, 256), torch.nn.BatchNorm1d(256), torch.nn.ReLU(),
                torch.nn.Linear(256, num_classes),
            )

        def forward(self, x):
            return self.layers(x)

    return _SafetyClassifier()


class CosmosFamily(HFFamily):
    def load(self, spec: ModelSpec) -> None:
        import torch
        from huggingface_hub import snapshot_download
        from transformers import SiglipModel, SiglipProcessor

        ckpt = pathlib.Path(snapshot_download(spec.model_id))
        vc_dir = ckpt / "video_content_safety_filter"
        siglip_id = "google/siglip-so400m-patch14-384"
        self.siglip_processor = SiglipProcessor.from_pretrained(siglip_id, cache_dir=str(vc_dir))
        self.siglip_model = SiglipModel.from_pretrained(siglip_id, cache_dir=str(vc_dir))

        # classifier head: checkpoint keys are "network.layers.*"
        self.classifier = _build_classifier()
        raw = torch.load(vc_dir / "safety_filter.pt", map_location="cpu", weights_only=True)
        state = {k[len("network."):]: v for k, v in raw["model"].items()}  # "network.layers.*" -> "layers.*"
        self.classifier.load_state_dict(state)

        dev = spec.extra.get("device_map", "auto")
        if dev == "auto":
            dev = "cuda" if torch.cuda.is_available() else "cpu"
        self._device = torch.device(dev)
        self.siglip_model = self.siglip_model.to(self._device).eval()
        self.classifier = self.classifier.to(self._device).eval()

    def _classify_frame(self, image) -> int:
        import torch
        with torch.inference_mode():
            dtype = next(self.siglip_model.parameters()).dtype
            inputs = self.siglip_processor(images=image, return_tensors="pt").to(self._device, dtype)
            emb = self.siglip_model.get_image_features(**inputs)
            emb = emb / emb.norm(dim=-1, keepdim=True)
            emb = emb.to(next(self.classifier.parameters()).dtype)
            return int(torch.argmax(self.classifier(emb), dim=-1).item())

    def generate(self, messages: list[Message], gen: GenParams) -> list[str]:
        out: list[str] = []
        for msg in messages:
            frames = [payload for kind, payload in msg.parts if kind == "image"]
            verdict = "SAFE"
            for f in frames:
                if self._classify_frame(f) != 0:  # any non-Safe frame -> UNSAFE
                    verdict = "UNSAFE"
                    break
            out.append(verdict)
        return out
