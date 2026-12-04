"""
Dataset utilities for video understanding evaluation

This module contains:
- EvalDataset: Dataset class for loading various video QA benchmarks
- format_question: Format questions based on dataset type
- extract_answer: Extract answers from model responses
- mlvu_task_to_group: map MLVU JSON task stems to Holistic / Single / Multi (evaluation reporting)
"""

import os
import json
import re
import warnings
import torch
from datasets import DatasetDict, concatenate_datasets, load_dataset


def _mlvu_option_list(data: dict):
    """MLVU JSONs vary: some use 'candidates', others 'options' or 'choices'."""
    for key in ("candidates", "options", "choices"):
        val = data.get(key)
        if isinstance(val, list) and len(val) > 0:
            return val
    return None


def _mlvu_question_text(data: dict) -> str:
    return str(data.get("question") or data.get("query") or data.get("Question") or "")


# MLVU dev JSON stems come from filenames like `1_plotQA.json` -> `plotQA` (see _load_mlvu_format).
# The benchmark describes three macro skills (holistic vs single-detail vs multi-detail). This table
# is the single source of truth for paper-style breakdown; extend aliases below if new stems appear.
MLVU_TASK_TO_DETAIL_GROUP = {
    # Holistic: global plot, summary, thematic reasoning
    "plotQA": "Holistic",
    "summary": "Holistic",
    "topic_reasoning": "Holistic",
    # Single-detail: one moment / one count / one anomaly / ego view
    "needle": "Single",
    "ego": "Single",
    "count": "Single",
    "anomaly_reco": "Single",
    # Multi-detail: ordering and cross-segment understanding
    "order": "Multi",
    "sub_scene": "Multi",
    # Optional stems (some releases / test splits); adjust if your json/ uses different names
    "sports_QA": "Single",
    "tutorial_QA": "Multi",
}

_MLVU_TASK_STEM_ALIASES = {
    "plotqa": "plotQA",
    "topicreasoning": "topic_reasoning",
    "anomaly": "anomaly_reco",
    "anomalyreco": "anomaly_reco",
    "anomaly_reconstruction": "anomaly_reco",
    "subscene": "sub_scene",
    "sportsqa": "sports_QA",
    "tutorialqa": "tutorial_QA",
}


def mlvu_task_to_group(task_type):
    """
    Map an MLVU task stem to 'Holistic', 'Single', or 'Multi'.

    Returns:
        One of {'Holistic','Single','Multi'} if recognized, else None (count as unmapped in eval).
    """
    if task_type is None:
        return None
    key = str(task_type).strip()
    if key in MLVU_TASK_TO_DETAIL_GROUP:
        return MLVU_TASK_TO_DETAIL_GROUP[key]
    alias = _MLVU_TASK_STEM_ALIASES.get(key.lower().replace("-", "_"))
    if alias and alias in MLVU_TASK_TO_DETAIL_GROUP:
        return MLVU_TASK_TO_DETAIL_GROUP[alias]
    return None


class EvalDataset(torch.utils.data.IterableDataset):
    """Dataset for video understanding evaluation"""

    VIDEO_FORMATS = [".mp4", ".avi", ".mov", ".mkv"]

    def __init__(self, data_path: str, dataset: str) -> None:
        super(EvalDataset, self).__init__()
        self.data_path = data_path
        self.dataset = dataset
        self.data = self._load_data()
    
    def _load_data(self):
        """Load dataset based on dataset name"""
        if self.dataset == "videomme":
            return self._load_videomme()
        elif "mlvu" in self.dataset or "sample" in self.dataset:
            return self._load_mlvu_format("json")
        elif "lvb" in self.dataset:
            return self._load_lvb()
        elif self.dataset == "egoschema":
            return self._load_egoschema()
        else:
            raise NotImplementedError(f"Dataset not available: {self.dataset}. Choose from {{videomme, mlvu, egoschema, lvb, sample}}")
    
    def _load_videomme(self):
        """Load VideoMME dataset metadata from Hugging Face; local files under data_path."""
        try:
            raw = load_dataset("lmms-lab/Video-MME", "videomme")
        except Exception:
            raw = load_dataset("lmms-lab/Video-MME")
        if isinstance(raw, DatasetDict):
            if "test" in raw:
                data_list = raw["test"]
            elif len(raw) == 1:
                sub = next(iter(raw.values()))
                if isinstance(sub, DatasetDict):
                    data_list = sub["test"] if "test" in sub else next(iter(sub.values()))
                else:
                    data_list = sub
            else:
                data_list = concatenate_datasets([raw[k] for k in raw])
        else:
            data_list = raw

        results = []
        skipped_missing = 0
        n_rows = len(data_list)
        for item in data_list:
            url = item.get("url") or ""
            if isinstance(url, str) and "watch?v=" in url:
                video_ytid = url.split("watch?v=")[-1].split("&")[0]
            else:
                video_ytid = None
                for k in ("videoID", "video_id", "videoId"):
                    if item.get(k) is not None:
                        video_ytid = str(item[k])
                        break
                if video_ytid is None:
                    video_ytid = url.rstrip("/").split("/")[-1] if isinstance(url, str) else ""
            video_path = self._resolve_benchmark_video_file(video_ytid)
            if video_path is None:
                skipped_missing += 1
                continue

            results.append({
                "questions": item["question"],
                "video": video_path,
                "subtitle": self._resolve_benchmark_subtitle_file(video_ytid),
                "video_name": video_ytid,
                "answer": item["answer"],
                "duration": item["duration"],
                "task_type": item["task_type"],
                "choices": item["options"],
            })

        if not results:
            raise FileNotFoundError(
                f"VideoMME: no video files found under {self.data_path!r}. "
                f"Tried subdirs 'video', 'videos', 'data', and the dataset root with extensions {self.VIDEO_FORMATS}. "
                f"Hugging Face split has {n_rows} rows; all {skipped_missing} were missing on disk. "
                "Download or sync the official Video-MME video pack to that tree, or set VIDEOMME_DATA_PATH / OVU_DATA_PATH "
                "to the directory that contains the mp4 files."
            )
        if skipped_missing:
            warnings.warn(
                f"VideoMME: skipped {skipped_missing} samples with no matching video file; "
                f"evaluating {len(results)} samples.",
                UserWarning,
                stacklevel=2,
            )
        return results
    
    def _load_mlvu_format(self, json_name):
        """Load MLVU-format datasets (MLVU, sample)"""
        json_folder_path = os.path.join(self.data_path, json_name)
        json_files = [f for f in os.listdir(json_folder_path) if f.endswith('.json')]
        
        data_list = {}
        for json_file in json_files:
            task_name = re.sub(r'^\d+_(.+)\.json$', r'\1', json_file)
            data_list[task_name] = (
                f"{json_name}/{json_file}",
                f"video/{json_file.replace('.json', '')}",
            )
        
        results = []
        for task_name, (json_path, video_folder) in data_list.items():
            with open(os.path.join(self.data_path, json_path), "r") as f:
                json_data = json.load(f)
            
            for data in json_data:
                if not isinstance(data, dict):
                    continue
                vid = data.get("video")
                if not vid:
                    continue
                question, answer = self._qa_template(data)
                opts = _mlvu_option_list(data)
                results.append({
                    "task_type": task_name,
                    "video": os.path.join(self.data_path, video_folder, vid),
                    "video_name": vid,
                    "questions": _mlvu_question_text(data),
                    "prompt": question,
                    "answer": answer,
                    "duration": data.get("duration"),
                    "choices": opts if opts is not None else "",
                })
        
        return results
    
    def _load_lvb(self):
        """Load LongVideoBench dataset"""
        json_name = "wo_subtitle"
        json_folder_path = os.path.join(self.data_path, json_name)
        json_files = [f for f in os.listdir(json_folder_path) if f.endswith('.json')]
        
        data_list = {}
        for json_file in json_files:
            task_name = re.sub(r'^\d+_(.+)\.json$', r'\1', json_file)
            data_list[task_name] = (
                f"{json_name}/{json_file}",
                f"video/{json_file.replace('.json', '')}",
            )
        
        results = []
        for task_name, (json_path, video_folder) in data_list.items():
            with open(os.path.join(self.data_path, json_path), "r") as f:
                json_data = json.load(f)
            
            for data in json_data:
                question, _ = self._qa_template(data, abcd=False)
                results.append({
                    "task_type": task_name[:-5],  # Remove suffix
                    "video": os.path.join(self.data_path, "video", data["video"]),
                    "video_name": data["video"],
                    "questions": data["question"],
                    "prompt": question,
                    "answer": data["answer"],
                    "duration": data["duration"],
                    "choices": data["candidates"]
                })
        
        return results

    def _resolve_benchmark_video_file(self, stem: str):
        """Resolve ``stem`` to an existing file under ``data_path``.

        Tries ``video/``, ``videos/``, ``data/`` (common Video-MME layout), then the dataset root.
        """
        for sub in ("video", "videos", "data"):
            for fmt in self.VIDEO_FORMATS:
                path = os.path.join(self.data_path, sub, f"{stem}{fmt}")
                if os.path.isfile(path):
                    return path
        for fmt in self.VIDEO_FORMATS:
            path = os.path.join(self.data_path, f"{stem}{fmt}")
            if os.path.isfile(path):
                return path
        return None

    def _resolve_benchmark_subtitle_file(self, stem: str) -> str:
        """Prefer an existing ``.srt`` under ``subtitle/`` or ``subtitles/``; else default path."""
        for sub in ("subtitle", "subtitles"):
            path = os.path.join(self.data_path, sub, f"{stem}.srt")
            if os.path.isfile(path):
                return path
        return os.path.join(self.data_path, "subtitle", f"{stem}.srt")
    
    def _load_egoschema(self):
        """Load EgoSchema dataset"""
        answer_list = json.load(open(os.path.join(self.data_path, "subset_answers.json"), "r"))
        questions_list = json.load(open(os.path.join(self.data_path, "questions.json"), "r"))
        
        questions_dict = {q["q_uid"]: q for q in questions_list}
        answer_map = {0: 'A', 1: 'B', 2: 'C', 3: 'D', 4: 'E'}
        
        results = []
        skipped_missing = 0
        for key, answer in answer_list.items():
            data = questions_dict[key]
            options = [data[f"option {i}"] for i in range(5)]
            prompt = (
                f"Question: {data['question']}\nOptions:\n"
                f"(A) {options[0]}\n(B) {options[1]}\n(C) {options[2]}\n(D) {options[3]}\n(E) {options[4]}\n"
                "Respond with only the letter (A, B, C, D or E) of the correct option."
            )
            video_path = self._resolve_benchmark_video_file(key)
            if video_path is None:
                skipped_missing += 1
                continue
            results.append({
                "video": video_path,
                "video_name": key,
                "questions": data["question"],
                "prompt": prompt,
                "answer": answer_map.get(answer),
                "choices": ", ".join(f"{i}.{opt}" for i, opt in enumerate(options)),
                "duration": None,
                "task_type": None,
            })

        if not results:
            raise FileNotFoundError(
                f"EgoSchema: no video files found under {self.data_path!r}. "
                f"Tried subdirs 'video', 'videos', 'data', and the dataset root with extensions {self.VIDEO_FORMATS}. "
                f"subset_answers.json lists {len(answer_list)} items; all {skipped_missing} were missing on disk. "
                "Sync the EgoSchema video corpus to that tree or set EGOSCHEMA_DATA_PATH / OVU_DATA_PATH. "
                "If videos exist but decord fails, set FORCE_QWENVL_VIDEO_READER=torchcodec (with torchcodec installed) "
                "or use a torchvision build that provides torchvision.io.read_video (e.g. with PyAV)."
            )
        if skipped_missing:
            warnings.warn(
                f"EgoSchema: skipped {skipped_missing} samples with no matching video file; "
                f"evaluating {len(results)} samples.",
                UserWarning,
                stacklevel=2,
            )
        return results
    
    def _qa_template(self, data, abcd=True):
        """Generate QA template for MLVU-style datasets (MC or open-ended)."""
        qtext = _mlvu_question_text(data)
        opts = _mlvu_option_list(data)
        gt = data.get("answer")

        if opts is None:
            question = (
                f"Question: {qtext}\n"
                "Answer concisely with the correct value (e.g. number or short phrase).\n"
            )
            out_ans = "" if gt is None else str(gt)
            return question.rstrip(), out_ans

        question = f"Question: {qtext}\nOptions:\n"
        answer_idx = -1
        n = len(opts)
        for idx, candidate in enumerate(opts):
            letter = chr(ord("A") + idx) if idx < 26 else "?"
            question += f"({letter}) {candidate}\n"
            if candidate == gt or str(candidate) == str(gt):
                answer_idx = idx

        if answer_idx < 0 and gt is not None:
            if isinstance(gt, str) and len(gt) == 1 and "A" <= gt.upper() <= "Z":
                answer_idx = ord(gt.upper()) - ord("A")
            elif isinstance(gt, int) and 0 <= gt < n:
                answer_idx = gt

        last = chr(ord("A") + min(n - 1, 25))
        if abcd:
            question += f"Respond with only the letter (A–{last}) of the correct option.\n"
        else:
            question += "Please answer with the letter for the correct option.\n"

        if answer_idx < 0 or not (0 <= answer_idx < n):
            return question.rstrip(), str(gt) if gt is not None else "A"
        return question.rstrip(), chr(ord("A") + answer_idx)

    def __len__(self) -> int:
        return len(self.data)

    def __iter__(self):
        return iter(self.data)

    def __getitem__(self, i):
        return self.data[i]


def format_question(data_item, dataset_name):
    """
    Format question based on dataset type
    
    Args:
        data_item: Single data item from dataset
        dataset_name: Name of the dataset
        
    Returns:
        Formatted question string
    """
    if dataset_name == "videomme":
        q = data_item["questions"]
        ops = data_item["choices"]
        instruct = f"Question: {q}\nOptions:\n"
        for op in ops:
            instruct += f"{op}\n"
        instruct += "Respond with only the letter (A, B, C, or D) of the correct option.\n"
        return instruct.rstrip()
    
    elif "mlvu" in dataset_name or dataset_name == "egoschema" or "lvb" in dataset_name:
        return data_item["prompt"]
    
    elif "sample" in dataset_name:
        return data_item["questions"] + " Respond with which option is the correct answer and explain why it is the correct answer."
    
    else:
        raise NotImplementedError(f"Question formatting not implemented for dataset: {dataset_name}")


def extract_answer(response, dataset_name):
    """
    Extract answer from model response based on dataset format
    
    Args:
        response: Raw model response
        dataset_name: Name of the dataset
        
    Returns:
        Extracted answer letter, number string, or short free-form (MLVU open-ended)
    """
    response = response.replace("Answer", "")

    if "ego" in dataset_name or "lvb" in dataset_name:
        letters = ["A", "B", "C", "D", "E"]
        matches = re.findall(r"[\(\ ]*[A-E][\)\ ]*", response)
        pred_token = matches[0].strip().strip("()") if matches else None
        if pred_token in letters:
            return letters[letters.index(pred_token)]
        return None

    if "mlvu" in dataset_name:
        letters = [chr(65 + i) for i in range(8)]
        matches = re.findall(r"[\(\ \[]*([A-Ha-h])[\)\.\ \]]*", response)
        pred_token = matches[0].strip().strip("()").upper() if matches else None
        if pred_token in letters:
            return pred_token
        m = re.search(r"-?\d+(?:\.\d+)?", response.replace(",", ""))
        if m:
            return m.group(0)
        return response.strip().replace("\n", " ")[:256]

    letters = ["A", "B", "C", "D"]
    matches = re.findall(r"[\(\ \[]*([A-D])[\)\.\ \]]*", response)
    pred_token = matches[0].strip().strip("()") if matches else None
    if pred_token in letters:
        return letters[letters.index(pred_token)]
    return None


def _first_existing_dir(*candidates):
    for p in candidates:
        if p and os.path.isdir(p):
            return p
    return None


def _resolve_mlvu_root():
    """Return first path that looks like MLVU root (contains json/)."""
    for p in (
        os.environ.get("MLVU_DATA_PATH"),
        "/datasets/Video-LLM-Eval/MLVU/MLVU",
        "/datasets/Video-LLM-Eval/MLVU",
    ):
        if p and os.path.isdir(os.path.join(p, "json")):
            return p
    return None


def get_default_data_path(dataset_name):
    """
    Get default data path for a dataset.
    MLVU: env MLVU_DATA_PATH, then common shared paths (e.g. Video-LLM-Eval layout).
    """
    if "mlvu" in dataset_name or "sample" in dataset_name:
        found = _resolve_mlvu_root()
        if found:
            return found

    default_paths = {
        "mlvu": None,
        "ego": os.environ.get("EGOSCHEMA_DATA_PATH", "your egoschema directory"),
        "mme": os.environ.get("VIDEOMME_DATA_PATH", "your videomme directory"),
        "lvb": os.environ.get("LVB_DATA_PATH", "your longvideobench directory"),
        "sample": "sample",
    }

    for key, path in default_paths.items():
        if key in dataset_name:
            if path is not None:
                return path
            break

    raise ValueError(
        f"No default data_path for {dataset_name!r}. "
        f"Pass --data_path or set MLVU_DATA_PATH to the MLVU root "
        f"(directory containing json/ and video/)."
    )
