import math
import vllm
import argparse
import evaluation.datasets_loader as datasets_loader
from transformers import AutoTokenizer
import json
import os

STORAGE_PATH = os.getenv("STORAGE_PATH")


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased estimator of pass@k (Chen et al., 2021 Codex paper)."""
    if n - c < k:
        return 1.0
    return 1.0 - math.prod((n - c - i) / (n - i) for i in range(k))


def main(args):
    print("STORAGE_PATH")
    print(STORAGE_PATH)
    print(args.model, args.dataset)
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    model = vllm.LLM(
        model=args.model,
        tokenizer=args.model,
        gpu_memory_utilization=float(os.getenv("GPU_MEM_UTIL", "0.6"))
    )

    n_samples = args.n
    if n_samples > 1:
        sample_params = vllm.SamplingParams(
            max_tokens=4096,
            temperature=args.temperature,
            top_p=0.95,
            n=n_samples,
            stop_token_ids=[tokenizer.eos_token_id],
        )
    else:
        sample_params = vllm.SamplingParams(
            max_tokens=4096,
            temperature=0.0,
            stop_token_ids=[tokenizer.eos_token_id],
        )

    handler = datasets_loader.get_dataset_handler(args.dataset, args.name)
    questions, answers = handler.load_data()
    chats = [[{"role": "system", "content": "Please reason step by step, and put your final answer within \\boxed{}."},
              {"role": "user", "content": question}] for question in questions]
    if tokenizer.chat_template:
        prompts = [tokenizer.apply_chat_template(chat, tokenize=False, add_generation_prompt=True, add_special_tokens=True) for chat in chats]
    else:
        prompts = ["system: " + chat[0]["content"] + '\n' + "user: " + chat[1]["content"] + '\nPlease reason step by step, and put your final answer within \\boxed{}.' for chat in chats]

    completions = model.generate(prompts, sampling_params=sample_params, use_tqdm=True)

    if n_samples == 1:
        responses = [c.outputs[0].text for c in completions]
        scores, average_score = handler.get_score(responses, answers)
        results = [{"question": q, "answer": a, "response": r, "score": s}
                   for q, a, r, s in zip(questions, answers, responses, scores)]
        print(f"Pass@1: {average_score:.4f}")
        results.append({"average_score": average_score})
    else:
        results = []
        pass_at_k_scores = {k: [] for k in args.pass_k}

        for q, a, completion in zip(questions, answers, completions):
            sample_responses = [out.text for out in completion.outputs]
            sample_scores = []
            for r in sample_responses:
                sample_scores.append(1 if handler.compare_answer(r, a) else 0)

            n_correct = sum(sample_scores)
            entry = {
                "question": q,
                "answer": a,
                "n_samples": len(sample_responses),
                "n_correct": n_correct,
                "best_response": sample_responses[sample_scores.index(1)] if n_correct > 0 else sample_responses[0],
            }
            for k in args.pass_k:
                pk = pass_at_k(len(sample_responses), n_correct, k)
                entry[f"pass@{k}"] = pk
                pass_at_k_scores[k].append(pk)
            results.append(entry)

        summary = {}
        for k in args.pass_k:
            avg = sum(pass_at_k_scores[k]) / len(pass_at_k_scores[k])
            summary[f"pass@{k}"] = avg
            print(f"Pass@{k}: {avg:.4f}")
        summary["average_score"] = summary.get("pass@1", summary.get(f"pass@{args.pass_k[0]}"))
        results.append(summary)

    suffix = f"_{args.dataset}" if n_samples == 1 else f"_{args.dataset}_n{n_samples}"
    eval_dir = f"{STORAGE_PATH}/evaluation/{args.model.replace('/', '_')}"
    os.makedirs(eval_dir, exist_ok=True)
    out_path = f"{eval_dir}/results{suffix}.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=4)
    print(f"Results saved to {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default="Qwen/Qwen3-4B")
    parser.add_argument("--dataset", type=str, default="math")
    parser.add_argument("--name", type=str, default=None)
    parser.add_argument("--n", type=int, default=1,
                        help="Number of samples per question (1=greedy pass@1)")
    parser.add_argument("--temperature", type=float, default=0.7,
                        help="Sampling temperature (used when n>1)")
    parser.add_argument("--pass_k", type=int, nargs="+", default=[1, 4, 16],
                        help="Which pass@k values to compute")
    args = parser.parse_args()
    main(args)