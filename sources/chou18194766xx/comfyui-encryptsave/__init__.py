"""Standalone ComfyUI output node for CESV-obfuscated PNG files."""

import torch
import folder_paths
from comfy.cli_args import args
from comfy.model_management import throw_exception_if_processing_interrupted
from comfy_execution.utils import get_executing_context
from server import PromptServer

from .save_core import save_batch

WEB_DIRECTORY = "./web"


class EncryptSaveImage:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "images": ("IMAGE",),
                "filename_prefix": ("STRING", {"default": "ComfyUI", "tooltip": "Output prefix; supports the same date and node substitutions as SaveImage."}),
            },
            "hidden": {"prompt": "PROMPT", "extra_pnginfo": "EXTRA_PNGINFO", "unique_id": "UNIQUE_ID"},
        }

    RETURN_TYPES = ("IMAGE",)
    RETURN_NAMES = ("images",)
    FUNCTION = "save_images"
    OUTPUT_NODE = True
    CATEGORY = "image/save"
    DESCRIPTION = "Save lossless PNGs and workflow metadata as password-free .png.enc files. Restore them with a CESV v1 client."
    SEARCH_ALIASES = ["save", "encrypt", "encrypted save"]

    def save_images(self, images, filename_prefix="ComfyUI", prompt=None, extra_pnginfo=None, unique_id=None):
        if not isinstance(images, torch.Tensor) or not images.is_floating_point():
            raise ValueError("Encrypt Save 需要浮点 IMAGE 张量。")
        server = PromptServer.instance
        context = get_executing_context()
        prompt_id = context.prompt_id if context else None
        node_id = str(unique_id)
        client_id = server.client_id if server else None

        def notify(data):
            if client_id is not None:
                server.send_sync("encrypt-save", {**data, "node_id": node_id, "prompt_id": prompt_id}, client_id)

        def convert(image):
            image = image.detach().to(device="cpu")
            if image.dtype == torch.bfloat16:
                image = image.float()
            return image.numpy()

        result = save_batch(
            images, folder_paths.get_output_directory(), filename_prefix, folder_paths.get_save_image_path,
            convert=convert, prompt=prompt, extra_pnginfo=extra_pnginfo, disable_metadata=args.disable_metadata,
            notify=notify, check_interrupt=throw_exception_if_processing_interrupted,
        )
        return {"ui": {"encrypt_save": [{**result, "node_id": node_id, "prompt_id": prompt_id}]}, "result": (images,)}


NODE_CLASS_MAPPINGS = {"EncryptSaveImage": EncryptSaveImage}
NODE_DISPLAY_NAME_MAPPINGS = {"EncryptSaveImage": "Encrypt Save Image"}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY"]
