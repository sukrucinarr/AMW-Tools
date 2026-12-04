"""I/O helpers required by PGM training."""

import os

import cv2
import numpy as np
import torch
from PIL import Image


def load_jpg(path):
    with Image.open(path) as image:
        array = np.array(image.convert("RGB"))
    return cv2.cvtColor(array, cv2.COLOR_RGB2BGR)


def load_by_cv2(path):
    return cv2.imread(path)


def save_model(model, epoch, save_dir, optimizer=None, scheduler=None, args=None):
    state_dict = model.module.state_dict() if hasattr(model, "module") else model.state_dict()
    checkpoint = {
        "epoch": epoch,
        "state_dict": {key: value.cpu() for key, value in state_dict.items()},
    }
    if optimizer is not None:
        checkpoint["optimizer"] = optimizer.state_dict()
    if scheduler is not None:
        checkpoint["scheduler"] = scheduler.state_dict()
    if args is not None:
        checkpoint["args"] = vars(args)
    torch.save(checkpoint, os.path.join(save_dir, f"model_at_epoch_{epoch + 1:03d}.pth"))
