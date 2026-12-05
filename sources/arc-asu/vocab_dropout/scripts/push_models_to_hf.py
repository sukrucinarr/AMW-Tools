import os
import glob
from huggingface_hub import HfApi

# HF_TOKEN is read from the environment by huggingface_hub
api = HfApi()

STORAGE_PATH = os.getenv("STORAGE_PATH", "./rzero_artifacts")
MODELS_DIR = os.path.join(STORAGE_PATH, "models")
NAMESPACE = os.getenv("HUGGINGFACENAME")
if not NAMESPACE:
    raise SystemExit("HUGGINGFACENAME is not set (your HuggingFace username or org)")

def push_models():
    model_dirs = glob.glob(os.path.join(MODELS_DIR, "qwen1.5b_rzero_*"))
    
    for model_dir in model_dirs:
        model_name = os.path.basename(model_dir)
        step_file = os.path.join(model_dir, "latest_global_step.txt")
        
        if not os.path.exists(step_file):
            print(f"Skipping {model_name}: No latest_global_step.txt found")
            continue
            
        with open(step_file, "r") as f:
            step = f.read().strip()
            
        hf_dir = os.path.join(model_dir, f"global_step_{step}", "actor", "huggingface")
        
        if not os.path.exists(hf_dir):
            print(f"Skipping {model_name}: Huggingface directory not found at {hf_dir}")
            continue
            
        repo_id = f"{NAMESPACE}/{model_name}"
        print(f"Pushing {model_name} (step {step}) to {repo_id}...", flush=True)
        
        try:
            # Create repo if it doesn't exist
            api.create_repo(repo_id=repo_id, exist_ok=True, repo_type="model")
            
            # Upload the directory
            api.upload_folder(
                folder_path=hf_dir,
                repo_id=repo_id,
                repo_type="model",
            )
            print(f"Successfully pushed {model_name}", flush=True)
        except Exception as e:
            print(f"Error pushing {model_name}: {e}", flush=True)

if __name__ == "__main__":
    push_models()
