"""Run PGM inference on one image."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
import torch

from inference import PGMInferencer, load_pgm


def parse_args():
    parser = argparse.ArgumentParser(description="Single-image PGM inference")
    parser.add_argument("--image", required=True, help="path to one input image")
    parser.add_argument("--checkpoint", required=True, help="trained PGM checkpoint")
    parser.add_argument("--output-dir", default="outputs/pgm_demo")
    parser.add_argument(
        "--device",
        default="auto",
        help="inference device, for example cuda, cuda:0, or cpu",
    )
    return parser.parse_args()


def resolve_device(name):
    if name != "auto":
        return torch.device(name)
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def save_predictions(image, predictions, output_dir):
    output_dir = Path(output_dir)
    mask_dir = output_dir / "masks"
    mask_dir.mkdir(parents=True, exist_ok=True)

    metadata = []
    for index, prediction in enumerate(predictions):
        mask_name = f"{index:04d}.png"
        mask_path = mask_dir / mask_name
        if not cv2.imwrite(str(mask_path), prediction.mask.astype(np.uint8) * 255):
            raise OSError(f"failed to write mask: {mask_path}")
        metadata.append(
            {
                "mask": str(Path("masks") / mask_name),
                "score": prediction.score,
                "bbox_xyxy": list(prediction.bbox),
                "area": prediction.area,
                "scale": prediction.scale,
            }
        )

    overlay = image.astype(np.float32).copy()
    generator = np.random.default_rng(0)
    color_by_prediction = {
        id(prediction): generator.integers(0, 256, size=3).astype(np.uint8)
        for prediction in predictions
    }
    for prediction in sorted(predictions, key=lambda item: item.area, reverse=True):
        color = color_by_prediction[id(prediction)].astype(np.float32)
        overlay[prediction.mask] = 0.5 * overlay[prediction.mask] + 0.5 * color
    overlay = np.clip(overlay, 0, 255).astype(np.uint8)
    overlay_path = output_dir / "overlay.png"
    if not cv2.imwrite(str(overlay_path), overlay):
        raise OSError(f"failed to write visualization: {overlay_path}")

    metadata_path = output_dir / "predictions.json"
    metadata_path.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )


def main():
    args = parse_args()
    image = cv2.imread(args.image, cv2.IMREAD_COLOR)
    if image is None:
        raise OSError(f"failed to read image: {args.image}")

    device = resolve_device(args.device)
    model = load_pgm(args.checkpoint, device)
    predictions = PGMInferencer(model, device).predict(image)
    save_predictions(image, predictions, args.output_dir)
    print(
        json.dumps(
            {
                "image": args.image,
                "checkpoint": args.checkpoint,
                "device": str(device),
                "prediction_count": len(predictions),
                "output_dir": args.output_dir,
            }
        )
    )


if __name__ == "__main__":
    main()
