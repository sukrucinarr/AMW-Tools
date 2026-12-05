"""QLoRA SFT — inject our 17k low-slop creative data into Mistral-Nemo-Instruct-2407.

Magnum-style data injection on an instruct base (native `[INST]`, clean eos `</s>`).
Completion-only loss: train on the assistant turn only. Mistral `[INST]` has no system
role, so any system message is folded into the first user message.

Key reproducibility detail (a bug we hit and fixed): right-truncation at max_length can
chop the assistant turn's eos off long examples, which teaches non-termination (run-ons /
loops). So we MEASURE the over-length rate and FILTER over-length examples out (with a small
margin) so every kept completion keeps its eos, then PREFLIGHT-verify it on a strided sample
before spending any GPU.

Runs on a CUDA GPU (we used a single A100), NOT locally. Usage:
  DATA=./data/train.jsonl OUT=./ozan_sft python train/sft_instruct.py
Records are ChatML-native: {"messages":[{role,content}], ...}.
"""
import os
import torch
from datasets import load_dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTTrainer, SFTConfig, DataCollatorForCompletionOnlyLM
from peft import LoraConfig

MODEL = "mistralai/Mistral-Nemo-Instruct-2407"
OUT = os.environ.get("OUT", "./ozan_sft")
DATA = os.environ.get("DATA", "./data/train.jsonl")
MAXLEN = 4096               # most of our examples fit; longer get filtered out (rare)
RESP_TEMPLATE = "[/INST]"   # Mistral response marker -> mask everything before it

tok = AutoTokenizer.from_pretrained(MODEL)
if tok.pad_token is None:
    tok.pad_token = tok.unk_token if tok.unk_token else tok.eos_token
tok.padding_side = "right"   # SFT = right padding
print("eos:", tok.eos_token, tok.eos_token_id, "pad:", tok.pad_token, tok.pad_token_id, flush=True)


def to_text(ex):
    msgs = ex["messages"]
    sysmsg, conv = "", []
    for m in msgs:
        if m["role"] == "system":
            sysmsg = m["content"]
        else:
            conv.append({"role": m["role"], "content": m["content"]})
    if sysmsg and conv and conv[0]["role"] == "user":
        conv[0]["content"] = sysmsg + "\n\n" + conv[0]["content"]
    try:
        return {"text": tok.apply_chat_template(conv, tokenize=False)}
    except Exception:
        return {"text": ""}   # malformed (non-alternating roles) -> dropped below


ds = load_dataset("json", data_files=DATA, split="train")
ds = ds.map(to_text, remove_columns=ds.column_names, num_proc=4)
nbad = sum(1 for t in ds["text"] if not t)
if nbad:
    print(f"DROPPED {nbad} malformed (non-alternating roles)", flush=True)
    ds = ds.filter(lambda ex: bool(ex["text"]), num_proc=4)
n0 = len(ds)

# MEASURE truncation rate @ MAXLEN, then FILTER over-length so NO completion is truncated.
# text already contains the special tokens as literal strings -> add_special_tokens=False (no double-BOS).
def _ntok(ex):
    return {"ntok": len(tok(ex["text"], add_special_tokens=False)["input_ids"])}
ds = ds.map(_ntok, num_proc=4)
# Safety margin: SFTTrainer may prepend its own BOS, so an example measured at exactly MAXLEN
# could become MAXLEN+1 and lose its last token (eos) to right-truncation. Filter with a cushion.
FILT = MAXLEN - 16
over = sum(1 for n in ds["ntok"] if n > MAXLEN)
band = sum(1 for n in ds["ntok"] if FILT < n <= MAXLEN)
print(f"TRUNCATION-RATE @ {MAXLEN}: {over}/{n0} over-length = {100*over/n0:.1f}% "
      f"(would lose eos -> DROPPED); +{band} in the {FILT}-{MAXLEN} margin band also dropped for safety", flush=True)
ds = ds.filter(lambda ex: ex["ntok"] <= FILT, num_proc=4).remove_columns(["ntok"])
print(f"KEPT {len(ds)} examples <= {FILT} toks (every completion keeps its eos)", flush=True)
assert RESP_TEMPLATE in ds[0]["text"], "response template not found in formatted text!"

bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                         bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
model = AutoModelForCausalLM.from_pretrained(MODEL, quantization_config=bnb,
                                             device_map={"": 0}, attn_implementation="sdpa")
peft_cfg = LoraConfig(r=32, lora_alpha=32, lora_dropout=0.05, task_type="CAUSAL_LM",
                      target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
collator = DataCollatorForCompletionOnlyLM(response_template=RESP_TEMPLATE, tokenizer=tok)

# PREFLIGHT: on a strided sample, tokenize exactly as SFTTrainer will (add_special_tokens + truncation)
# and PROVE every kept example (a) still ends with eos and (b) has >=1 trainable token after masking.
_eos = tok.eos_token_id
_step = max(1, len(ds) // 3000)
_chk = ds.select(range(0, len(ds), _step))
_bad_eos = _bad_mask = 0
for _ex in _chk:
    _ids = tok(_ex["text"], add_special_tokens=True, truncation=True, max_length=MAXLEN)["input_ids"]
    if _ids[-1] != _eos:
        _bad_eos += 1
    _b = collator([{"input_ids": _ids, "attention_mask": [1] * len(_ids)}])
    if int((_b["labels"][0] != -100).sum()) == 0:
        _bad_mask += 1
print(f"PREFLIGHT over {len(_chk)} (strided): eos-lost={_bad_eos}, fully-masked={_bad_mask} (both must be 0)", flush=True)
assert _bad_eos == 0 and _bad_mask == 0, "PREFLIGHT FAILED -> would truncate eos or train 0 tokens; fix before GPU spend"

args = SFTConfig(
    output_dir=OUT, per_device_train_batch_size=1, gradient_accumulation_steps=8,
    learning_rate=5e-5, num_train_epochs=2,        # cosine horizon = 2ep so early ckpts share ~peak LR
    logging_steps=20, save_strategy="steps", save_steps=50, save_total_limit=20,
    optim="paged_adamw_8bit", max_seq_length=MAXLEN, packing=False,
    bf16=True, lr_scheduler_type="cosine", warmup_ratio=0.03,
    gradient_checkpointing=True, report_to="none",
)
trainer = SFTTrainer(model=model, args=args, train_dataset=ds, peft_config=peft_cfg, data_collator=collator)
print("steps/epoch:", len(trainer.get_train_dataloader()), flush=True)

# Gauge-driven early stop: we saved every 50 steps, gauged checkpoints on a fixed prompt set,
# and stopped once the slop metric plateaued (the shipped SFT was checkpoint-2750).
_resume = os.environ.get("RESUME")
trainer.train(resume_from_checkpoint=_resume if _resume and os.path.isdir(_resume) else None)
trainer.save_model(OUT + "/final")
print("SFT_DONE", flush=True)
