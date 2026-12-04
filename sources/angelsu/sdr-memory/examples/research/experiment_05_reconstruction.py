#!/usr/bin/env python3
"""Round 5: Reconstruction test with semantic bottleneck (32D).

Train model to reconstruct semantic attributes from compressed memories.
Outputs JSON metrics for reproducible QA.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import f1_score
from torch.utils.data import DataLoader, TensorDataset


DEFAULT_TRAIN = Path("data/samples_train.jsonl")
DEFAULT_VAL = Path("data/samples_val.jsonl")
DEFAULT_TEST = Path("data/samples_test.jsonl")
DEFAULT_RESULTS = Path("results/results_05_reconstruction.json")

ENTITY_REGEX = re.compile(
    r"\b("
    r"server-[a-z0-9-]+|"
    r"database|cache|queue|scheduler|gateway|proxy|"
    r"api-server|load-balancer|worker|"
    r"auth|billing|payment|notification|monitoring"
    r")\b",
    re.IGNORECASE,
)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def clean_text(s: str, max_chars: int = 1600) -> str:
    s = " ".join(str(s).split())
    if len(s) > max_chars:
        s = s[:max_chars] + " …[TRUNCATED]"
    return s


def corrupt_text(s: str, keep_prob: float = 0.35, seed: int = 42) -> str:
    rng = np.random.default_rng(seed)
    toks = s.split()
    if len(toks) <= 3:
        return s
    keep = [tok for tok in toks if rng.random() < keep_prob]
    if len(keep) < 3:
        keep = toks[:3]
    return " ".join(keep)


def infer_status(txt: str) -> str:
    t = txt.lower()
    if any(x in t for x in ["error", "fail", "failed", "critical", "crash"]):
        return "failure"
    if any(x in t for x in ["ok", "up", "success", "healthy", "resolved"]):
        return "success"
    if any(x in t for x in ["maintenance", "upgrade", "deploy"]):
        return "maintenance"
    return "unknown"


def infer_cause(txt: str) -> str:
    t = txt.lower()
    if any(x in t for x in ["oom", "out of memory", "memory exhausted"]):
        return "oom"
    if "timeout" in t:
        return "timeout"
    if any(x in t for x in ["network", "dns", "socket", "connection"]):
        return "network"
    if any(x in t for x in ["auth", "permission", "unauthorized", "token"]):
        return "auth"
    if any(x in t for x in ["config", "schema", "version", "dependency"]):
        return "config"
    if any(x in t for x in ["manual", "human", "approved", "approval"]):
        return "manual"
    return "unknown"


def infer_action(txt: str) -> str:
    t = txt.lower()
    if any(x in t for x in ["restart", "systemctl restart", "auto-restart"]):
        return "restart"
    if any(x in t for x in ["patch", "fix", "hotfix", "updated", "implemented"]):
        return "fix"
    if any(x in t for x in ["escalate", "ticket", "war-room"]):
        return "escalate"
    if any(x in t for x in ["alert", "notify", "notification"]):
        return "notify"
    if any(x in t for x in ["investigate", "diagnostic", "debug", "analysis"]):
        return "investigate"
    return "none"


def infer_urgency(txt: str) -> int:
    t = txt.lower()
    if any(x in t for x in ["critical", "sev1", "urgent", "outage", "down"]):
        return 5
    if any(x in t for x in ["error", "failed", "incident", "timeout"]):
        return 4
    if any(x in t for x in ["warning", "degraded", "slow", "retry"]):
        return 3
    if any(x in t for x in ["info", "status", "monitor", "check"]):
        return 2
    return 1


def infer_entity(txt: str) -> str:
    m = ENTITY_REGEX.search(txt)
    return m.group(1).lower() if m else "other"


@dataclass
class LabelMaps:
    entity_to_idx: dict[str, int]
    status_to_idx: dict[str, int]
    cause_to_idx: dict[str, int]
    action_to_idx: dict[str, int]


def build_label_maps(train_texts: list[str], top_entities: int = 24) -> LabelMaps:
    entities = [infer_entity(t) for t in train_texts]
    cnt = Counter(entities)
    vocab = ["other"] + [k for k, _ in cnt.most_common(top_entities) if k != "other"]
    entity_to_idx = {e: i for i, e in enumerate(vocab)}
    status_to_idx = {"unknown": 0, "success": 1, "failure": 2, "maintenance": 3}
    cause_to_idx = {"unknown": 0, "timeout": 1, "network": 2, "auth": 3, "config": 4, "manual": 5, "oom": 6}
    action_to_idx = {"none": 0, "investigate": 1, "notify": 2, "fix": 3, "restart": 4, "escalate": 5}
    return LabelMaps(entity_to_idx, status_to_idx, cause_to_idx, action_to_idx)


def label_texts(texts: list[str], maps: LabelMaps) -> dict[str, np.ndarray]:
    y_entity = []
    y_status = []
    y_cause = []
    y_action = []
    y_urg = []
    for t in texts:
        ent = infer_entity(t)
        y_entity.append(maps.entity_to_idx.get(ent, 0))
        y_status.append(maps.status_to_idx[infer_status(t)])
        y_cause.append(maps.cause_to_idx[infer_cause(t)])
        y_action.append(maps.action_to_idx[infer_action(t)])
        y_urg.append(infer_urgency(t) - 1)  # 0..4
    return {
        "entity": np.asarray(y_entity, dtype=np.int64),
        "status": np.asarray(y_status, dtype=np.int64),
        "cause": np.asarray(y_cause, dtype=np.int64),
        "action": np.asarray(y_action, dtype=np.int64),
        "urgency": np.asarray(y_urg, dtype=np.int64),
    }


class ReconADEM(nn.Module):
    def __init__(
        self,
        in_dim: int,
        bottleneck_dim: int,
        n_entity: int,
        n_status: int,
        n_cause: int,
        n_action: int,
        n_urgency: int = 5,
    ) -> None:
        super().__init__()
        self.encoder = nn.Sequential(
            nn.Linear(in_dim, 512),
            nn.ReLU(),
            nn.Dropout(0.1),
            nn.Linear(512, 128),
            nn.ReLU(),
            nn.Linear(128, bottleneck_dim),
        )
        self.entity_head = nn.Linear(bottleneck_dim, n_entity)
        self.status_head = nn.Linear(bottleneck_dim, n_status)
        self.cause_head = nn.Linear(bottleneck_dim, n_cause)
        self.action_head = nn.Linear(bottleneck_dim, n_action)
        self.urgency_head = nn.Linear(bottleneck_dim, n_urgency)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        z = self.encoder(x)
        return {
            "z": z,
            "entity": self.entity_head(z),
            "status": self.status_head(z),
            "cause": self.cause_head(z),
            "action": self.action_head(z),
            "urgency": self.urgency_head(z),
        }


def accuracy(logits: torch.Tensor, y: torch.Tensor) -> float:
    pred = logits.argmax(dim=1)
    return float((pred == y).float().mean().item())


def evaluate_model(
    model: ReconADEM,
    x: np.ndarray,
    labels: dict[str, np.ndarray],
    device: torch.device,
) -> dict[str, Any]:
    model.eval()
    with torch.no_grad():
        tx = torch.from_numpy(x).to(device)
        out = model(tx)
        metrics = {}
        for head in ["entity", "status", "cause", "action", "urgency"]:
            y = torch.from_numpy(labels[head]).to(device)
            logits = out[head]
            metrics[f"{head}_acc"] = accuracy(logits, y)
            pred = logits.argmax(dim=1).cpu().numpy()
            metrics[f"{head}_f1_macro"] = float(
                f1_score(labels[head], pred, average="macro", zero_division=0)
            )
        metrics["mean_acc"] = float(
            np.mean([metrics[f"{h}_acc"] for h in ["entity", "status", "cause", "action", "urgency"]])
        )
        metrics["mean_f1_macro"] = float(
            np.mean([metrics[f"{h}_f1_macro"] for h in ["entity", "status", "cause", "action", "urgency"]])
        )
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Round 5 reconstructive bottleneck experiment.")
    parser.add_argument("--train-path", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--val-path", type=Path, default=DEFAULT_VAL)
    parser.add_argument("--test-path", type=Path, default=DEFAULT_TEST)
    parser.add_argument("--results-path", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--bottleneck-dim", type=int, default=32)
    parser.add_argument("--max-features", type=int, default=7000)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    train_rows = read_jsonl(args.train_path)
    val_rows = read_jsonl(args.val_path)
    test_rows = read_jsonl(args.test_path)

    train_texts = [clean_text(r.get("target", "")) for r in train_rows]
    val_texts = [clean_text(r.get("target", "")) for r in val_rows]
    test_texts = [clean_text(r.get("target", "")) for r in test_rows]
    train_texts = [t for t in train_texts if len(t) >= 8]
    val_texts = [t for t in val_texts if len(t) >= 8]
    test_texts = [t for t in test_texts if len(t) >= 8]

    maps = build_label_maps(train_texts)
    y_train = label_texts(train_texts, maps)
    y_val = label_texts(val_texts, maps)
    y_test = label_texts(test_texts, maps)

    vec = TfidfVectorizer(
        lowercase=True,
        strip_accents="unicode",
        max_features=args.max_features,
        ngram_range=(1, 2),
        min_df=2,
        max_df=0.98,
        sublinear_tf=True,
    )
    vec.fit(train_texts)
    x_train = vec.transform(train_texts).astype(np.float32).toarray()
    x_val = vec.transform(val_texts).astype(np.float32).toarray()
    x_test = vec.transform(test_texts).astype(np.float32).toarray()
    test_texts_corrupt = [corrupt_text(t, keep_prob=0.35, seed=args.seed + i) for i, t in enumerate(test_texts)]
    x_test_corrupt = vec.transform(test_texts_corrupt).astype(np.float32).toarray()

    in_dim = x_train.shape[1]
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = ReconADEM(
        in_dim=in_dim,
        bottleneck_dim=args.bottleneck_dim,
        n_entity=len(maps.entity_to_idx),
        n_status=len(maps.status_to_idx),
        n_cause=len(maps.cause_to_idx),
        n_action=len(maps.action_to_idx),
    ).to(device)

    ds = TensorDataset(
        torch.from_numpy(x_train),
        torch.from_numpy(y_train["entity"]),
        torch.from_numpy(y_train["status"]),
        torch.from_numpy(y_train["cause"]),
        torch.from_numpy(y_train["action"]),
        torch.from_numpy(y_train["urgency"]),
    )
    loader = DataLoader(ds, batch_size=args.batch_size, shuffle=True)

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    history: list[dict[str, float]] = []
    t0 = time.perf_counter()
    for epoch in range(1, args.epochs + 1):
        model.train()
        losses = []
        for batch in loader:
            x, ye, ys, yc, ya, yu = [b.to(device) for b in batch]
            out = model(x)
            loss = (
                F.cross_entropy(out["entity"], ye)
                + F.cross_entropy(out["status"], ys)
                + F.cross_entropy(out["cause"], yc)
                + F.cross_entropy(out["action"], ya)
                + F.cross_entropy(out["urgency"], yu)
            )
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            losses.append(float(loss.detach().cpu()))

        train_eval = evaluate_model(model, x_train, y_train, device)
        val_eval = evaluate_model(model, x_val, y_val, device)
        history.append(
            {
                "epoch": epoch,
                "train_loss": float(np.mean(losses)) if losses else 0.0,
                "train_mean_acc": train_eval["mean_acc"],
                "val_mean_acc": val_eval["mean_acc"],
                "val_mean_f1_macro": val_eval["mean_f1_macro"],
            }
        )
    t1 = time.perf_counter()

    final_train = evaluate_model(model, x_train, y_train, device)
    final_val = evaluate_model(model, x_val, y_val, device)
    final_test = evaluate_model(model, x_test, y_test, device)
    final_test_corrupt = evaluate_model(model, x_test_corrupt, y_test, device)

    chance = {
        "entity": 1.0 / max(1, len(maps.entity_to_idx)),
        "status": 1.0 / max(1, len(maps.status_to_idx)),
        "cause": 1.0 / max(1, len(maps.cause_to_idx)),
        "action": 1.0 / max(1, len(maps.action_to_idx)),
        "urgency": 1.0 / 5.0,
    }
    chance["mean_acc"] = float(np.mean(list(chance.values())))

    out = {
        "experiment": "0.5_reconstruction_bottleneck",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": {
            "train_path": str(args.train_path),
            "val_path": str(args.val_path),
            "test_path": str(args.test_path),
            "train_n": len(train_texts),
            "val_n": len(val_texts),
            "test_n": len(test_texts),
            "max_features": args.max_features,
            "in_dim": in_dim,
            "bottleneck_dim": args.bottleneck_dim,
            "batch_size": args.batch_size,
            "epochs": args.epochs,
            "lr": args.lr,
            "device": str(device),
            "seed": args.seed,
        },
        "label_space": {
            "entity_classes": len(maps.entity_to_idx),
            "status_classes": len(maps.status_to_idx),
            "cause_classes": len(maps.cause_to_idx),
            "action_classes": len(maps.action_to_idx),
            "urgency_classes": 5,
        },
        "training": {
            "history": history,
            "train_seconds": t1 - t0,
        },
        "metrics": {
            "chance_baseline_acc": chance,
            "train": final_train,
            "val": final_val,
            "test": final_test,
            "test_corrupted": final_test_corrupt,
        },
    }

    args.results_path.parent.mkdir(parents=True, exist_ok=True)
    with args.results_path.open("w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
