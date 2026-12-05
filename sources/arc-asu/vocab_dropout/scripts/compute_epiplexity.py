#!/usr/bin/env python3
"""
Compute epiplexity (learnable information) of proposer-generated questions.

Implements the prequential MDL estimation from:
  Liu et al. (2026) "Self-Play Only Evolves When Self-Synthetic Pipeline
  Ensures Learnable Information Gain" (Algorithm 1)

For each (experiment, iteration), fine-tunes a fresh LoRA observer on the
generated questions and measures how much structure the observer can extract.

Higher epiplexity = more learnable structure = more useful training signal.

Usage:
    # Single measurement
    CUDA_VISIBLE_DEVICES=2 python scripts/compute_epiplexity.py \
        --experiment qwen1.5b_rzero_baseline_solver --iteration 1

    # All iterations for an experiment
    CUDA_VISIBLE_DEVICES=2 python scripts/compute_epiplexity.py \
        --experiment qwen1.5b_rzero_baseline_solver --all_iterations 5

    # Compare two experiments
    CUDA_VISIBLE_DEVICES=2 python scripts/compute_epiplexity.py \
        --experiments qwen1.5b_rzero_baseline_solver qwen1.5b_rzero_topk25_solver \
        --all_iterations 5
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from torch.utils.data import Dataset, DataLoader

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
HF_CACHE = f"{STORAGE_PATH}/hf_cache"
os.environ["HF_HOME"] = HF_CACHE
os.environ["HF_HUB_CACHE"] = f"{HF_CACHE}/hub"
os.environ["TRANSFORMERS_CACHE"] = f"{HF_CACHE}/transformers"
os.environ["HUGGINGFACE_HUB_CACHE"] = f"{HF_CACHE}/hub"

from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments
from peft import LoraConfig, get_peft_model, TaskType


LORA_CONFIG = LoraConfig(
    task_type=TaskType.CAUSAL_LM,
    r=16,
    lora_alpha=32,
    lora_dropout=0.05,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                     "gate_proj", "up_proj", "down_proj"],
)

MAX_SEQ_LEN = 512
MAX_EPOCHS = 20
EARLY_STOP_PATIENCE = 5
LEARNING_RATE = 1e-4
BATCH_SIZE = 64
VAL_SPLIT = 0.1


class QuestionDataset(Dataset):
    """Dataset of tokenized proposer questions."""

    def __init__(self, token_ids_list: List[torch.Tensor]):
        self.data = token_ids_list

    def __len__(self):
        return len(self.data)

    def __getitem__(self, idx):
        ids = self.data[idx]
        return {"input_ids": ids, "labels": ids.clone(), "attention_mask": torch.ones_like(ids)}


def load_questions(experiment: str, iteration: int) -> List[str]:
    """Load question texts from generated_question results files."""
    questions = []
    for shard in range(10):
        f = Path(STORAGE_PATH) / "generated_question" / f"{experiment}_v{iteration}_{shard}_results.json"
        if f.exists():
            with open(f) as fh:
                for item in json.load(fh):
                    q = item.get("question", "").strip()
                    if q and len(q) > 20:
                        questions.append(q)
    return questions


def tokenize_questions(questions: List[str], tokenizer, max_len: int = MAX_SEQ_LEN) -> List[torch.Tensor]:
    """Tokenize and truncate/pad questions."""
    tokenized = []
    for q in questions:
        ids = tokenizer.encode(q, add_special_tokens=True, truncation=True, max_length=max_len)
        tokenized.append(torch.tensor(ids, dtype=torch.long))
    return tokenized


def pad_collate(batch):
    """Collate with right-padding."""
    input_ids = [item["input_ids"] for item in batch]
    labels = [item["labels"] for item in batch]
    masks = [item["attention_mask"] for item in batch]

    max_len = max(ids.size(0) for ids in input_ids)

    padded_ids = torch.zeros(len(batch), max_len, dtype=torch.long)
    padded_labels = torch.full((len(batch), max_len), -100, dtype=torch.long)
    padded_masks = torch.zeros(len(batch), max_len, dtype=torch.long)

    for i in range(len(batch)):
        length = input_ids[i].size(0)
        padded_ids[i, :length] = input_ids[i]
        padded_labels[i, :length] = labels[i]
        padded_masks[i, :length] = masks[i]

    return {"input_ids": padded_ids, "labels": padded_labels, "attention_mask": padded_masks}


def compute_loss_on_dataset(model, dataloader, device) -> Tuple[float, int]:
    """Compute total cross-entropy loss over a dataset. Returns (total_loss, total_tokens)."""
    model.eval()
    total_loss = 0.0
    total_tokens = 0

    with torch.no_grad():
        for batch in dataloader:
            input_ids = batch["input_ids"].to(device)
            labels = batch["labels"].to(device)
            attention_mask = batch["attention_mask"].to(device)

            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            mask = labels != -100
            n_tokens = mask.sum().item()

            total_loss += outputs.loss.item() * n_tokens
            total_tokens += n_tokens

    return total_loss, total_tokens


def compute_epiplexity(
    experiment: str,
    iteration: int,
    observer_model: str = "Qwen/Qwen2.5-1.5B-Instruct",
    device: str = "cuda:0",
) -> Dict:
    """
    Compute epiplexity for one (experiment, iteration) pair.

    Returns dict with epiplexity, bounded entropy, MDL, and per-epoch history.
    """
    print(f"\n{'='*60}")
    print(f"Computing epiplexity: {experiment} iter {iteration}")
    print(f"{'='*60}")

    questions = load_questions(experiment, iteration)
    if not questions:
        print(f"  No questions found!")
        return {"error": "no_questions"}

    print(f"  Loaded {len(questions)} questions")

    tokenizer = AutoTokenizer.from_pretrained(observer_model, cache_dir=f"{HF_CACHE}/hub")
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    all_tokens = tokenize_questions(questions, tokenizer)

    # Train/val split
    n_val = max(1, int(len(all_tokens) * VAL_SPLIT))
    rng = np.random.RandomState(42)
    indices = rng.permutation(len(all_tokens))
    val_indices = indices[:n_val]
    train_indices = indices[n_val:]

    train_data = QuestionDataset([all_tokens[i] for i in train_indices])
    val_data = QuestionDataset([all_tokens[i] for i in val_indices])

    train_loader = DataLoader(train_data, batch_size=BATCH_SIZE, shuffle=True, collate_fn=pad_collate)
    val_loader = DataLoader(val_data, batch_size=BATCH_SIZE, shuffle=False, collate_fn=pad_collate)

    print(f"  Train: {len(train_data)}, Val: {len(val_data)}")

    # Load fresh observer with LoRA
    base_model = AutoModelForCausalLM.from_pretrained(
        observer_model,
        torch_dtype=torch.bfloat16,
        cache_dir=f"{HF_CACHE}/hub",
    ).to(device)

    model = get_peft_model(base_model, LORA_CONFIG)
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    print(f"  LoRA params: {trainable:,} / {total:,} ({100*trainable/total:.2f}%)")

    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=0.01)

    # Epoch 1: compute online loss (loss BEFORE any training on each example)
    print(f"  Epoch 1 (online pass)...")
    model.train()
    online_loss_total = 0.0
    online_tokens_total = 0

    for batch in train_loader:
        input_ids = batch["input_ids"].to(device)
        labels = batch["labels"].to(device)
        attention_mask = batch["attention_mask"].to(device)

        # Record loss BEFORE update
        with torch.no_grad():
            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            mask = labels != -100
            n_tokens = mask.sum().item()
            online_loss_total += outputs.loss.item() * n_tokens
            online_tokens_total += n_tokens

        # Then update
        outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
        outputs.loss.backward()
        optimizer.step()
        optimizer.zero_grad()

    online_loss_per_token = online_loss_total / online_tokens_total
    print(f"    Online loss: {online_loss_per_token:.4f}")

    # Continue training for remaining epochs, tracking MDL
    history = []
    best_mdl = float('inf')
    best_epiplexity = 0.0
    best_epoch = 0
    patience_counter = 0

    for epoch in range(2, MAX_EPOCHS + 1):
        # Train
        model.train()
        epoch_train_loss = 0.0
        epoch_train_tokens = 0
        for batch in train_loader:
            input_ids = batch["input_ids"].to(device)
            labels = batch["labels"].to(device)
            attention_mask = batch["attention_mask"].to(device)

            outputs = model(input_ids=input_ids, attention_mask=attention_mask, labels=labels)
            outputs.loss.backward()
            optimizer.step()
            optimizer.zero_grad()

            mask = labels != -100
            n_tokens = mask.sum().item()
            epoch_train_loss += outputs.loss.item() * n_tokens
            epoch_train_tokens += n_tokens

        # Evaluate on train and val
        train_loss, train_tokens = compute_loss_on_dataset(model, train_loader, device)
        val_loss, val_tokens = compute_loss_on_dataset(model, val_loader, device)

        train_loss_per_token = train_loss / train_tokens
        val_loss_per_token = val_loss / val_tokens

        # Epiplexity = (online_loss - train_loss) / ln(2)  [convert nats to bits]
        epiplexity = (online_loss_total - train_loss) / math.log(2)
        epiplexity_per_token = epiplexity / train_tokens

        # MDL = epiplexity/N_train + val_loss/N_val  (per-token)
        mdl = epiplexity_per_token + (val_loss / math.log(2)) / val_tokens

        entry = {
            "epoch": epoch,
            "train_loss": train_loss_per_token,
            "val_loss": val_loss_per_token,
            "epiplexity_per_token": epiplexity_per_token,
            "mdl": mdl,
            "epiplexity_total": epiplexity,
        }
        history.append(entry)

        if mdl < best_mdl:
            best_mdl = mdl
            best_epiplexity = epiplexity_per_token
            best_epoch = epoch
            patience_counter = 0
        else:
            patience_counter += 1

        if epoch % 2 == 0 or patience_counter >= EARLY_STOP_PATIENCE:
            print(f"    Epoch {epoch}: train={train_loss_per_token:.4f}, "
                  f"val={val_loss_per_token:.4f}, "
                  f"epiplexity={epiplexity_per_token:.4f}, "
                  f"mdl={mdl:.4f}"
                  f"{' *' if epoch == best_epoch else ''}")

        if patience_counter >= EARLY_STOP_PATIENCE:
            print(f"    Early stopping at epoch {epoch}")
            break

    # Cleanup
    del model, base_model, optimizer
    torch.cuda.empty_cache()

    result = {
        "experiment": experiment,
        "iteration": iteration,
        "observer_model": observer_model,
        "n_questions": len(questions),
        "n_train": len(train_data),
        "n_val": len(val_data),
        "online_loss_per_token": online_loss_per_token,
        "best_epoch": best_epoch,
        "best_mdl": best_mdl,
        "best_epiplexity_per_token": best_epiplexity,
        "history": history,
    }

    print(f"\n  Result: epiplexity={best_epiplexity:.4f} bits/token "
          f"(best MDL at epoch {best_epoch})")

    return result


def main():
    parser = argparse.ArgumentParser(description="Compute epiplexity on generated questions")
    parser.add_argument("--experiment", type=str, default=None,
                        help="Single experiment name")
    parser.add_argument("--experiments", type=str, nargs="+", default=None,
                        help="Multiple experiment names to compare")
    parser.add_argument("--iteration", type=int, default=1,
                        help="Single iteration to measure")
    parser.add_argument("--all_iterations", type=int, default=0,
                        help="Measure all iterations 1..N")
    parser.add_argument("--observer", type=str, default="Qwen/Qwen2.5-1.5B-Instruct",
                        help="Observer model for epiplexity measurement")
    parser.add_argument("--output", type=str, default=None,
                        help="Output JSON file")
    args = parser.parse_args()

    experiments = args.experiments or ([args.experiment] if args.experiment else [])
    if not experiments:
        parser.error("Provide --experiment or --experiments")

    iterations = list(range(1, args.all_iterations + 1)) if args.all_iterations > 0 else [args.iteration]

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")
    print(f"Observer: {args.observer}")
    print(f"Experiments: {experiments}")
    print(f"Iterations: {iterations}")

    all_results = {}

    for exp in experiments:
        all_results[exp] = {}
        for it in iterations:
            result = compute_epiplexity(exp, it, observer_model=args.observer, device=device)
            all_results[exp][it] = result

    # Summary table
    print("\n" + "=" * 70)
    print("EPIPLEXITY SUMMARY (bits/token)")
    print("=" * 70)
    print(f"{'Experiment':<45} " + " ".join(f"{'Iter '+str(i):>8}" for i in iterations))
    print("-" * 70)
    for exp in experiments:
        values = []
        for it in iterations:
            r = all_results[exp].get(it, {})
            v = r.get("best_epiplexity_per_token", float('nan'))
            values.append(f"{v:>8.4f}")
        label = exp.replace("_solver", "").replace("qwen1.5b_rzero_", "")
        print(f"{label:<45} " + " ".join(values))

    # Save
    out_path = args.output or f"{STORAGE_PATH}/analysis/epiplexity_results.json"
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)

    serializable = {}
    for exp in all_results:
        serializable[exp] = {}
        for it, result in all_results[exp].items():
            serializable[exp][str(it)] = result

    with open(out_path, "w") as f:
        json.dump(serializable, f, indent=2)
    print(f"\nResults saved to: {out_path}")


if __name__ == "__main__":
    main()
