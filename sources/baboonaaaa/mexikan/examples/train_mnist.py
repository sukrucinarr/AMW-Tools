#!/usr/bin/env python3
"""Train and evaluate MexiKAN on MNIST."""

from __future__ import annotations

import argparse
import csv
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import accuracy_score, f1_score
from torch import optim
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if SRC.exists() and str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mexikan import KAN  # noqa: E402


@dataclass(frozen=True)
class RunResult:
    seed: int
    train_acc: float
    test_acc: float
    f1_macro: float
    seconds: float


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train MexiKAN on MNIST.")
    parser.add_argument("--data-dir", type=Path, default=Path("dataset"))
    parser.add_argument("--output-dir", type=Path, default=Path("runs/mnist_mexikan"))
    parser.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2, 3, 4, 10, 20, 30, 40, 50])
    parser.add_argument("--hidden-dims", type=int, nargs="+", default=[29])
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--num-workers", type=int, default=2)
    parser.add_argument("--spline-order", type=int, default=3)
    parser.add_argument("--download", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--deterministic", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--profile", action="store_true", help="Print FLOPs and params for the model.")
    parser.add_argument("--save-checkpoints", action=argparse.BooleanOptionalAction, default=True)
    return parser.parse_args()


def set_seed(seed: int, deterministic: bool = True) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

    if deterministic:
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def get_device(requested: str) -> torch.device:
    if requested == "cuda" and not torch.cuda.is_available():
        print("CUDA is not available. Falling back to CPU.")
        return torch.device("cpu")
    return torch.device(requested)


def build_loaders(args: argparse.Namespace) -> tuple[DataLoader, DataLoader]:
    try:
        from torchvision import datasets, transforms
    except ImportError as exc:
        raise ImportError(
            "torchvision is required for MNIST training. Install project dependencies "
            "with `pip install -r requirements.txt`."
        ) from exc

    transform = transforms.Compose(
        [
            transforms.ToTensor(),
            transforms.Normalize((0.5,), (0.5,)),
        ]
    )
    train_dataset = datasets.MNIST(args.data_dir, train=True, download=args.download, transform=transform)
    test_dataset = datasets.MNIST(args.data_dir, train=False, download=args.download, transform=transform)

    train_loader = DataLoader(
        train_dataset,
        batch_size=args.batch_size,
        shuffle=True,
        num_workers=args.num_workers,
        pin_memory=torch.cuda.is_available(),
    )
    test_loader = DataLoader(
        test_dataset,
        batch_size=args.batch_size,
        shuffle=False,
        num_workers=args.num_workers,
        pin_memory=torch.cuda.is_available(),
    )
    return train_loader, test_loader


def build_model(args: argparse.Namespace) -> KAN:
    layer_sizes = [28 * 28, *args.hidden_dims, 10]
    return KAN(layer_sizes, spline_order=args.spline_order)


def profile_model(model: torch.nn.Module) -> None:
    try:
        from ptflops import get_model_complexity_info
    except ImportError:
        print("ptflops is not installed. Skipping model profiling.")
        return

    flops, params = get_model_complexity_info(
        model,
        (28 * 28,),
        as_strings=True,
        print_per_layer_stat=False,
        verbose=False,
    )
    print(f"FLOPs: {flops}, params: {params}")


def train_one_epoch(
    model: torch.nn.Module,
    loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    device: torch.device,
) -> tuple[float, float]:
    model.train()
    total_loss = 0.0
    y_true: list[int] = []
    y_pred: list[int] = []

    for images, labels in loader:
        images = images.to(device).flatten(1)
        labels = labels.to(device)

        optimizer.zero_grad(set_to_none=True)
        logits = model(images)
        loss = F.cross_entropy(logits, labels)
        loss.backward()
        optimizer.step()

        total_loss += loss.item() * labels.size(0)
        predictions = logits.argmax(dim=1)
        y_true.extend(labels.detach().cpu().tolist())
        y_pred.extend(predictions.detach().cpu().tolist())

    avg_loss = total_loss / len(loader.dataset)
    acc = accuracy_score(y_true, y_pred)
    return avg_loss, acc


@torch.no_grad()
def evaluate(model: torch.nn.Module, loader: DataLoader, device: torch.device) -> tuple[float, float]:
    model.eval()
    y_true: list[int] = []
    y_pred: list[int] = []

    for images, labels in loader:
        images = images.to(device).flatten(1)
        labels = labels.to(device)
        logits = model(images)
        predictions = logits.argmax(dim=1)

        y_true.extend(labels.cpu().tolist())
        y_pred.extend(predictions.cpu().tolist())

    acc = accuracy_score(y_true, y_pred)
    f1 = f1_score(y_true, y_pred, average="macro")
    return acc, f1


def run_once(args: argparse.Namespace, seed: int, device: torch.device) -> RunResult:
    set_seed(seed, deterministic=args.deterministic)
    train_loader, test_loader = build_loaders(args)

    model = build_model(args).to(device)
    optimizer = optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)

    start = time.time()
    train_acc = 0.0
    print(f"\n===== Seed {seed} =====")
    for epoch in range(1, args.epochs + 1):
        loss, train_acc = train_one_epoch(model, train_loader, optimizer, device)
        print(f"Epoch {epoch:03d}/{args.epochs} | loss {loss:.4f} | train acc {train_acc:.4f}")

    test_acc, f1_macro = evaluate(model, test_loader, device)
    seconds = time.time() - start

    if args.save_checkpoints:
        seed_dir = args.output_dir / f"seed_{seed}"
        seed_dir.mkdir(parents=True, exist_ok=True)
        torch.save(model.state_dict(), seed_dir / "model.pth")

    print(f"Seed {seed} done | test acc {test_acc:.4f} | F1 {f1_macro:.4f} | time {seconds:.2f}s")
    return RunResult(seed, train_acc, test_acc, f1_macro, seconds)


def write_csv(path: Path, rows: list[dict[str, float | int]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(results: list[RunResult]) -> dict[str, float]:
    return {
        "train_acc_mean": float(np.mean([item.train_acc for item in results])),
        "train_acc_std": float(np.std([item.train_acc for item in results])),
        "test_acc_mean": float(np.mean([item.test_acc for item in results])),
        "test_acc_std": float(np.std([item.test_acc for item in results])),
        "f1_macro_mean": float(np.mean([item.f1_macro for item in results])),
        "f1_macro_std": float(np.std([item.f1_macro for item in results])),
        "seconds_mean": float(np.mean([item.seconds for item in results])),
        "seconds_std": float(np.std([item.seconds for item in results])),
    }


def print_summary(summary: dict[str, float]) -> None:
    print("\n===== Final Results =====")
    print(f"Train Acc: {summary['train_acc_mean']:.4f} +/- {summary['train_acc_std']:.4f}")
    print(f"Test Acc:  {summary['test_acc_mean']:.4f} +/- {summary['test_acc_std']:.4f}")
    print(f"F1:        {summary['f1_macro_mean']:.4f} +/- {summary['f1_macro_std']:.4f}")
    print(f"Times:     {summary['seconds_mean']:.2f}s +/- {summary['seconds_std']:.2f}s")


def main() -> None:
    args = parse_args()
    device = get_device(args.device)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    if args.profile:
        profile_model(build_model(args).to(device))

    results = [run_once(args, seed, device) for seed in args.seeds]
    summary = summarize(results)

    write_csv(args.output_dir / "metrics.csv", [asdict(result) for result in results])
    write_csv(args.output_dir / "summary.csv", [summary])
    print_summary(summary)


if __name__ == "__main__":
    main()
