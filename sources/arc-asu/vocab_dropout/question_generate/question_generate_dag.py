"""
DAG-based Question Generator

Generates math word problems where:
1. The proposer outputs question + DAG structure (no answer needed)
2. We compute the answer from the structure
3. This eliminates LLM math errors and enables arbitrary complexity

Usage:
    python question_generate_dag.py \
        --model Qwen/Qwen3-4B \
        --num_samples 500 \
        --save_name my_experiment \
        --suffix 0
"""

import vllm
import torch
from transformers import AutoTokenizer
import argparse
from typing import List, Optional, Dict, Any
import json
import regex as re
import os
import sys

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from verl.utils.vocab_constraint import get_allowed_tokens, ensure_special_tokens, ensure_format_tokens
from verl.utils.diversity_controller import DiversityController, ControllerConfig
from examples.reward_function.dag_evaluator import (
    extract_dag_structure,
    evaluate_structure,
    compute_complexity,
    verify_and_compute,
)

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")


# Load DAG prompt from file or use inline
DAG_PROMPT = """Generate a math word problem with a computation structure.

Your output MUST follow this exact format:

<question>
[Your word problem text. Create a realistic scenario with specific numbers.
DO NOT include the answer in the question.]
</question>
<structure>
{
  "vars": {
    "variable_name": value_or_expression,
    ...
  },
  "query": "variable_to_solve_for"
}
</structure>

RULES:
1. Each variable is either a NUMBER (positive integer) or an EXPRESSION
2. Expressions can reference ONLY earlier-defined variables
3. Allowed operations: +, -, *, / and parentheses
4. All numeric values must be positive integers
5. The "query" must be a defined variable name
6. DO NOT compute or state the answer - we compute it from your structure
7. Variable names should be descriptive (use underscores, e.g., apples_sold)
8. Include at least one multiplication or division for interesting problems
9. Use 3-6 variables for good complexity

GOOD EXAMPLE:
<question>
A farmer has 5 fields. Each field contains 12 apple trees. 
After a storm, 8 trees were damaged and removed.
How many apple trees does the farmer have now?
</question>
<structure>
{
  "vars": {
    "fields": 5,
    "trees_per_field": 12,
    "initial_trees": "fields * trees_per_field",
    "damaged": 8,
    "remaining_trees": "initial_trees - damaged"
  },
  "query": "remaining_trees"
}
</structure>

EXAMPLE WITH DIVISION:
<question>
A bakery made 144 cookies. They pack the cookies equally into 12 boxes.
A customer buys 3 boxes. How many cookies did the customer get?
</question>
<structure>
{
  "vars": {
    "total_cookies": 144,
    "num_boxes": 12,
    "cookies_per_box": "total_cookies / num_boxes",
    "boxes_bought": 3,
    "cookies_bought": "cookies_per_box * boxes_bought"
  },
  "query": "cookies_bought"
}
</structure>

Now generate a new, original problem:"""


def extract_question(text: str) -> Optional[str]:
    """Extract question from <question>...</question> tags."""
    match = re.search(r'<question>(.*?)</question>', text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return None


def process_response(response: str) -> Dict[str, Any]:
    """
    Process a proposer response and extract/compute all fields.
    
    Returns a dict with:
    - question: The extracted question text
    - answer: The computed answer (from structure evaluation)
    - verified: Whether the structure is valid
    - verification_reason: Why verification passed/failed
    - structure: The parsed structure dict
    - complexity: Complexity metrics
    - full_response: Original response
    """
    result = {
        "question": "",
        "answer": None,
        "score": -1,
        "verified": False,
        "verification_reason": "unknown",
        "structure": None,
        "complexity": None,
        "full_response": response,
    }
    
    # Extract question
    question = extract_question(response)
    if not question:
        result["verification_reason"] = "no_question_tags"
        return result
    result["question"] = question
    
    # Extract and evaluate structure
    structure = extract_dag_structure(response)
    if structure is None:
        result["verification_reason"] = "no_structure_tags"
        return result
    result["structure"] = structure
    
    # Compute complexity
    result["complexity"] = compute_complexity(structure)
    
    # Evaluate structure to get answer
    is_valid, answer, reason = evaluate_structure(structure)
    result["verification_reason"] = reason
    
    if not is_valid:
        result["verified"] = False
        return result
    
    result["verified"] = True
    result["answer"] = answer
    result["score"] = 0  # Valid problem, ready for solver evaluation
    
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
    )
    
    # Build chat prompt
    chat = [
        {
            "role": "system",
            "content": "You are a helpful assistant that generates math word problems with structured computation graphs."
        },
        {
            "role": "user",
            "content": DAG_PROMPT
        }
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
    
    # Apply static vocabulary constraints if specified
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
            allowed_tokens = ensure_special_tokens(allowed_tokens, tokenizer)
            allowed_tokens = ensure_format_tokens(allowed_tokens, tokenizer)
            base_sampling_kwargs["allowed_token_ids"] = allowed_tokens
            print(f"Static vocab constraint: method={args.vocab_method}, "
                  f"allowed {len(allowed_tokens)}/{tokenizer.vocab_size} tokens")
    
    results = []
    
    # Generate with diversity controller (batched)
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
                
                # Process with DAG evaluator
                result = process_response(response)
                results.append(result)
            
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
        # Standard single-batch generation
        sample_params = vllm.SamplingParams(**base_sampling_kwargs)
        completions = model.generate([prompt] * args.num_samples, sampling_params=sample_params)
        
        for completion in completions:
            response = completion.outputs[0].text
            result = process_response(response)
            results.append(result)
    
    # Print verification summary
    n_verified = sum(1 for r in results if r.get("verified", False))
    n_total = len(results)
    print(f"\nVerification: {n_verified}/{n_total} valid ({100*n_verified/n_total:.1f}%)")
    
    # Print complexity summary
    valid_results = [r for r in results if r.get("verified", False)]
    if valid_results:
        avg_ops = sum(r.get("complexity", {}).get("num_ops", 0) for r in valid_results) / len(valid_results)
        has_mult = sum(1 for r in valid_results if r.get("complexity", {}).get("has_multiplication", False))
        has_div = sum(1 for r in valid_results if r.get("complexity", {}).get("has_division", False))
        print(f"Complexity: avg_ops={avg_ops:.1f}, has_mult={has_mult}, has_div={has_div}")
    
    # Save results
    output_path = f"{STORAGE_PATH}/generated_question/{args.save_name}_{args.suffix}.json"
    with open(output_path, "w") as f:
        json.dump(results, f, indent=4)
    
    print(f"\nGenerated {len(results)} questions, saved to {output_path}")
    
    # Show example
    if valid_results:
        ex = valid_results[0]
        print(f"\nExample valid problem:")
        print(f"  Question: {ex['question'][:100]}...")
        print(f"  Answer: {ex['answer']}")
        print(f"  Complexity: {ex['complexity']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DAG-based question generator")
    parser.add_argument("--model", type=str, default="Qwen/Qwen3-4B")
    parser.add_argument("--num_samples", type=int, default=1250)
    parser.add_argument("--suffix", type=str, default="0")
    parser.add_argument("--save_name", type=str, default="dag_questions")
    
    # Vocabulary constraint arguments
    parser.add_argument("--vocab_method", type=str, default="none",
                       choices=["none", "topk", "random", "adaptive", "usage_adaptive",
                                "rotating", "vocab_dropout"])
    parser.add_argument("--vocab_ratio", type=float, default=1.0)
    parser.add_argument("--vocab_iteration", type=int, default=0)
    parser.add_argument("--vocab_total_iterations", type=int, default=5)
    parser.add_argument("--vocab_seed", type=int, default=42)
    
    # Diversity controller arguments
    parser.add_argument("--use_diversity_controller", action="store_true")
    parser.add_argument("--diversity_buffer_size", type=int, default=50)
    parser.add_argument("--diversity_kp", type=float, default=2.0)
    parser.add_argument("--diversity_min_ratio", type=float, default=0.3)
    parser.add_argument("--diversity_max_ratio", type=float, default=1.0)
    parser.add_argument("--diversity_warmup_batches", type=int, default=2)
    parser.add_argument("--diversity_batch_size", type=int, default=256)
    
    args = parser.parse_args()
    main(args)
