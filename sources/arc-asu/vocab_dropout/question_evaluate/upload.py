import json
import huggingface_hub
from datasets import Dataset, DatasetDict
from huggingface_hub import login
import argparse
import json
import os
STORAGE_PATH = os.getenv("STORAGE_PATH")
HUGGINGFACENAME = os.getenv("HUGGINGFACENAME")
if not STORAGE_PATH:
    raise SystemExit("STORAGE_PATH is not set")
if not HUGGINGFACENAME:
    raise SystemExit("HUGGINGFACENAME is not set (your HuggingFace username or org)")
token = os.environ.get('HF_TOKEN')
if not token:
    raise SystemExit("HF_TOKEN is not set")
login(token=token)
parser = argparse.ArgumentParser()
parser.add_argument("--repo_name", type=str, default="")
parser.add_argument("--max_score", type=float, default=0.7)
parser.add_argument("--min_score", type=float, default=0.3)
parser.add_argument("--experiment_name", type=str, default="Qwen_Qwen3-4B-Base_all")
parser.add_argument("--num_shards", type=int, default=1, help="Number of result shards to load (default: 1 for 2-GPU setup)")
args = parser.parse_args()

datas= []
for i in range(args.num_shards):
    try:
        with open(f'{STORAGE_PATH}/generated_question/{args.experiment_name}_{i}_results.json', 'r') as f:
            data = json.load(f)
            datas.extend(data)
    except:
        print(f"File {args.experiment_name}_{i}_results.json not found")
        continue


scores = [data['score'] for data in datas]
#  print the distribution of scores
import matplotlib.pyplot as plt
plt.hist(scores, bins=11)
plt.savefig('scores_distribution.png')

#count the number  of score between 0.2 and 0.8 
if not args.repo_name == "":
    def normalize_answer(val):
        """Convert numeric or string answers to clean string."""
        if isinstance(val, (int, float)):
            return str(int(val)) if isinstance(val, float) and val == int(val) else str(val)
        return str(val) if val else ""

    filtered_datas = []
    for data in datas:
        if data['score'] < args.min_score or data['score'] > args.max_score:
            continue
        answer = data.get('ground_truth') or data.get('answer')
        answer_str = normalize_answer(answer)
        if answer_str in ('', 'None', 'null'):
            continue
        filtered_datas.append({
            'problem': data['question'],
            'answer': answer_str,
            'score': data['score'],
        })
    print(len(filtered_datas))
    train_dataset = Dataset.from_list(filtered_datas)
    dataset_dict = {"train": train_dataset}
    config_name = f"{args.experiment_name}"
    dataset = DatasetDict(dataset_dict)
    dataset.push_to_hub(f"{HUGGINGFACENAME}/{args.repo_name}",private=False,config_name=config_name)







