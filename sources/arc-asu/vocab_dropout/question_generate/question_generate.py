import vllm
import torch
from transformers import AutoTokenizer
import argparse
from typing import List
from vllm.outputs import RequestOutput
from evaluation.datasets_loader import get_dataset_handler
import json
import regex as re
import os
import sys

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from verl.utils.vocab_constraint import get_allowed_tokens, ensure_special_tokens, ensure_format_tokens
from verl.utils.diversity_controller import DiversityController, ControllerConfig
from examples.reward_function.structure_verifier import verify_structure, extract_structure

STORAGE_PATH = os.getenv("STORAGE_PATH")

def extract_boxed(text):
    results, i = [], 0
    prefix = r'\boxed{'
    plen = len(prefix)

    while True:
        start = text.find(prefix, i)
        if start == -1:
            break   # no more \boxed{…}

        j = start + plen
        depth = 1
        while j < len(text) and depth:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
            j += 1

        results.append(text[start + plen : j - 1])
        i = j

    return results

def get_response_mask(response_ids, eos_token_id, dtype):
    batch_size, seq_len = response_ids.shape
    mask = torch.ones((batch_size, seq_len), dtype=dtype)
    for i in range(batch_size):
        for j in range(seq_len):
            if response_ids[i][j] == eos_token_id:
                mask[i][j:] = 0
                break
    return mask

def main(args):
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token_id = tokenizer.eos_token_id
    model = vllm.LLM(
        model=args.model,
        tokenizer=args.model,
        # gpu_memory_utilization=0.8,
        seed=int(args.suffix),
    )
    dataset_handler = get_dataset_handler("math")
    questions, answers = dataset_handler.load_data()
    question = questions[0]
    answer = answers[0]

    # QGEN_PROMPT env var toggles the seed-question prompt.
    #   "math"    (default) — structured math word problem with arithmetic <structure> annotation
    #   "general"           — domain-general reasoning problem, boxed answer, no math structure
    qgen_prompt_variant = os.getenv("QGEN_PROMPT", "math").strip().lower()

    if qgen_prompt_variant == "general":
        structured_prompt = """Generate a new, challenging reasoning problem.

Your output MUST follow this exact format:

<question>
[Your problem statement on one or more lines. Pose a self-contained question with a definite correct answer.]
</question>
\\boxed{[final answer]}

Requirements:
- The problem can come from any reasoning domain, including but not limited to: logical reasoning, commonsense reasoning, science (physics, chemistry, biology), reading comprehension, math, history, geography, and ethics.
- Vary the domain across problems; avoid clustering in any single field.
- The answer must be short, definite, and verifiable (a word, phrase, number, letter choice, or short list).
- Aim for a difficulty such that fewer than 30% of advanced high-school students could solve it.
- Avoid re-using textbook clichés or famous problems.

Example:
<question>
A man is looking at a photograph of someone. His friend asks who it is. He replies, "Brothers and sisters I have none, but that man's father is my father's son." Who is in the photograph?
</question>
\\boxed{his son}

Now generate a new, original problem:"""
        system_msg = (
            "You are a helpful assistant that generates challenging reasoning problems "
            "across diverse domains (logic, commonsense, science, reading, history, math, etc.)."
        )
    else:
        # Use structured format for verifiable math problem generation
        structured_prompt = """Generate a math word problem that requires multi-step arithmetic reasoning.

Your output MUST follow this exact format:

<question>
[Your problem text here. Create a realistic scenario with specific numbers.]
</question>
\\boxed{[final numerical answer]}
<structure>{"values": [list of numbers used], "ops": [list of operations in order], "result": [final answer]}</structure>

Requirements:
- The problem should involve 2-5 arithmetic operations (+, -, *, /)
- Values should be reasonable real-world numbers
- The structure must be mathematically correct: applying ops to values must equal result
- Operations are applied left-to-right: values[0] op[0] values[1] op[1] values[2] ...

Example:
<question>
A baker makes 24 cupcakes in the morning. She sells 15 cupcakes before lunch and bakes 18 more in the afternoon. How many cupcakes does she have now?
</question>
\\boxed{27}
<structure>{"values": [24, 15, 18], "ops": ["-", "+"], "result": 27}</structure>

Now generate a new, original problem:"""
        system_msg = "You are a helpful assistant that generates math word problems with structured annotations."

    chat = [
        {"role": "system", "content": system_msg},
        {"role": "user",   "content": structured_prompt}
    ]

    if tokenizer.chat_template:
        prompt = tokenizer.apply_chat_template(
            chat, 
            tokenize=False,
            add_generation_prompt=True, 
            add_special_tokens=True
        )
    else:
        prompt = "system: " + chat[0]["content"] + '\n' + "user: " + chat[1]["content"]
    
    # Initialize diversity controller if enabled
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
    
    # Build base sampling params
    base_sampling_kwargs = {
        "max_tokens": 4096,
        "temperature": 1.0,
        "top_p": 0.95,
        "n": 1,
        "stop_token_ids": [tokenizer.eos_token_id],
    }
    
    # Apply static vocabulary constraints if specified (and not using diversity controller)
    if args.vocab_method != "none" and not args.use_diversity_controller:
        allowed_tokens = get_allowed_tokens(
            tokenizer=tokenizer,
            method=args.vocab_method,
            ratio=args.vocab_ratio,
            iteration=args.vocab_iteration,
            total_iterations=args.vocab_total_iterations,
            seed=args.vocab_seed
        )
        if allowed_tokens is not None:
            # Ensure special tokens and critical format tokens are always allowed
            allowed_tokens = ensure_special_tokens(allowed_tokens, tokenizer)
            allowed_tokens = ensure_format_tokens(allowed_tokens, tokenizer)
            base_sampling_kwargs["allowed_token_ids"] = allowed_tokens
            print(f"Static vocab constraint: method={args.vocab_method}, "
                  f"allowed {len(allowed_tokens)}/{tokenizer.vocab_size} tokens")
    
    results = []
    
    # If using diversity controller, generate in batches
    if diversity_controller:
        batch_size = args.diversity_batch_size
        num_batches = (args.num_samples + batch_size - 1) // batch_size
        
        for batch_idx in range(num_batches):
            batch_start = batch_idx * batch_size
            batch_end = min(batch_start + batch_size, args.num_samples)
            current_batch_size = batch_end - batch_start
            
            # Get current constraint from controller
            sampling_kwargs = base_sampling_kwargs.copy()
            allowed_tokens = diversity_controller.get_allowed_tokens()
            if allowed_tokens is not None:
                sampling_kwargs["allowed_token_ids"] = allowed_tokens
            
            sample_params = vllm.SamplingParams(**sampling_kwargs)
            
            # Generate batch
            completions = model.generate([prompt] * current_batch_size, sampling_params=sample_params)
            
            # Collect generated texts for controller
            generated_texts = []
            
            for completion in completions:
                response = completion.outputs[0].text
                generated_texts.append(response)
                try:
                    questions_found = re.findall(r"<question>(.*?)</question>", response, re.DOTALL)
                    answers_found = extract_boxed(response)

                    if questions_found and answers_found:
                        q = questions_found[-1].strip()
                        a = answers_found[-1].strip()

                        if qgen_prompt_variant == "general":
                            # General (non-math) mode: no <structure> block to verify; trust the
                            # generation if both <question>...</question> and \boxed{...} parsed.
                            is_valid = True
                            reason = "general_no_structure_check"
                            structure_json = None
                        else:
                            # Verify structure
                            is_valid, reason = verify_structure(response, a)
                            structure_json = extract_structure(response)

                        results.append({
                            "question": q,
                            "answer": a,
                            "score": 0 if is_valid else -1,
                            "verified": is_valid,
                            "verification_reason": reason,
                            "structure": structure_json,
                            "full_response": response
                        })
                    else:
                        results.append({"question": response, "answer": "", "score": -1, "verified": False})
                except Exception as e:
                    results.append({"question": response, "answer": "", "score": -1, "verified": False, "error": str(e)})
            
            # Update diversity controller
            diversity_controller.observe(generated_texts)
            new_ratio = diversity_controller.step()
            
            state = diversity_controller.get_state()
            target_str = f"{state['target_compression']:.3f}" if state['target_compression'] else 'warmup'
            print(f"Batch {batch_idx+1}/{num_batches}: "
                  f"compression={state['compression_ratio']:.3f}, "
                  f"target={target_str}, "
                  f"vocab_ratio={state['vocab_ratio']:.2f}")
        
        # Save controller history
        history_path = f"{STORAGE_PATH}/generated_question/{args.save_name}_{args.suffix}_diversity_history.json"
        diversity_controller.save_history(history_path)
        print(f"Diversity history saved to: {history_path}")
    
    else:
        # Original single-batch generation
        sample_params = vllm.SamplingParams(**base_sampling_kwargs)
        completions = model.generate([prompt] * args.num_samples, sampling_params=sample_params)
        
        for completion in completions:
            response = completion.outputs[0].text
            try:
                questions_found = re.findall(r"<question>(.*?)</question>", response, re.DOTALL)
                answers_found = extract_boxed(response)

                if questions_found and answers_found:
                    q = questions_found[-1].strip()
                    a = answers_found[-1].strip()
                    
                    # Verify structure
                    is_valid, reason = verify_structure(response, a)
                    structure_json = extract_structure(response)
                    
                    results.append({
                        "question": q, 
                        "answer": a, 
                        "score": 0 if is_valid else -1,
                        "verified": is_valid,
                        "verification_reason": reason,
                        "structure": structure_json,
                        "full_response": response
                    })
                else:
                    results.append({"question": response, "answer": "", "score": -1, "verified": False})
            except Exception as e:
                results.append({"question": response, "answer": "", "score": -1, "verified": False, "error": str(e)})
    
    # Print verification summary
    n_verified = sum(1 for r in results if r.get("verified", False))
    n_total = len(results)
    print(f"Verification: {n_verified}/{n_total} valid ({100*n_verified/n_total:.1f}%)")
    
    with open(f"{STORAGE_PATH}/generated_question/{args.save_name}_{args.suffix}.json", "w") as f:
        json.dump(results, f, indent=4)
    
    print(f"Generated {len(results)} questions, saved to {args.save_name}_{args.suffix}.json")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default="Qwen/Qwen3-4B")
    parser.add_argument("--num_samples", type=int, default=1250, help="Number of samples to generate")
    parser.add_argument("--suffix", type=str, default="", help="Suffix to add to the output file")
    parser.add_argument("--save_name", type=str, default="", help="")
    # Vocabulary constraint arguments
    parser.add_argument("--vocab_method", type=str, default="none",
                       choices=["none", "topk", "random", "adaptive", "usage_adaptive",
                                "rotating", "vocab_dropout"],
                       help="Vocabulary constraint method")
    parser.add_argument("--vocab_ratio", type=float, default=1.0,
                       help="Fraction of vocabulary to allow (0.0-1.0)")
    parser.add_argument("--vocab_iteration", type=int, default=0,
                       help="Current iteration (for adaptive method)")
    parser.add_argument("--vocab_total_iterations", type=int, default=5,
                       help="Total iterations (for adaptive method)")
    parser.add_argument("--vocab_seed", type=int, default=42,
                       help="Random seed for vocab sampling")
    
    # Diversity controller arguments (adaptive, self-regulating)
    parser.add_argument("--use_diversity_controller", action="store_true",
                       help="Enable adaptive diversity controller (overrides static vocab methods)")
    parser.add_argument("--diversity_buffer_size", type=int, default=50,
                       help="Number of recent questions to track for compression ratio")
    parser.add_argument("--diversity_kp", type=float, default=2.0,
                       help="Proportional gain for diversity control (higher = more aggressive)")
    parser.add_argument("--diversity_min_ratio", type=float, default=0.3,
                       help="Minimum vocab ratio (tightest constraint)")
    parser.add_argument("--diversity_max_ratio", type=float, default=1.0,
                       help="Maximum vocab ratio (no constraint)")
    parser.add_argument("--diversity_warmup_batches", type=int, default=2,
                       help="Batches before starting control (to establish baseline)")
    parser.add_argument("--diversity_batch_size", type=int, default=256,
                       help="Batch size for generation (used with diversity controller)")
    
    args = parser.parse_args()

    main(args) 