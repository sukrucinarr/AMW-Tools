"""Gutenberg anti-slop DPO — the de-slop pass that produced Ozan-v1-12B.

A LoRA DPO pass (TRL DPOTrainer, 4-bit QLoRA) over the SFT-merged model, preferring
real public-domain book prose (chosen) over AI prose (rejected). This is the step that
removes the residual slop left after SFT. 200 steps was the measured sweet spot; training
further put slop back.

Runs on a CUDA GPU (we used a single A100), NOT locally. Usage:
  python train/dpo_gutenberg.py --model ./ozan_sft_merged --out ./ozan_dpo
where --model is the SFT LoRA adapter merged down to 16-bit.
"""
import argparse
import torch
from datasets import load_dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import LoraConfig
from trl import DPOTrainer, DPOConfig

MAX_LEN, MAX_PROMPT = 2048, 1024


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="SFT model merged to 16-bit (HF dir)")
    ap.add_argument("--out", default="./ozan_dpo")
    ap.add_argument("--dataset", default="sam-paech/gutenbergs_1_2_3_4-antislop-dpo")
    ap.add_argument("--steps", type=int, default=200)    # measured de-slop sweet spot
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--lr", type=float, default=8e-6)
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.model)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    tok.truncation_side = "left"
    tok.padding_side = "left"

    ds = load_dataset(args.dataset, split="train")
    ds = ds.remove_columns([c for c in ds.column_names if c not in ("chosen", "rejected")])

    def fits(ex):
        try:
            return (len(tok.apply_chat_template(ex["chosen"], tokenize=True)) <= MAX_LEN
                    and len(tok.apply_chat_template(ex["rejected"], tokenize=True)) <= MAX_LEN)
        except Exception:
            return False
    ds = ds.filter(fits, num_proc=4)
    print(f"[data] {len(ds)} preference pairs after length filter", flush=True)

    bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                             bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, quantization_config=bnb, device_map={"": 0}, attn_implementation="sdpa")

    peft_cfg = LoraConfig(
        r=64, lora_alpha=128, lora_dropout=0.05, task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])

    cfg = DPOConfig(
        output_dir=args.out, per_device_train_batch_size=1, gradient_accumulation_steps=8,
        learning_rate=args.lr, beta=args.beta, max_steps=args.steps,
        logging_steps=10, save_steps=100, save_strategy="steps", save_total_limit=4,
        optim="paged_adamw_8bit", max_length=MAX_LEN, max_prompt_length=MAX_PROMPT,
        bf16=True, lr_scheduler_type="cosine", warmup_ratio=0.1,
        gradient_checkpointing=True, report_to="none")

    trainer = DPOTrainer(model=model, args=cfg, train_dataset=ds, processing_class=tok, peft_config=peft_cfg)
    print(f"[dpo] steps/epoch: {len(trainer.get_train_dataloader())}", flush=True)
    trainer.train()
    print(f"[done] DPO adapter saved -> {args.out}", flush=True)


if __name__ == "__main__":
    main()
