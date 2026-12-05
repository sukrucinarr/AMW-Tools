"""
Free-form Question Generator with RM-based verification.

Generates math word problems where:
1. The proposer outputs question + step-by-step solution + boxed answer
2. A calibrated reward model verifies correctness
3. No structural annotations required

Drop-in replacement for question_generate_dag.py.

Usage:
    python question_generate/question_generate_freeform.py \
        --model Qwen/Qwen3-4B \
        --num_samples 500 \
        --save_name my_experiment \
        --suffix 0
"""

import os
import sys

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
HF_CACHE = f"{STORAGE_PATH}/hf_cache"
os.environ.setdefault("HF_HOME", HF_CACHE)
os.environ.setdefault("HF_HUB_CACHE", f"{HF_CACHE}/hub")
os.environ.setdefault("HF_DATASETS_CACHE", f"{HF_CACHE}/datasets")
os.environ.setdefault("TRANSFORMERS_CACHE", f"{HF_CACHE}/transformers")

import vllm
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
import argparse
from typing import List, Optional, Dict, Any
import json
import regex as re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from verl.utils.vocab_constraint import get_allowed_tokens, ensure_special_tokens, ensure_format_tokens, VocabDropout
from verl.utils.diversity_controller import DiversityController, ControllerConfig

RM_MODEL_PATH = os.getenv(
    "RM_MODEL_PATH",
    f"{STORAGE_PATH}/models/Skywork-Reward-V2-Llama-3.2-3B",
)
RM_THRESHOLD = float(os.getenv("RM_THRESHOLD", "4.91"))

_QGEN_PROMPT_VARIANT = os.getenv("QGEN_PROMPT", "math").strip().lower()

_FREEFORM_MATH_PROMPT = """Generate a math word problem and solve it step by step.

Your output MUST follow this exact format:

<question>
[Your word problem text. Create a realistic scenario with specific numbers.]
</question>

[Show your step-by-step solution here. Work through each calculation clearly.]

The final answer is \\boxed{ANSWER}.

RULES:
1. Create a realistic word problem with a specific scenario
2. Use 2-5 arithmetic steps involving +, -, *, or /
3. All values should be positive integers
4. Show clear step-by-step reasoning in the solution
5. Put the final numeric answer inside \\boxed{}

Now generate a new, original problem:"""

_FREEFORM_GENERAL_PROMPT = """Generate a new, challenging reasoning problem and solve it step by step.

Your output MUST follow this exact format:

<question>
[Your problem statement. Pose a self-contained question with a definite correct answer.]
</question>

[Show your step-by-step reasoning here.]

The final answer is \\boxed{ANSWER}.

RULES:
1. The problem can come from any reasoning domain, including but not limited to: logical reasoning, commonsense reasoning, science (physics, chemistry, biology), reading comprehension, math, history, geography, and ethics.
2. Vary the domain across problems; avoid clustering in any single field.
3. The answer must be short, definite, and verifiable (a word, phrase, number, letter choice, or short list).
4. Aim for a difficulty such that fewer than 30% of advanced high-school students could solve it.
5. Show clear step-by-step reasoning in the solution.
6. Put the final answer inside \\boxed{}.

Now generate a new, original problem:"""

FREEFORM_PROMPT = _FREEFORM_GENERAL_PROMPT if _QGEN_PROMPT_VARIANT == "general" else _FREEFORM_MATH_PROMPT
_FREEFORM_SYSTEM_MSG = (
    "You are a helpful assistant that generates and solves challenging reasoning problems "
    "across diverse domains (logic, commonsense, science, reading, history, math, etc.)."
    if _QGEN_PROMPT_VARIANT == "general"
    else "You are a helpful assistant that generates and solves math word problems."
)


def extract_question(text: str) -> Optional[str]:
    match = re.search(r'<question>(.*?)</question>', text, re.DOTALL)
    return match.group(1).strip() if match else None


def extract_answer(text: str) -> Optional[str]:
    r"""Extract answer from \boxed{...} or <answer>...</answer>."""
    match = re.search(r'\\boxed\{([^}]+)\}', text)
    if match:
        return match.group(1).strip()
    match = re.search(r'<answer>(.*?)</answer>', text, re.DOTALL)
    return match.group(1).strip() if match else None


def extract_solution(text: str) -> str:
    match = re.search(r'</question>(.*)', text, re.DOTALL)
    return match.group(1).strip() if match else text


def load_rm(device: str = "cuda"):
    """Load the Skywork reward model. Returns (None, None) if unavailable."""
    if not os.path.isdir(RM_MODEL_PATH):
        print(f"[RM] Model not found at {RM_MODEL_PATH}, skipping RM verification")
        return None, None
    print(f"[RM] Loading from {RM_MODEL_PATH}")
    tokenizer = AutoTokenizer.from_pretrained(RM_MODEL_PATH)
    model = AutoModelForSequenceClassification.from_pretrained(
        RM_MODEL_PATH,
        torch_dtype=torch.bfloat16,
        device_map=device,
        num_labels=1,
    )
    model.eval()
    print(f"[RM] Loaded. Threshold = {RM_THRESHOLD}")
    return model, tokenizer


def score_with_rm(rm_model, rm_tokenizer, question: str, solution: str) -> float:
    conv = [
        {"role": "user", "content": question},
        {"role": "assistant", "content": solution},
    ]
    text = rm_tokenizer.apply_chat_template(conv, tokenize=False)
    if rm_tokenizer.bos_token and text.startswith(rm_tokenizer.bos_token):
        text = text[len(rm_tokenizer.bos_token):]

    inputs = rm_tokenizer(
        text, return_tensors="pt", truncation=True, max_length=4096
    ).to(rm_model.device)

    with torch.no_grad():
        return rm_model(**inputs).logits[0][0].item()


def process_response(response: str, rm_model, rm_tokenizer) -> Dict[str, Any]:
    """
    Process a proposer response: extract fields, verify with RM.
    """
    result = {
        "question": "",
        "answer": None,
        "score": -1,
        "verified": False,
        "verification_reason": "unknown",
        "rm_score": None,
        "full_response": response,
    }

    question = extract_question(response)
    if not question:
        result["verification_reason"] = "no_question_tags"
        return result
    result["question"] = question

    answer = extract_answer(response)
    if not answer:
        result["verification_reason"] = "no_boxed_answer"
        return result
    result["answer"] = answer

    solution = extract_solution(response)
    if rm_model is not None:
        rm_score = score_with_rm(rm_model, rm_tokenizer, question, solution)
        result["rm_score"] = rm_score
        if rm_score < RM_THRESHOLD:
            result["verification_reason"] = f"rm_below_threshold ({rm_score:.2f} < {RM_THRESHOLD})"
            return result
        result["verification_reason"] = "rm_accepted"
    else:
        result["rm_score"] = 0.0
        result["verification_reason"] = "format_only (no RM)"

    result["verified"] = True
    result["score"] = 0

    return result


def main(args):
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token_id = tokenizer.eos_token_id

    model = vllm.LLM(
        model=args.model,
        tokenizer=args.model,
        seed=int(args.suffix),
        gpu_memory_utilization=args.gpu_memory_utilization,
    )

    # Load RM on same GPU after vLLM is initialized
    rm_model, rm_tokenizer = load_rm()

    chat = [
        {"role": "system", "content": _FREEFORM_SYSTEM_MSG},
        {"role": "user",   "content": FREEFORM_PROMPT}
    ]

    if tokenizer.chat_template:
        prompt = tokenizer.apply_chat_template(
            chat,
            tokenize=False,
            add_generation_prompt=True,
            add_special_tokens=True,
        )
    else:
        prompt = "system: " + chat[0]["content"] + '\n' + "user: " + chat[1]["content"]

    diversity_controller = None
    if args.use_diversity_controller:
        config = ControllerConfig(
            buffer_size=args.diversity_buffer_size,
            k_p=args.diversity_kp,
            min_ratio=args.diversity_min_ratio,
            max_ratio=args.diversity_max_ratio,
            warmup_batches=args.diversity_warmup_batches,
        )
        diversity_controller = DiversityController(tokenizer, config)
        print(f"Diversity Controller enabled: k_p={config.k_p}, "
              f"min_ratio={config.min_ratio}, max_ratio={config.max_ratio}")

    base_sampling_kwargs = {
        "max_tokens": 4096,
        "temperature": args.temperature,
        "top_p": 0.95,
        "n": 1,
        "stop_token_ids": [tokenizer.eos_token_id],
    }

    if args.vocab_method != "none" and not args.use_diversity_controller:
        allowed_tokens = get_allowed_tokens(
            tokenizer=tokenizer,
            method=args.vocab_method,
            ratio=args.vocab_ratio,
            iteration=args.vocab_iteration,
            total_iterations=args.vocab_total_iterations,
            seed=args.vocab_seed,
        )
        if allowed_tokens is not None:
            allowed_tokens = ensure_special_tokens(allowed_tokens, tokenizer)
            allowed_tokens = ensure_format_tokens(allowed_tokens, tokenizer)
            base_sampling_kwargs["allowed_token_ids"] = allowed_tokens
            print(f"Static vocab constraint: method={args.vocab_method}, "
                  f"allowed {len(allowed_tokens)}/{tokenizer.vocab_size} tokens")

    results = []

    if diversity_controller:
        batch_size = args.diversity_batch_size
        num_batches = (args.num_samples + batch_size - 1) // batch_size

        for batch_idx in range(num_batches):
            batch_start = batch_idx * batch_size
            batch_end = min(batch_start + batch_size, args.num_samples)
            current_batch_size = batch_end - batch_start

            sampling_kwargs = base_sampling_kwargs.copy()
            allowed_tokens = diversity_controller.get_allowed_tokens()
            if allowed_tokens is not None:
                sampling_kwargs["allowed_token_ids"] = allowed_tokens

            sample_params = vllm.SamplingParams(**sampling_kwargs)
            completions = model.generate([prompt] * current_batch_size, sampling_params=sample_params)

            generated_texts = []
            for completion in completions:
                response = completion.outputs[0].text
                generated_texts.append(response)
                result = process_response(response, rm_model, rm_tokenizer)
                results.append(result)

            diversity_controller.observe(generated_texts)
            new_ratio = diversity_controller.step()

            state = diversity_controller.get_state()
            target_str = f"{state['target_compression']:.3f}" if state['target_compression'] else 'warmup'
            print(f"Batch {batch_idx+1}/{num_batches}: "
                  f"compression={state['compression_ratio']:.3f}, "
                  f"target={target_str}, "
                  f"vocab_ratio={state['vocab_ratio']:.2f}")

        history_path = f"{STORAGE_PATH}/generated_question/{args.save_name}_{args.suffix}_diversity_history.json"
        diversity_controller.save_history(history_path)
        print(f"Diversity history saved to: {history_path}")

    elif args.vocab_method in ("rotating", "vocab_dropout"):
        alpha_end = args.vocab_alpha_end if args.vocab_alpha_end >= 0 else None
        vdropout = VocabDropout(
            tokenizer,
            alpha=args.vocab_ratio,
            seed=args.vocab_seed,
            alpha_end=alpha_end,
            current_iteration=args.vocab_iteration,
            total_iterations=args.vocab_total_iterations,
        )
        batch_size = getattr(args, 'diversity_batch_size', 256)
        num_batches = (args.num_samples + batch_size - 1) // batch_size

        for batch_idx in range(num_batches):
            batch_start = batch_idx * batch_size
            batch_end = min(batch_start + batch_size, args.num_samples)
            current_batch_size = batch_end - batch_start

            sampling_kwargs = base_sampling_kwargs.copy()
            allowed_tokens = vdropout.get_allowed_tokens()
            allowed_tokens = ensure_special_tokens(allowed_tokens, tokenizer)
            allowed_tokens = ensure_format_tokens(allowed_tokens, tokenizer)
            sampling_kwargs["allowed_token_ids"] = allowed_tokens

            sample_params = vllm.SamplingParams(**sampling_kwargs)
            completions = model.generate([prompt] * current_batch_size, sampling_params=sample_params)

            for completion in completions:
                response = completion.outputs[0].text
                result = process_response(response, rm_model, rm_tokenizer)
                results.append(result)

            state = vdropout.get_state()
            print(f"Batch {batch_idx+1}/{num_batches}: "
                  f"vocab dropout batch={state['batch_count']}, "
                  f"allowed={len(allowed_tokens)} tokens (alpha={state['alpha']})")

    else:
        sample_params = vllm.SamplingParams(**base_sampling_kwargs)
        completions = model.generate([prompt] * args.num_samples, sampling_params=sample_params)

        for completion in completions:
            response = completion.outputs[0].text
            result = process_response(response, rm_model, rm_tokenizer)
            results.append(result)

    n_verified = sum(1 for r in results if r.get("verified", False))
    n_total = len(results)
    print(f"\nVerification: {n_verified}/{n_total} valid ({100*n_verified/n_total:.1f}%)")

    valid_results = [r for r in results if r.get("verified", False)]
    if valid_results:
        rm_scores = [r["rm_score"] for r in valid_results if r.get("rm_score") is not None]
        if rm_scores and rm_scores[0] != 0.0:
            print(f"RM scores (verified): mean={sum(rm_scores)/len(rm_scores):.2f}, "
                  f"min={min(rm_scores):.2f}, max={max(rm_scores):.2f}")

    output_path = f"{STORAGE_PATH}/generated_question/{args.save_name}_{args.suffix}.json"
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(results, f, indent=4)

    print(f"\nGenerated {len(results)} questions, saved to {output_path}")

    if valid_results:
        ex = valid_results[0]
        print(f"\nExample valid problem:")
        print(f"  Question: {ex['question'][:100]}...")
        print(f"  Answer: {ex['answer']}")
        print(f"  RM Score: {ex['rm_score']:.2f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Free-form question generator with RM verification")
    parser.add_argument("--model", type=str, default="Qwen/Qwen3-4B")
    parser.add_argument("--num_samples", type=int, default=1250)
    parser.add_argument("--suffix", type=str, default="0")
    parser.add_argument("--save_name", type=str, default="freeform_questions")

    parser.add_argument("--temperature", type=float, default=1.0,
                        help="Sampling temperature for curriculum generation (default 1.0). "
                             "Used as the temperature-noise comparator to vocab dropout.")
    parser.add_argument("--vocab_method", type=str, default="none",
                        choices=["none", "topk", "random", "adaptive", "usage_adaptive",
                                 "rotating", "vocab_dropout"])
    parser.add_argument("--vocab_ratio", type=float, default=1.0)
    parser.add_argument("--vocab_alpha_end", type=float, default=-1.0,
                        help="Target alpha for linear annealing (-1 = static, no annealing)")
    parser.add_argument("--vocab_iteration", type=int, default=0)
    parser.add_argument("--vocab_total_iterations", type=int, default=5)
    parser.add_argument("--vocab_seed", type=int, default=42)

    parser.add_argument("--gpu_memory_utilization", type=float, default=0.85)

    parser.add_argument("--use_diversity_controller", action="store_true")
    parser.add_argument("--diversity_buffer_size", type=int, default=50)
    parser.add_argument("--diversity_kp", type=float, default=2.0)
    parser.add_argument("--diversity_min_ratio", type=float, default=0.3)
    parser.add_argument("--diversity_max_ratio", type=float, default=1.0)
    parser.add_argument("--diversity_warmup_batches", type=int, default=2)
    parser.add_argument("--diversity_batch_size", type=int, default=256)

    args = parser.parse_args()
    main(args)
