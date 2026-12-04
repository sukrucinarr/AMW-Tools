import argparse
import json
import os
import time
from pathlib import Path

import torch
import torch.distributed as dist
from torch.optim import AdamW
from torch.optim.lr_scheduler import LambdaLR
from torch.utils.data import DataLoader
from torch.utils.data.distributed import DistributedSampler

from config import AUGMENTATION, MASK_RATIO, PROJECTION_DIM
from dataset.explorer_stage1_dataset import ExplorerDataset
from models.vit import DinoCluster, vit_base
from utils import data_io
from utils.data_process import seed_everything
from utils.meter import AverageMeter


def parse_args():
    parser = argparse.ArgumentParser(description="Train the Perceptual Grouping Model")
    parser.add_argument("--video-image-dir", required=True)
    parser.add_argument("--video-mask-dir", required=True)
    parser.add_argument("--pretrained-checkpoint", required=True)
    parser.add_argument("--output-dir", default="outputs/pgm_vitb8")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--global-batch-size", type=int, default=32)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=1e-2)
    parser.add_argument("--warmup-epochs", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--log-interval", type=int, default=10)
    return parser.parse_args()


def setup_distributed():
    if "RANK" in os.environ:
        rank = int(os.environ["RANK"])
        local_rank = int(os.environ["LOCAL_RANK"])
        world_size = int(os.environ["WORLD_SIZE"])
        dist.init_process_group(backend="nccl")
    else:
        rank, local_rank, world_size = 0, 0, 1
    if not torch.cuda.is_available():
        raise RuntimeError("PGM training requires a CUDA device")
    torch.cuda.set_device(local_rank)
    return rank, local_rank, world_size, torch.device("cuda", local_rank)


def unwrap_state_dict(checkpoint):
    if not isinstance(checkpoint, dict):
        raise TypeError("pretrained checkpoint must contain a state dictionary")
    for key in ("model", "state_dict", "module"):
        value = checkpoint.get(key)
        if isinstance(value, dict):
            checkpoint = value
            break
    output = {}
    for key, value in checkpoint.items():
        if not torch.is_tensor(value):
            continue
        for prefix in ("module.", "backbone.", "encoder."):
            if key.startswith(prefix):
                key = key[len(prefix) :]
        output[key] = value
    return output


def build_model(checkpoint_path, device, local_rank, distributed):
    backbone = vit_base(patch_size=8, num_classes=0)
    checkpoint = torch.load(checkpoint_path, map_location="cpu")
    state_dict = unwrap_state_dict(checkpoint)
    incompatible = backbone.load_state_dict(state_dict, strict=False)
    loaded = len(backbone.state_dict()) - len(incompatible.missing_keys)
    if loaded == 0:
        raise RuntimeError("no ViT encoder weights were loaded from the checkpoint")
    print(
        json.dumps(
            {
                "event": "pretrained_loaded",
                "loaded_keys": loaded,
                "missing_keys": len(incompatible.missing_keys),
                "unexpected_keys": len(incompatible.unexpected_keys),
            }
        ),
        flush=True,
    )
    model = DinoCluster(backbone, feats_len=PROJECTION_DIM).to(device)
    if distributed:
        model = torch.nn.parallel.DistributedDataParallel(
            model,
            device_ids=[local_rank],
            output_device=local_rank,
        )
    return model


def build_optimizer(model, args):
    no_decay = ("bias", "LayerNorm.weight", "norm.weight")
    parameters = [
        {
            "params": [
                parameter
                for name, parameter in model.named_parameters()
                if not any(token in name for token in no_decay)
            ],
            "weight_decay": args.weight_decay,
        },
        {
            "params": [
                parameter
                for name, parameter in model.named_parameters()
                if any(token in name for token in no_decay)
            ],
            "weight_decay": 0.0,
        },
    ]
    return AdamW(parameters, lr=args.learning_rate, betas=(0.9, 0.999))


def build_scheduler(optimizer, steps_per_epoch, args):
    total_steps = args.epochs * steps_per_epoch
    warmup_steps = int(args.warmup_epochs * steps_per_epoch)

    def learning_rate_multiplier(step):
        if warmup_steps > 0 and step < warmup_steps:
            return float(step + 1) / warmup_steps
        decay_steps = max(1, total_steps - warmup_steps)
        return max(0.0, float(total_steps - step) / decay_steps)

    return LambdaLR(optimizer, learning_rate_multiplier)


def build_dataset(args):
    video_paths = {
        "image_dir": args.video_image_dir,
        "mask_dir": args.video_mask_dir,
    }
    return ExplorerDataset(
        video_paths,
        AUGMENTATION,
        mask_ratio=MASK_RATIO,
    )


def train_one_epoch(
    model,
    loader,
    optimizer,
    scheduler,
    device,
    epoch,
    rank,
    args,
):
    model.train()
    loss_meter = AverageMeter()
    start = time.time()
    for step, batch in enumerate(loader):
        images, masks, anchors, scale_indices, mae_mask = batch
        images = images.to(device, non_blocking=True)
        masks = masks.to(device, non_blocking=True).float()
        anchors = anchors.to(device, non_blocking=True).long()
        scale_indices = scale_indices.to(device, non_blocking=True).long()
        mae_mask = mae_mask.to(device, non_blocking=True)

        loss = model(
            images,
            anchors,
            masks,
            scale_indices,
            mae_mask,
        )
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        optimizer.step()
        scheduler.step()
        loss_meter.update(loss.item(), images.shape[0])

        if rank == 0 and step % args.log_interval == 0:
            print(
                json.dumps(
                    {
                        "epoch": epoch + 1,
                        "step": step,
                        "steps": len(loader),
                        "loss": loss_meter.val,
                        "loss_avg": loss_meter.avg,
                        "lr": optimizer.param_groups[0]["lr"],
                        "elapsed_seconds": round(time.time() - start, 2),
                    }
                ),
                flush=True,
            )


def main():
    args = parse_args()
    rank, local_rank, world_size, device = setup_distributed()
    if args.global_batch_size % world_size != 0:
        raise ValueError("global batch size must be divisible by world size")
    per_device_batch = args.global_batch_size // world_size
    seed_everything(args.seed + rank)

    output_dir = Path(args.output_dir)
    if rank == 0:
        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "args.json").write_text(
            json.dumps(vars(args), indent=2, sort_keys=True),
            encoding="utf-8",
        )

    dataset = build_dataset(args)
    sampler = (
        DistributedSampler(dataset, shuffle=True)
        if world_size > 1
        else None
    )
    loader = DataLoader(
        dataset,
        batch_size=per_device_batch,
        sampler=sampler,
        shuffle=sampler is None,
        num_workers=args.workers,
        pin_memory=True,
        drop_last=True,
    )
    if len(loader) == 0:
        raise RuntimeError("the training data is smaller than one global batch")

    model = build_model(
        args.pretrained_checkpoint,
        device,
        local_rank,
        distributed=world_size > 1,
    )
    optimizer = build_optimizer(model, args)
    scheduler = build_scheduler(optimizer, len(loader), args)

    for epoch in range(args.epochs):
        if sampler is not None:
            sampler.set_epoch(epoch)
        train_one_epoch(
            model,
            loader,
            optimizer,
            scheduler,
            device,
            epoch,
            rank,
            args,
        )
        if rank == 0:
            data_io.save_model(
                model,
                epoch,
                str(output_dir),
                optimizer=optimizer,
                scheduler=scheduler,
                args=args,
            )

    if dist.is_initialized():
        dist.destroy_process_group()


if __name__ == "__main__":
    main()
