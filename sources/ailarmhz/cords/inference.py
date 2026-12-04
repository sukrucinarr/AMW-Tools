"""
CoRDS inference entry point for streaming video understanding.

Block-wise vision encoding + KV-cache compression between blocks:
    Vision Tower (block of frames) -> Vision Tokens -> LLM Forward -> KV Compression

Supported models in this release: Qwen2-VL and Qwen2.5-VL.
"""

import os


def _default_hf_cache_off_home() -> None:
    """If HF cache env is unset, use SCRATCH or a repo-local dir (not ~/.cache) to avoid home quota errors."""
    if os.environ.get("HF_HOME") or os.environ.get("HF_HUB_CACHE"):
        return
    scratch = os.environ.get("SCRATCH")
    if scratch:
        base = os.path.join(scratch, ".cache", "huggingface")
    else:
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".hf_cache", "huggingface")
    os.environ.setdefault("HF_HOME", base)
    os.environ.setdefault("HF_HUB_CACHE", os.path.join(base, "hub"))


_default_hf_cache_off_home()

import json
import hashlib
import torch
import time
from tqdm import tqdm
from transformers import (
    Qwen2VLForConditionalGeneration,
    AutoProcessor,
    Qwen2_5_VLForConditionalGeneration,
)
try:
    from transformers import LlavaNextVideoForConditionalGeneration
except Exception:
    LlavaNextVideoForConditionalGeneration = None
from transformers import DynamicCache
from qwen_vl_utils import process_vision_info
import argparse

# Import utilities
from kvcache_utils import (
    build_resolved_kv_run_config,
    _is_bicriteria_method,
    is_cords_method,
    _is_direct_method,
    _is_orthbicrit_method,
    _is_probe_method,
    process_kv_cache,
)
from cascade import load_cascade_policy
from dataset_utils import (
    EvalDataset,
    format_question,
    extract_answer,
    get_default_data_path,
    mlvu_task_to_group,
)


class OfflineVideoEval:
    """
    Offline Video Understanding Evaluation
    
    Features:
    - Vision encoding and LLM block processing are integrated
    - Each block processes: raw pixels -> vision tower -> vision tokens -> LLM -> KV compression
    """
    
    # Class constants
    MAX_GEN_TOKENS = 300
    DEFAULT_EOS_TOKEN_ID = 151645
    DEFAULT_MAX_PIXELS = 128 * 28 * 28
    VIDEO_FORMATS = [".mp4", ".avi", ".mov", ".mkv"]
    
    def __init__(self, model_path, max_frames_num=32, block_size=-1, compress_frame_num=0, 
                 compression_method="uniform", tar_ratio=0.5, query_ratio=0.25, adaptive_pooling=False, 
                 load_dumped=False, per_frame=False, verbose=False,
                 coreset_num_iters=4, coreset_on_value=False, coreset_candidate_multiplier=1.5,
                 coreset_bicrit_alpha=0.5,
                 coreset_bicriteria_alpha=0.25, coreset_bicriteria_mode="mixed",
                 coreset_feature_mode="kv_joint", coreset_recent_aware=False,
                 coreset_recent_summary_k=-1, coreset_direct_trim_mode="farthest",
                 probe_mode="centroid", probe_feature_mode="kv_joint", num_probe_vectors=8,
                 coreset_orthbicrit_alpha=0.25, coreset_orthbicrit_beta=0.0,
                 coreset_orthbonus_lambda=0.25, coreset_orthbonus_eta=0.25,
                 coreset_orthbonus_mode="maxcos", coreset_orthbonus_beta=0.15,
                 coreset_orthbonus_prefilter_ratio=1.0, coreset_orthbonus_score_norm="minmax",
                 compression_layer_mode="bottom25", compression_layer_indices=None,
                 cascade_policy=None, mlvu_context_cap: bool = True):
        """
        Initialize OfflineVideoEval class for Qwen2VL inference on video benchmarks
        
        Args:
            model_path: Path to the Qwen2VL model
            max_frames_num: Maximum number of frames to sample from video
            block_size: Size of blocks for block processing (-1 for no blocking)
            compress_frame_num: Number of frames to compress in kv cache
            compression_method: Method for KV cache compression
            tar_ratio: Ratio for tar vs other methods
            query_ratio: Ratio of query frames for tar method
            adaptive_pooling: Whether to use adaptive pooling
            load_dumped: Whether to load dumped preprocessed inputs if available
            per_frame: Whether to select complete frames (for val_norm method)
        """
        self.model_path = model_path
        self.max_frames_num = max_frames_num
        self.block_size = block_size
        self.compress_frame_num = compress_frame_num
        self.compression_method = compression_method
        self.tar_ratio = tar_ratio
        self.query_ratio = query_ratio
        self.adaptive_pooling = adaptive_pooling
        self.load_dumped = load_dumped
        self.per_frame = per_frame
        self.model = None
        self.processor = None
        self.is_llava_next = ("llava" in str(self.model_path).lower())
        self.verbose = verbose
        self.coreset_num_iters = int(coreset_num_iters)
        self.coreset_on_value = bool(coreset_on_value)
        self.coreset_candidate_multiplier = float(coreset_candidate_multiplier)
        self.coreset_bicrit_alpha = float(coreset_bicrit_alpha)
        self.coreset_bicriteria_alpha = float(coreset_bicriteria_alpha)
        self.coreset_bicriteria_mode = str(coreset_bicriteria_mode)
        self.coreset_feature_mode = str(coreset_feature_mode)
        self.coreset_recent_aware = bool(coreset_recent_aware)
        self.coreset_recent_summary_k = int(coreset_recent_summary_k)
        self.coreset_direct_trim_mode = str(coreset_direct_trim_mode)
        self.probe_mode = str(probe_mode)
        self.probe_feature_mode = str(probe_feature_mode)
        self.num_probe_vectors = int(num_probe_vectors)
        self.coreset_orthbicrit_alpha = float(coreset_orthbicrit_alpha)
        self.coreset_orthbicrit_beta = float(coreset_orthbicrit_beta)
        self.coreset_orthbonus_lambda = float(coreset_orthbonus_lambda)
        self.coreset_orthbonus_eta = float(coreset_orthbonus_eta)
        self.coreset_orthbonus_mode = str(coreset_orthbonus_mode)
        self.coreset_orthbonus_beta = float(coreset_orthbonus_beta)
        self.coreset_orthbonus_prefilter_ratio = float(coreset_orthbonus_prefilter_ratio)
        self.coreset_orthbonus_score_norm = str(coreset_orthbonus_score_norm)
        self.compression_layer_mode = str(compression_layer_mode)
        self.compression_layer_indices = compression_layer_indices
        self.cascade_policy = cascade_policy
        self.mlvu_context_cap = bool(mlvu_context_cap)
        self._stream_grad_modules: dict = {}
        self._stream_question_embed = None
        
        # Initialize model
        self._initialize_model()
    
    def _print(self, message):
        if self.verbose:
            print(f">>> {message}", flush=True)

    def _initialize_model(self):
        """Initialize the Qwen2VL model and processor"""
        self._print("Loading Qwen2VL model...")
        if self.is_llava_next:
            if LlavaNextVideoForConditionalGeneration is None:
                raise ImportError(
                    "LlavaNextVideoForConditionalGeneration is unavailable in this transformers install. "
                    "Upgrade transformers to a version that includes LLaVA-NeXT-Video support."
                )
            self._print("Detected LLaVA-Next model path; using LlavaNextVideoForConditionalGeneration.")
            self.model = LlavaNextVideoForConditionalGeneration.from_pretrained(
                self.model_path,
                dtype=torch.bfloat16,
                attn_implementation="flash_attention_2",
            ).to("cuda")
            self.processor = AutoProcessor.from_pretrained(self.model_path)
            self._print("Model loaded successfully!")
            return
        if "2.5-vl" in self.model_path.lower():
            self.model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
                self.model_path, 
                dtype="auto", 
                # device_map="auto", 
                attn_implementation="flash_attention_2"
            ).to("cuda")
        else:
            self.model = Qwen2VLForConditionalGeneration.from_pretrained(
                self.model_path, 
                dtype="auto", 
                # device_map="auto", 
                attn_implementation="flash_attention_2"
            ).to("cuda")
        
        self.processor = AutoProcessor.from_pretrained(self.model_path)
        self._print("Model loaded successfully!")
    
    def load_dataset(self, dataset_name, data_path):
        """
        Load dataset using EvalDataset class
        
        Args:
            dataset_name: Name of dataset ('videomme', 'mlvu', 'lvb', 'egoschema')
            data_path: Path to dataset
            
        Returns:
            EvalDataset instance
        """
        if data_path is None:
            data_path = get_default_data_path(dataset_name)

        json_probe = os.path.join(data_path, "json")
        if ("mlvu" in dataset_name or "sample" in dataset_name) and not os.path.isdir(json_probe):
            raise FileNotFoundError(
                f"MLVU root not found or missing json/ subdirectory: {data_path!r}\n"
                f"  Pass --data_path /path/to/MLVU/MLVU (parent of json/ and video/) "
                f"or export MLVU_DATA_PATH=/path/to/MLVU/MLVU"
            )

        self._print(f"Loading dataset: {dataset_name} from {data_path}")
        dataset = EvalDataset(data_path=data_path, dataset=dataset_name)
        self._print(f"Dataset loaded: {len(dataset)} samples")
        
        return dataset
    
    def _get_dump_path(self, video_path, max_frames: int, max_pixels: int):
        """Generate dump path for preprocessed inputs (read-only MLVU trees use OVU_DUMP_DIR or SCRATCH)."""
        dump_path = video_path.replace("/MLVU/video/", "/MLVU/video_sampled_qwen_768/")
        for fmt in self.VIDEO_FORMATS:
            if dump_path.endswith(fmt):
                dump_path = dump_path.replace(fmt, ".pt")
                break
        else:
            if not dump_path.endswith(".pt"):
                dump_path = dump_path + ".pt"
        # Disambiguate cache by sampling budget (max_frames / max_pixels affect tensor shape).
        stem, ext = os.path.splitext(dump_path)
        dump_path = f"{stem}_f{max_frames}_p{max_pixels}{ext}"

        parent = os.path.dirname(dump_path)
        root = parent
        while root and not os.path.isdir(root):
            root = os.path.dirname(root)
        dataset_writable = bool(root and os.access(root, os.W_OK))

        if dataset_writable:
            return dump_path

        cache_root = os.environ.get("OVU_DUMP_DIR")
        if not cache_root:
            cache_root = os.path.join(os.environ.get("SCRATCH", os.getcwd()), "ovu_video_cache")
        key = f"{os.path.abspath(video_path)}|{max_frames}|{max_pixels}".encode()
        digest = hashlib.sha256(key).hexdigest()
        return os.path.join(cache_root, f"{digest}.pt")
    
    def _load_or_process_video(self, messages, text, dump_path, is_first_sample):
        """
        Load preprocessed video inputs or process from scratch
        
        Returns:
            Preprocessed inputs tensor
        """
        # Try loading cached inputs
        if self.load_dumped and os.path.exists(dump_path):
            if is_first_sample:
                self._print("Loading dumped preprocessed inputs...")
            start_time = time.time()
            try:
                inputs = torch.load(dump_path, weights_only=False).to(self.model.device)
                if is_first_sample:
                    self._print(f"Loaded dumped inputs in {time.time() - start_time:.4f}s")
                return inputs
            except Exception as e:
                # Recover from partially written/corrupted cache files instead of aborting the whole run.
                self._print(f"Failed to load cached video tensor ({e}); rebuilding cache for this sample.")
                try:
                    os.remove(dump_path)
                except OSError:
                    pass
        
        # Process video from scratch
        if is_first_sample:
            msg = "No dumped file found! Processing video..." if self.load_dumped else "Processing video from scratch..."
            self._print(msg)
        
        _, video = process_vision_info(messages)
        start_time = time.time()
        inputs = self.processor(
            text=[text],
            images=None,
            videos=video,
            padding=True,
            return_tensors="pt",
        )
        if is_first_sample:
            self._print(f"Processed video in {time.time() - start_time:.4f}s")
        
        # Save for future use if enabled
        if self.load_dumped:
            inputs["pixel_values_videos"] = inputs["pixel_values_videos"].half()
            try:
                os.makedirs(os.path.dirname(dump_path), exist_ok=True)
                torch.save(inputs.to("cpu"), dump_path)
            except OSError as e:
                self._print(f"Skipping video cache write ({e})")
        
        return inputs.to(self.model.device)

    def _max_allowed_prompt_length(self) -> int:
        """Prompt token budget so generate(max_new_tokens=MAX_GEN_TOKENS) stays within model context."""
        m = int(getattr(self.model.config, "max_position_embeddings", 32768))
        return max(4096, m - self.MAX_GEN_TOKENS - 256)

    def _prepare_qwen_video_input_once(
        self, video_path, question_text, is_first_sample, max_frames: int, max_pixels: int
    ):
        messages = [{
            "role": "user",
            "content": [
                {"type": "video", "video": video_path, "max_frames": max_frames, "max_pixels": max_pixels},
                {"type": "text", "text": question_text},
            ],
        }]
        text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        dump_path = self._get_dump_path(video_path, max_frames, max_pixels)
        inputs = self._load_or_process_video(messages, text, dump_path, is_first_sample)

        input_ids = self.processor.tokenizer(text, return_tensors="pt").input_ids.to(self.model.device)
        video_length = inputs["pixel_values_videos"].shape[0] // 4  # patch merger
        video_pad_tokens = torch.full(
            (video_length,), self.model.config.video_token_id, dtype=torch.long, device=self.model.device
        ).unsqueeze(0)

        vision_start_idx = (input_ids == self.model.config.vision_start_token_id).nonzero(as_tuple=True)[-1]
        vision_end_idx = (input_ids == self.model.config.vision_end_token_id).nonzero(as_tuple=True)[-1]

        inputs["input_ids"] = torch.cat(
            [input_ids[:, : vision_start_idx + 1], video_pad_tokens, input_ids[:, vision_end_idx:]], dim=-1
        )
        inputs["attention_mask"] = torch.ones(inputs["input_ids"].shape, device=self.model.device)

        if str(self.compression_method).startswith("coreset_stream"):
            self._stream_question_embed = self._mean_question_embedding(question_text)
        else:
            self._stream_question_embed = None

        return inputs

    def prepare_video_input(self, video_path, question_text, is_first_sample=False, enforce_context_cap=False):
        """
        Prepare video input for Qwen2VL model
        
        Args:
            video_path: Path to video file
            question_text: Question text to ask about the video
            is_first_sample: Whether this is the first sample (for logging)
            enforce_context_cap: If True (MLVU), reduce max_frames / max_pixels until prompt fits model context.
            
        Returns:
            Preprocessed inputs for the model
        """
        if self.is_llava_next:
            messages = [{
                "role": "user",
                "content": [
                    {"type": "video"},
                    {"type": "text", "text": question_text},
                ],
            }]
            text = self.processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            # Some LLaVA-Next chat templates (Mistral [INST] ...) silently drop the
            # {"type":"video"} placeholder. Inject the video token before the question if missing.
            video_tok = getattr(self.processor, "video_token", "<video>") or "<video>"
            if video_tok not in text:
                if "[INST]" in text:
                    text = text.replace("[INST] ", f"[INST] {video_tok}\n", 1)
                else:
                    text = f"{video_tok}\n{text}"
            if is_first_sample:
                self._print("Preparing LLaVA-Next video input...")
                self._print(f"Prompt template (first sample): {text!r}")
            # transformers' LlavaNextVideoProcessor uses torchvision.io.read_video when given
            # a path; that's gone in torchvision >= 0.20 builds without ffmpeg. Decode with
            # decord and hand the processor pre-sampled frames as np.ndarray[T,H,W,3].
            video_frames = self._decode_video_frames_uniform(video_path, int(self.max_frames_num))
            inputs = self.processor(
                text=[text],
                videos=[video_frames],
                padding=True,
                return_tensors="pt",
            )
            if str(self.compression_method).startswith("coreset_stream"):
                self._stream_question_embed = self._mean_question_embedding(question_text)
            else:
                self._stream_question_embed = None
            return inputs.to(self.model.device)

        limit = self._max_allowed_prompt_length()
        mf = int(self.max_frames_num)
        mp = int(self.DEFAULT_MAX_PIXELS)
        min_frames = 4
        min_pixels = 32 * 28 * 28

        if not enforce_context_cap:
            return self._prepare_qwen_video_input_once(video_path, question_text, is_first_sample, mf, mp)

        orig_mf, orig_mp = mf, mp
        last_len = None
        while True:
            inputs = self._prepare_qwen_video_input_once(video_path, question_text, is_first_sample, mf, mp)
            seq_len = int(inputs["input_ids"].shape[1])
            last_len = seq_len
            if seq_len <= limit:
                if (mf, mp) != (orig_mf, orig_mp):
                    print(
                        f"[mlvu context cap] seq_len {seq_len} <= {limit}: using max_frames={mf} max_pixels={mp} "
                        f"(requested {orig_mf}, {orig_mp})",
                        flush=True,
                    )
                return inputs
            if mf > min_frames:
                mf = max(mf // 2, min_frames)
                continue
            if mp > min_pixels:
                mp = max(mp // 2, min_pixels)
                continue
            print(
                f"[mlvu context cap] WARNING: seq_len={seq_len} still exceeds limit={limit} "
                f"at max_frames={mf} max_pixels={mp}; proceeding anyway",
                flush=True,
            )
            return inputs

    def _decode_video_frames_uniform(self, video_path: str, num_frames: int):
        import numpy as np
        from decord import VideoReader, cpu
        vr = VideoReader(video_path, ctx=cpu(0), num_threads=1)
        total = len(vr)
        n = max(1, min(int(num_frames), total))
        idx = np.linspace(0, total - 1, n).round().astype(int)
        frames = vr.get_batch(idx).asnumpy()  # (n, H, W, 3) uint8 RGB
        return frames

    def _mean_question_embedding(self, question_text: str):
        """Mean pooled token embedding of the question (for stream-style coreset target path)."""
        tok = self.processor.tokenizer(
            question_text,
            return_tensors="pt",
            add_special_tokens=False,
            truncation=True,
            max_length=512,
        )
        ids = tok["input_ids"].to(self.model.device)
        if ids.numel() == 0:
            return None
        emb = self.model.model.get_input_embeddings()(ids)
        return emb.float().mean(dim=1).squeeze(0)
    
    def generate(self, inputs):
        """
        Standard generation using model.generate (original approach)
        
        Args:
            inputs: Preprocessed inputs
            
        Returns:
            Generated response text
        """
        with torch.no_grad():
            inputs.pop("second_per_grid_ts", None) # for qwen2
            generated_ids = self.model.generate(**inputs, max_new_tokens=self.MAX_GEN_TOKENS)
            
            # Decode output (same as original code)
            if self.is_llava_next:
                prompt_len = inputs["input_ids"].shape[1]
                generated_ids_trimmed = generated_ids[:, prompt_len:]
                output_text = self.processor.batch_decode(
                    generated_ids_trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
                )
            else:
                generated_ids_trimmed = [
                    out_ids[len(in_ids) :] for in_ids, out_ids in zip(inputs.input_ids, generated_ids)
                ]
                output_text = self.processor.batch_decode(
                    generated_ids_trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
                )
            response = output_text[0]
        
        return response
    
    def _visual_encoding_block(self, pixel_values_videos, video_grid_thw, frame_start, frame_end, total_frames):
        """
        Perform visual encoding for a specific block of frames
        
        This function enables block-wise vision encoding.
        Instead of encoding all frames at once, we encode only a subset of frames.
        
        Args:
            pixel_values_videos: Full pixel values tensor [total_patches, patch_dim]
            video_grid_thw: Original video grid info [1, 3] = [frame_num, H, W]
            frame_start: Starting frame index for this block
            frame_end: Ending frame index for this block (exclusive)
            total_frames: Total number of frames in the video
            
        Returns:
            video_embeds: Vision embeddings for this block of frames
        """
        # Calculate patches per frame
        # pixel_values_videos shape: [total_patches, patch_dim]
        # where total_patches = frame_num * H_patches * W_patches (before patch merger)
        total_patches = pixel_values_videos.shape[0]
        patches_per_frame = total_patches // total_frames
        
        # Extract pixel values for this block
        patch_start = frame_start * patches_per_frame
        patch_end = frame_end * patches_per_frame
        block_pixel_values = pixel_values_videos[patch_start:patch_end]
        
        # Create block-specific video_grid_thw
        block_frame_num = frame_end - frame_start
        block_video_grid_thw = video_grid_thw.clone()
        block_video_grid_thw[0, 0] = block_frame_num  # Update frame count
        
        # Convert to model dtype
        block_pixel_values = block_pixel_values.type(self.model.dtype)
        
        # Run vision tower on this block
        with torch.inference_mode():
            video_embeds = self.model.get_video_features(
                block_pixel_values,
                video_grid_thw=block_video_grid_thw
            )
            # get_video_features returns a list, concatenate
            video_embeds = torch.cat(video_embeds, dim=0)
        
        return video_embeds
    
    def _block_wise_prefill(self, inputs, input_ids, past_key_values, system_size, inst_size, 
                             token_per_frame, vision_length, total_frames):
        """
        Perform block-wise prefill with integrated vision encoding
        
        Features:
        - Vision encoding happens within the block loop
        - Each iteration: extract frame pixels -> vision tower -> LLM forward -> KV compression
        
        Args:
            inputs: Original inputs containing pixel_values_videos and video_grid_thw
            input_ids: Input token IDs
            past_key_values: KV cache to update
            system_size: Size of system tokens
            inst_size: Size of instruction tokens
            token_per_frame: Number of tokens per frame (after patch merger)
            vision_length: Total vision token length
            total_frames: Total number of frames in the video
            
        Returns:
            tuple: (past_key_values, position_ids_full) - Updated KV cache and position IDs for generation
        """
        cur_frame = 0  # Track by frame index instead of token position
        
        # Get system token embeddings (these are text embeddings, processed once)
        system_input_ids = input_ids[:, :system_size]
        system_embeds = self.model.model.get_input_embeddings()(system_input_ids)
        
        # Get pixel values and grid info
        pixel_values_videos = inputs["pixel_values_videos"]
        video_grid_thw = inputs["video_grid_thw"]
        
        # Calculate position_ids for the full sequence (needed for 3D RoPE)
        position_ids_full, _ = self.model.model.get_rope_index(input_ids, video_grid_thw=video_grid_thw)
        
        # Store height_width for KV cache compression
        self.model.config.height_width = (
            position_ids_full[1, :, system_size:system_size + token_per_frame].max() - 
            position_ids_full[1, :, system_size:system_size + token_per_frame].min() + 1
        )
        
        # Calculate how many frames to process per block
        # Considering compression: actual new frames = block_size - compress_frame_num (except first block)
        
        while cur_frame < total_frames:
            # Calculate frame range for this block
            frame_start = cur_frame
            
            # Calculate how many frames can be processed in this block
            # For first block: full block_size frames
            # For subsequent blocks: block_size - compress_frame_num (since compress_frame_num frames are cached)
            if frame_start == 0:
                frames_in_block = min(self.block_size, total_frames)
            else:
                # Account for compressed frames in cache
                vis_cache_frames = self.compress_frame_num
                frames_in_block = min(self.block_size - vis_cache_frames, total_frames - frame_start)
            
            frame_end = frame_start + frames_in_block
            
            # Determine block type
            is_first_block = (frame_start == 0)
            is_last_block = (frame_end >= total_frames)
            
            # Step 1: Vision encoding for this block of frames
            block_video_embeds = self._visual_encoding_block(
                pixel_values_videos, video_grid_thw, 
                frame_start, frame_end, total_frames
            )
            block_video_embeds = block_video_embeds.to(system_embeds.device, system_embeds.dtype)
            
            # Step 2: Prepare inputs_embeds for this block
            if is_first_block:
                # First block: system tokens + vision tokens
                block_inputs_embeds = torch.cat([system_embeds, block_video_embeds.unsqueeze(0)], dim=1)
                # Calculate token range for position_ids
                token_start = 0
                token_end = system_size + frames_in_block * token_per_frame
            else:
                # Subsequent blocks: only vision tokens (system tokens are in cache)
                block_inputs_embeds = block_video_embeds.unsqueeze(0)
                # Token range for position_ids
                token_start = system_size + frame_start * token_per_frame
                token_end = system_size + frame_end * token_per_frame
            
            # Get position_ids for this block from the full position_ids
            position_ids = position_ids_full[:, :, token_start:token_end]
            
            # Step 3: LLM forward for this block
            with torch.inference_mode():
                outputs = self.model(
                    position_ids=position_ids,
                    past_key_values=past_key_values,
                    inputs_embeds=block_inputs_embeds,
                    use_cache=True
                )
            
            # Update cache
            past_key_values = outputs[1]
            
            # Step 4: KV cache compression for non-last blocks
            if not is_last_block:
                # Calculate remaining frames
                res_frame_num = total_frames - frame_end
                
                # Dynamic compression frame calculation
                if (self.compress_frame_num + res_frame_num) >= self.block_size:
                    compress_frame_num = self.compress_frame_num
                else:
                    compress_frame_num = self.block_size - res_frame_num
                
                # Apply KV cache compression
                past_key_values, _ = process_kv_cache(
                    past_key_values=past_key_values,
                    model=self.model,
                    system_size=system_size,
                    inst_size=inst_size,
                    token_per_frame=token_per_frame,
                    compress_frame_num=compress_frame_num,
                    method=self.compression_method,
                    tar_ratio=self.tar_ratio,
                    query_ratio=self.query_ratio,
                    adaptive_pooling=self.adaptive_pooling,
                    is_first_block=is_first_block,
                    is_last_block=is_last_block,
                    per_frame=self.per_frame,
                    stream_question_embed=self._stream_question_embed,
                    stream_modules=self._stream_grad_modules
                    if str(self.compression_method).startswith("coreset_stream")
                    else None,
                    coreset_num_iters=self.coreset_num_iters,
                    coreset_on_value=self.coreset_on_value,
                    coreset_candidate_multiplier=self.coreset_candidate_multiplier,
                    coreset_bicrit_alpha=self.coreset_bicrit_alpha,
                    coreset_feature_mode=self.coreset_feature_mode,
                    coreset_recent_aware=self.coreset_recent_aware,
                    coreset_recent_summary_k=self.coreset_recent_summary_k,
                    coreset_direct_trim_mode=self.coreset_direct_trim_mode,
                    coreset_bicriteria_alpha=self.coreset_bicriteria_alpha,
                    coreset_bicriteria_mode=self.coreset_bicriteria_mode,
                    probe_mode=self.probe_mode,
                    probe_feature_mode=self.probe_feature_mode,
                    num_probe_vectors=self.num_probe_vectors,
                    coreset_orthbicrit_alpha=self.coreset_orthbicrit_alpha,
                    coreset_orthbicrit_beta=self.coreset_orthbicrit_beta,
                    coreset_orthbonus_lambda=self.coreset_orthbonus_lambda,
                    coreset_orthbonus_eta=self.coreset_orthbonus_eta,
                    coreset_orthbonus_mode=self.coreset_orthbonus_mode,
                    coreset_orthbonus_beta=self.coreset_orthbonus_beta,
                    coreset_orthbonus_prefilter_ratio=self.coreset_orthbonus_prefilter_ratio,
                    coreset_orthbonus_score_norm=self.coreset_orthbonus_score_norm,
                    compression_layer_mode=self.compression_layer_mode,
                    compression_layer_indices=self.compression_layer_indices,
                    cascade_policy=self.cascade_policy,
                )
            
            # Move to next block
            cur_frame = frame_end
        
        # Return the last position for generation stage
        return past_key_values, position_ids_full
    
    def _generation_stage(self, inputs, past_key_values, position_ids_full):
        """
        Generation stage: generate tokens autoregressively after prefill
        
        Args:
            inputs: Original inputs (to get instruction tokens)
            past_key_values: KV cache after prefill
            position_ids_full: Position IDs from prefill
            
        Returns:
            Generated response text
        """
        input_ids = inputs["input_ids"]
        video_token_id = self.model.config.video_token_id
        mask_indices = (input_ids[0, :] == video_token_id).nonzero(as_tuple=True)[0]
        
        # Extract instruction part after vision tokens
        inst_start = mask_indices[-1] + 1
        post_input_ids = input_ids[:, inst_start:]
        input_len = post_input_ids.shape[-1]
        
        # Initialize for generation
        input_ids_save = post_input_ids
        input_ids_current = post_input_ids
        
        # Calculate 3D position ids starting from prefill end
        position_ids = torch.arange(input_len, device=input_ids_current.device).expand(input_ids_current.shape[0], -1)
        position_ids = (position_ids + position_ids_full[0, 0, -1] + 1).unsqueeze(0).expand(3, -1, -1)
        
        # Get EOS token ID once
        eos_token_id = getattr(self.processor.tokenizer, 'eos_token_id', self.DEFAULT_EOS_TOKEN_ID)
        
        # Generation loop
        for _ in range(self.MAX_GEN_TOKENS):
            with torch.no_grad():
                outputs = self.model(input_ids_current, past_key_values=past_key_values, position_ids=position_ids)
            
            past_key_values = outputs[1]
            next_token = outputs[0][:, -1, :].argmax(dim=-1).unsqueeze(1)
            
            input_ids_save = torch.cat([input_ids_save, next_token], dim=-1)
            input_ids_current = next_token
            position_ids = position_ids[:, :, -1:] + 1
            
            if next_token[0, -1] == eos_token_id:
                break
        
        # Decode generated tokens (excluding instruction)
        output_ids = input_ids_save[:, input_len:]
        return self.processor.tokenizer.decode(output_ids[0], skip_special_tokens=True, clean_up_tokenization_spaces=False)
    
    def _llava_next_video_token_id(self) -> int:
        cfg = self.model.config
        for k in ("video_token_index", "video_token_id"):
            v = getattr(cfg, k, None)
            if v is not None:
                return int(v)
        return int(self.processor.tokenizer.convert_tokens_to_ids("<video>"))

    def _block_wise_prefill_llava(self, inputs, past_key_values, system_size, inst_size,
                                   token_per_frame, total_frames):
        """LLaVA-Next-Video block-wise prefill with KV compression between blocks."""
        input_ids = inputs["input_ids"]
        pixel_values_videos = inputs["pixel_values_videos"]
        ln_model = self.model.model  # LlavaNextVideoModel
        text_emb = ln_model.get_input_embeddings()
        system_embeds = text_emb(input_ids[:, :system_size])

        cur_frame = 0
        while cur_frame < total_frames:
            frame_start = cur_frame
            if frame_start == 0:
                frames_in_block = min(self.block_size, total_frames)
            else:
                frames_in_block = min(self.block_size - self.compress_frame_num,
                                      total_frames - frame_start)
            frame_end = frame_start + frames_in_block
            is_first_block = (frame_start == 0)
            is_last_block = (frame_end >= total_frames)

            block_pixels = pixel_values_videos[:, frame_start:frame_end].to(self.model.dtype)
            with torch.inference_mode():
                video_feats_list = ln_model.get_video_features(block_pixels)
                video_feats = torch.cat([f.flatten(0, 1) for f in video_feats_list], dim=0)
            video_feats = video_feats.to(system_embeds.device, system_embeds.dtype)

            if is_first_block:
                block_embeds = torch.cat([system_embeds, video_feats.unsqueeze(0)], dim=1)
                token_start = 0
                token_end = system_size + frames_in_block * token_per_frame
            else:
                block_embeds = video_feats.unsqueeze(0)
                token_start = system_size + frame_start * token_per_frame
                token_end = system_size + frame_end * token_per_frame

            position_ids = torch.arange(token_start, token_end,
                                        device=block_embeds.device).unsqueeze(0)
            with torch.inference_mode():
                outputs = ln_model.language_model(
                    inputs_embeds=block_embeds,
                    past_key_values=past_key_values,
                    position_ids=position_ids,
                    use_cache=True,
                    return_dict=True,
                )
            past_key_values = outputs.past_key_values

            if not is_last_block:
                res_frame_num = total_frames - frame_end
                if (self.compress_frame_num + res_frame_num) >= self.block_size:
                    cf = self.compress_frame_num
                else:
                    cf = self.block_size - res_frame_num
                past_key_values, _ = process_kv_cache(
                    past_key_values=past_key_values,
                    model=self.model,
                    system_size=system_size,
                    inst_size=inst_size,
                    token_per_frame=token_per_frame,
                    compress_frame_num=cf,
                    method=self.compression_method,
                    tar_ratio=self.tar_ratio,
                    query_ratio=self.query_ratio,
                    adaptive_pooling=self.adaptive_pooling,
                    is_first_block=is_first_block,
                    is_last_block=is_last_block,
                    per_frame=self.per_frame,
                    stream_question_embed=self._stream_question_embed,
                    stream_modules=self._stream_grad_modules
                    if str(self.compression_method).startswith("coreset_stream")
                    else None,
                    coreset_num_iters=self.coreset_num_iters,
                    coreset_on_value=self.coreset_on_value,
                    coreset_candidate_multiplier=self.coreset_candidate_multiplier,
                    coreset_bicrit_alpha=self.coreset_bicrit_alpha,
                    coreset_feature_mode=self.coreset_feature_mode,
                    coreset_recent_aware=self.coreset_recent_aware,
                    coreset_recent_summary_k=self.coreset_recent_summary_k,
                    coreset_direct_trim_mode=self.coreset_direct_trim_mode,
                    coreset_bicriteria_alpha=self.coreset_bicriteria_alpha,
                    coreset_bicriteria_mode=self.coreset_bicriteria_mode,
                    probe_mode=self.probe_mode,
                    probe_feature_mode=self.probe_feature_mode,
                    num_probe_vectors=self.num_probe_vectors,
                    coreset_orthbicrit_alpha=self.coreset_orthbicrit_alpha,
                    coreset_orthbicrit_beta=self.coreset_orthbicrit_beta,
                    coreset_orthbonus_lambda=self.coreset_orthbonus_lambda,
                    coreset_orthbonus_eta=self.coreset_orthbonus_eta,
                    coreset_orthbonus_mode=self.coreset_orthbonus_mode,
                    coreset_orthbonus_beta=self.coreset_orthbonus_beta,
                    coreset_orthbonus_prefilter_ratio=self.coreset_orthbonus_prefilter_ratio,
                    coreset_orthbonus_score_norm=self.coreset_orthbonus_score_norm,
                    compression_layer_mode=self.compression_layer_mode,
                    compression_layer_indices=self.compression_layer_indices,
                    cascade_policy=self.cascade_policy,
                )
            cur_frame = frame_end

        return past_key_values

    def _generation_stage_llava(self, inputs, past_key_values, inst_start_pos):
        """Autoregressive decode after LLaVA-Next block-wise prefill.

        Position ids must continue from the *original* sequence offset (system_size +
        total_video_tokens == inst_start_pos), not from the compressed cache length —
        Mistral RoPE depends on absolute positions. Without this, [/INST] / answer
        tokens get rotated as if they were at positions 4613... when the cached video
        K were stored at 0..18436, and attention scores collapse.
        """
        input_ids = inputs["input_ids"]
        post_input_ids = input_ids[:, inst_start_pos:]
        input_len = post_input_ids.shape[-1]
        input_ids_save = post_input_ids
        input_ids_current = post_input_ids

        position_ids = torch.arange(inst_start_pos, inst_start_pos + input_len,
                                    device=input_ids_current.device).unsqueeze(0)

        eos_token_id = getattr(self.processor.tokenizer, "eos_token_id",
                               self.DEFAULT_EOS_TOKEN_ID)
        ln_model = self.model.model
        lm_head = self.model.lm_head

        for _ in range(self.MAX_GEN_TOKENS):
            with torch.no_grad():
                outputs = ln_model.language_model(
                    input_ids=input_ids_current,
                    past_key_values=past_key_values,
                    position_ids=position_ids,
                    use_cache=True,
                    return_dict=True,
                )
            past_key_values = outputs.past_key_values
            next_token = lm_head(outputs.last_hidden_state[:, -1, :]).argmax(dim=-1).unsqueeze(1)
            input_ids_save = torch.cat([input_ids_save, next_token], dim=-1)
            input_ids_current = next_token
            position_ids = position_ids[:, -1:] + 1
            if next_token[0, -1] == eos_token_id:
                break

        output_ids = input_ids_save[:, input_len:]
        return self.processor.tokenizer.decode(output_ids[0], skip_special_tokens=True,
                                               clean_up_tokenization_spaces=False)

    def _block_process_llava(self, inputs):
        input_ids = inputs["input_ids"]
        pixel_values_videos = inputs["pixel_values_videos"]
        video_token_id = self._llava_next_video_token_id()
        video_idx = (input_ids[0] == video_token_id).nonzero(as_tuple=True)[0]
        if video_idx.numel() == 0:
            return self.generate(inputs)

        first_v = int(video_idx[0])
        last_v = int(video_idx[-1])
        total_video_tokens = int(video_idx.numel())
        total_frames = int(pixel_values_videos.shape[1])
        if total_video_tokens % total_frames != 0:
            return self.generate(inputs)
        token_per_frame = total_video_tokens // total_frames
        system_size = first_v
        inst_size = int(input_ids.shape[1]) - (last_v + 1)
        inst_start = last_v + 1

        self._print(
            f"LLaVA-Next block prefill: frames={total_frames}, "
            f"tokens/frame={token_per_frame}, sys={system_size}, inst={inst_size}, "
            f"block_size={self.block_size}, compress_frame_num={self.compress_frame_num}"
        )

        past_key_values = DynamicCache()
        past_key_values = self._block_wise_prefill_llava(
            inputs, past_key_values, system_size, inst_size,
            token_per_frame, total_frames,
        )
        return self._generation_stage_llava(inputs, past_key_values, inst_start)

    def block_process(self, inputs):
        """
        Block processing approach with integrated vision-LLM processing

        This is the main entry point for block processing.
        Vision encoding happens inside the block loop.

        Args:
            inputs: Preprocessed inputs

        Returns:
            Generated response text
        """
        if self.is_llava_next:
            return self._block_process_llava(inputs)

        # Extract video tokens and calculate dimensions
        input_ids = inputs["input_ids"]
        video_token_id = self.model.config.video_token_id
        frame_number = inputs["video_grid_thw"][0, 0].item()
        
        # Calculate token positions and dimensions
        mask_indices = (input_ids[0, :] == video_token_id).nonzero(as_tuple=True)[0]
        system_size = input_ids[0, :mask_indices[0] - 1].shape[-1] + 1  # vision_start
        inst_size = input_ids[0, mask_indices[-1] + 2:].shape[-1] + 1  # including vision end token
        token_per_frame = int((input_ids == video_token_id).sum() // frame_number)
        
        # Calculate video-related dimensions
        total_frames = frame_number
        
        token_length = input_ids.shape[1]
        vision_length = token_length - system_size - inst_size
        
        # Initialize past_key_values for caching
        past_key_values = DynamicCache()
        
        self._print(f"Block Processing: {total_frames} frames, {token_per_frame} tokens/frame")
        self._print(f"Block size: {self.block_size}, Compress frames: {self.compress_frame_num}")
        
        # Step 1: Block-wise Prefill with integrated vision encoding
        past_key_values, position_ids_full = self._block_wise_prefill(
            inputs, input_ids, past_key_values,
            system_size, inst_size, token_per_frame, vision_length,
            total_frames
        )
        
        # Step 2: Generation Stage
        response = self._generation_stage(inputs, past_key_values, position_ids_full)
        
        return response
    
    def _compute_accuracy(self, stats_dict):
        """Compute accuracy from stats dict with correct/total counts"""
        return {k: v["correct"] / v["total"] if v["total"] > 0 else 0 for k, v in stats_dict.items()}
    
    def _create_summary(self, stats_dict):
        """Create detailed summary with accuracy, counts, and percentage"""
        return {
            k: {
                "accuracy": v["correct"] / v["total"] if v["total"] > 0 else 0.0,
                "correct": v["correct"],
                "total": v["total"],
                "percentage": f"{v['correct'] / v['total'] * 100:.2f}%" if v["total"] > 0 else "0.00%"
            }
            for k, v in stats_dict.items()
        }

    @staticmethod
    def _mlvu_aggregate_inference_times(results):
        """Mean inference time overall and per MLVU group (Holistic/Single/Multi)."""
        overall_s, overall_n = 0.0, 0
        by_g = {"Holistic": [0.0, 0], "Single": [0.0, 0], "Multi": [0.0, 0]}
        for r in results:
            t = r.get("inference_time")
            if t is None:
                continue
            overall_s += float(t)
            overall_n += 1
            g = r.get("mlvu_group")
            if g in by_g:
                by_g[g][0] += float(t)
                by_g[g][1] += 1

        def _mean(pair):
            s, n = pair
            return (s / n) if n else None

        return {
            "mean_inference_time_sec_overall": _mean((overall_s, overall_n)),
            "mean_inference_time_sec_by_group": {g: _mean(by_g[g]) for g in by_g},
        }

    def _save_mlvu_evaluation_artifacts(self, output_path, final_results):
        """MLVU-only: group/task breakdown JSON + streaming predictions (does not alter compression)."""
        stats = final_results["accuracy_statistics"]
        mgs = stats.get("mlvu_group_statistics")
        if not mgs:
            return
        results = final_results["results"]

        groups_out = {}
        for name in ("Holistic", "Single", "Multi"):
            s = mgs["group_correct_total"][name]
            acc = mgs["group_accuracy"][name]
            mt = (mgs.get("mean_inference_time_sec_by_group") or {}).get(name)
            groups_out[name] = {
                "correct": s["correct"],
                "total": s["total"],
                "accuracy": acc,
                "mean_inference_time_sec": mt,
            }

        group_payload = {
            "mapping_module_key": "dataset_utils.MLVU_TASK_TO_DETAIL_GROUP",
            "mapping_function": "dataset_utils.mlvu_task_to_group",
            "mapping_note": (
                "Each sample's task_type is the MLVU json filename stem (e.g. plotQA). "
                "Groups follow the benchmark's three detail levels: holistic vs single-detail vs multi-detail."
            ),
            "groups": groups_out,
            "avg_group_accuracy": mgs["avg_group_accuracy"],
            "all_three_groups_populated": mgs.get("all_three_groups_populated"),
            "unmapped_samples": mgs["unmapped"],
            "mean_inference_time_sec_overall": mgs.get("mean_inference_time_sec_overall"),
            "mean_inference_time_sec_by_group": mgs.get("mean_inference_time_sec_by_group"),
            "run_metadata": {
                "evaluation_finished_normally": True,
                "num_samples_evaluated": stats["total_questions"],
                "dataset": "mlvu",
            },
        }
        with open(os.path.join(output_path, "mlvu_group_breakdown.json"), "w", encoding="utf-8") as f:
            json.dump(group_payload, f, indent=2)

        task_stats = stats["task_type_details"]
        task_acc = stats["task_type_accuracy"]
        task_payload = {
            "tasks": {},
            "run_metadata": group_payload["run_metadata"],
        }
        for task, s in task_stats.items():
            task_payload["tasks"][task] = {
                "correct": s["correct"],
                "total": s["total"],
                "accuracy": task_acc.get(task),
                "mlvu_group": mlvu_task_to_group(task),
            }
        with open(os.path.join(output_path, "mlvu_task_breakdown.json"), "w", encoding="utf-8") as f:
            json.dump(task_payload, f, indent=2)

        pred_path = os.path.join(output_path, "predictions.jsonl")
        with open(pred_path, "w", encoding="utf-8") as jf:
            for r in results:
                grp = r.get("mlvu_group")
                row = {
                    "video_name": r.get("video_name"),
                    "task_type": r.get("task_type"),
                    "mlvu_group": grp,
                    "mlvu_group_status": "ok" if grp else "unmapped",
                    "ground_truth": r.get("ground_truth"),
                    "predicted_answer": r.get("predicted_answer"),
                    "is_correct": r.get("is_correct"),
                    "inference_time": r.get("inference_time"),
                    "model_response": r.get("model_response"),
                }
                jf.write(json.dumps(row, ensure_ascii=False) + "\n")
    
    def _save_results(self, final_results, dataset_name, output_dir, exp_tag):
        """Save evaluation results to JSON files"""
        output_path = os.path.join(output_dir, self.model_path.split("/")[-1], exp_tag)
        os.makedirs(output_path, exist_ok=True)
        
        # Save detailed results
        with open(os.path.join(output_path, "results.json"), 'w') as f:
            json.dump(final_results, f, indent=2)
        
        # Save simple accuracy results (compatible format)
        stats = final_results["accuracy_statistics"]
        if dataset_name == "videomme":
            simple_results = {"average_acc": stats["overall_accuracy"], **stats.get("duration_accuracy", {})}
            # Paper Table 2 reports duration-balanced "Avg" column (mean of short/medium/long).
            # Our `average_acc` is sample-weighted across all samples; both are useful.
            dur = stats.get("duration_accuracy") or {}
            populated = [v for k, v in dur.items() if v is not None and stats.get("duration_details", {}).get(k, {}).get("total", 0) > 0]
            if populated:
                simple_results["Avg_duration"] = sum(populated) / len(populated)
        elif dataset_name == "mlvu":
            task_acc = stats["task_type_accuracy"]
            task_details = stats["task_type_details"]
            simple_results = {
                **task_acc,
                "Acc": sum(task_acc.values()) / len(task_acc) if task_acc else 0,
                "overall_accuracy": stats["overall_accuracy"],
            }
            # Paper-comparable MCQ-only metric: free-form QA tasks (sub_scene, summary)
            # are scored 0% by the letter-only extractor and are excluded from this avg.
            from dataset_utils import MLVU_TASK_TO_DETAIL_GROUP
            MCQ_FREEFORM = {"sub_scene", "summary"}
            mcq_groups = {"Holistic": [0, 0], "Single": [0, 0], "Multi": [0, 0]}
            for tname, det in task_details.items():
                if tname in MCQ_FREEFORM:
                    continue
                grp = MLVU_TASK_TO_DETAIL_GROUP.get(tname)
                if grp in mcq_groups:
                    mcq_groups[grp][0] += int(det.get("correct", 0))
                    mcq_groups[grp][1] += int(det.get("total", 0))
            mcq_grp_acc = {g: (c / t if t else None) for g, (c, t) in mcq_groups.items()}
            populated = [v for v in mcq_grp_acc.values() if v is not None]
            if populated:
                simple_results["Avg_MCQ"] = sum(populated) / len(populated)
                for g, v in mcq_grp_acc.items():
                    simple_results[f"{g}_MCQ"] = v
            mgs = stats.get("mlvu_group_statistics")
            if mgs:
                ga = mgs.get("group_accuracy") or {}
                for k in ("Holistic", "Single", "Multi"):
                    v = ga.get(k)
                    if v is not None:
                        simple_results[k] = v
                if mgs.get("avg_group_accuracy") is not None:
                    simple_results["Avg"] = mgs["avg_group_accuracy"]
                mit = mgs.get("mean_inference_time_sec_overall")
                if mit is not None:
                    simple_results["mean_inference_time_sec"] = mit
        elif "lvb" in dataset_name:
            task_acc = stats["task_type_accuracy"]
            simple_results = {**task_acc, "Acc": sum(task_acc.values()) / len(task_acc) if task_acc else 0}
        else:
            simple_results = {"acc": stats["overall_accuracy"]}
        
        with open(os.path.join(output_path, "accuracy.json"), 'w') as f:
            json.dump(simple_results, f, indent=2)

        if dataset_name == "mlvu":
            self._save_mlvu_evaluation_artifacts(output_path, final_results)
        
        return output_path
    
    def _print_summary(self, final_results, dataset_name, output_path, last_question=None, last_response=None):
        """Print evaluation summary"""
        stats = final_results["accuracy_statistics"]
        
        if dataset_name == "sample":
            print(f"\n=== Sample Generation Results ===")
            print(f">>> QUESTION: {last_question}")
            print(f">>> RESPONSE: {last_response}")
            return
        
        print(f"\n=== EVALUATION SUMMARY ===")
        print(f"Dataset: {dataset_name}")
        print(f"Overall Accuracy: {stats['overall_accuracy']:.4f} ({stats['total_correct']}/{stats['total_questions']})")
        
        if stats["task_type_accuracy"]:
            print(f"\nAccuracy by Task Type:")
            for task_type, acc in stats["task_type_accuracy"].items():
                details = stats["task_type_details"][task_type]
                print(f"  {task_type}: {acc:.4f} ({details['correct']}/{details['total']})")
        
        if dataset_name == "videomme" and stats.get("duration_accuracy"):
            print(f"\nAccuracy by Duration:")
            for duration, acc in stats["duration_accuracy"].items():
                details = stats["duration_details"][duration]
                print(f"  {duration}: {acc:.4f} ({details['correct']}/{details['total']})")

        mgs = stats.get("mlvu_group_statistics")
        if dataset_name == "mlvu" and mgs:
            print(f"\nMLVU group accuracy:")
            for g in ("Holistic", "Single", "Multi"):
                s = mgs["group_correct_total"][g]
                a = mgs["group_accuracy"].get(g)
                if a is None:
                    print(f"  {g}: n/a (0 samples)")
                else:
                    print(f"  {g}: {a:.4f} ({s['correct']}/{s['total']})")
            ag = mgs.get("avg_group_accuracy")
            if ag is not None:
                print(f"  Avg (mean of three groups): {ag:.4f}")
            um = mgs.get("unmapped") or {}
            if um.get("total", 0) > 0:
                print(
                    f"  Unmapped task_type samples: {um.get('correct', 0)}/{um.get('total', 0)} "
                    f"(by task_type: {um.get('by_task_type_counts', {})})"
                )
        
        print(f"\nResults saved to: {output_path}")
    
    def evaluate_dataset(self, dataset, dataset_name, output_dir, exp_tag):
        """
        Run evaluation on the loaded dataset
        
        Args:
            dataset: EvalDataset instance
            dataset_name: Name of the dataset
            output_dir: Directory to save results
            exp_tag: Experiment tag for output naming
            
        Returns:
            Dictionary containing results and accuracy statistics
        """
        results = []
        correct_count = 0
        total_count = 0
        task_type_stats = {}
        duration_stats = {"short": {"correct": 0, "total": 0}, 
                         "medium": {"correct": 0, "total": 0}, 
                         "long": {"correct": 0, "total": 0}}
        last_question, last_response = None, None
        is_mlvu = dataset_name == "mlvu"
        mlvu_group_stats = None
        mlvu_unmapped_correct = 0
        mlvu_unmapped_total = 0
        mlvu_unmapped_by_task = {}
        if is_mlvu:
            mlvu_group_stats = {g: {"correct": 0, "total": 0} for g in ("Holistic", "Single", "Multi")}
        
        print(f"Starting evaluation on {dataset_name} with {len(dataset)} samples...")

        model_folder = self.model_path.split("/")[-1]
        output_path = os.path.join(output_dir, model_folder, exp_tag)
        os.makedirs(output_path, exist_ok=True)
        resolved_kv = build_resolved_kv_run_config(
            self.compression_method,
            self.block_size,
            self.compress_frame_num,
            self.max_frames_num,
            self.coreset_feature_mode,
            self.coreset_recent_aware,
            self.coreset_recent_summary_k,
            self.coreset_direct_trim_mode,
            coreset_bicriteria_alpha=self.coreset_bicriteria_alpha,
            coreset_bicriteria_mode=self.coreset_bicriteria_mode,
            probe_mode=self.probe_mode,
            probe_feature_mode=self.probe_feature_mode,
            num_probe_vectors=self.num_probe_vectors,
            coreset_orthbicrit_alpha=self.coreset_orthbicrit_alpha,
            coreset_orthbicrit_beta=self.coreset_orthbicrit_beta,
            coreset_orthbonus_lambda=self.coreset_orthbonus_lambda,
            coreset_orthbonus_eta=self.coreset_orthbonus_eta,
            coreset_orthbonus_mode=self.coreset_orthbonus_mode,
            coreset_orthbonus_beta=self.coreset_orthbonus_beta,
            coreset_orthbonus_prefilter_ratio=self.coreset_orthbonus_prefilter_ratio,
            coreset_orthbonus_score_norm=self.coreset_orthbonus_score_norm,
            compression_layer_mode=self.compression_layer_mode,
            compression_layer_indices=self.compression_layer_indices,
            num_layers=int(
                getattr(
                    self.model.config,
                    "num_hidden_layers",
                    getattr(getattr(self.model.config, "text_config", None), "num_hidden_layers", 0),
                )
            ),
        )
        with open(os.path.join(output_path, "resolved_config.json"), "w", encoding="utf-8") as rf:
            json.dump(resolved_kv, rf, indent=2)

        for idx, data_item in enumerate(tqdm(dataset, desc=f"Evaluating {dataset_name}", dynamic_ncols=True)):
            is_first_sample = (idx == 0)
            question_text = format_question(data_item, dataset_name)

            try:
                inputs = self.prepare_video_input(
                    data_item["video"],
                    question_text,
                    is_first_sample,
                    enforce_context_cap=is_mlvu and self.mlvu_context_cap,
                )
            except Exception as e:
                print(f"Error preparing video input: {e}")
                continue

            # Choose and run inference method
            start_time = time.time()
            frame_count = None
            if "video_grid_thw" in inputs:
                frame_count = inputs["video_grid_thw"][0, 0].item()
            elif "pixel_values_videos" in inputs:
                # For LLaVA-NeXT processor outputs
                frame_count = int(inputs["pixel_values_videos"].shape[1]) if inputs["pixel_values_videos"].ndim >= 2 else 0
            else:
                frame_count = 0
            use_block_processing = (self.block_size > 0 and frame_count > self.block_size and
                                    self.compress_frame_num > 0)
            
            if is_first_sample:
                print(f"Frame count: {frame_count}, Block size: {self.block_size}, Compress frames: {self.compress_frame_num}")
                print(f"Using {'Block Processing' if use_block_processing else 'Standard Generation'}")
                if _is_probe_method(self.compression_method):
                    print(
                        f"Probe coreset: mode={self.probe_mode} feature={self.probe_feature_mode} "
                        f"m={self.num_probe_vectors} (query-agnostic; no question embedding in compression)"
                    )
            
            response = self.block_process(inputs) if use_block_processing else self.generate(inputs)
            inference_time = time.time() - start_time
            last_question, last_response = question_text, response

            direct_diag_out = {}
            if _is_direct_method(self.compression_method) and self.model is not None:
                raw_diag = getattr(self.model, "_coreset_direct_diag", None)
                if isinstance(raw_diag, dict):
                    for _k in (
                        "used_direct_safety_fill",
                        "selected_old_token_count_before_fill",
                        "selected_old_token_count_final",
                        "coverage_residual_l2",
                    ):
                        if _k in raw_diag:
                            direct_diag_out[_k] = raw_diag[_k]

            bic_diag_out = {}
            if _is_bicriteria_method(self.compression_method) and self.model is not None:
                raw_b = getattr(self.model, "_coreset_bicriteria_diag", None)
                if isinstance(raw_b, dict):
                    for _k in (
                        "method",
                        "selector_mode",
                        "bicriteria_alpha",
                        "bicriteria_mode",
                        "selected_old_token_count_before_fill",
                        "selected_old_token_count_final",
                        "used_direct_safety_fill",
                        "coverage_residual_k_l2",
                        "coverage_residual_v_l2",
                        "coverage_residual_joint_l2",
                        "feature_level",
                    ):
                        if _k in raw_b:
                            bic_diag_out[_k] = raw_b[_k]

            probe_diag_out = {}
            if _is_probe_method(self.compression_method) and self.model is not None:
                raw_p = getattr(self.model, "_coreset_probe_diag", None)
                if isinstance(raw_p, dict):
                    for _k in (
                        "method",
                        "probe_mode",
                        "probe_feature_mode",
                        "num_probe_vectors",
                        "actual_num_probe_vectors_used",
                        "probe_source_pool_size",
                        "probe_mode_detail",
                        "selected_old_token_count_before_fill",
                        "selected_old_token_count_final",
                        "used_direct_safety_fill",
                        "probe_response_residual_l2",
                        "coverage_residual_l2",
                        "feature_level",
                    ):
                        if _k in raw_p:
                            probe_diag_out[_k] = raw_p[_k]

            orth_diag_out = {}
            if _is_orthbicrit_method(self.compression_method) and self.model is not None:
                raw_o = getattr(self.model, "_coreset_orthbicrit_diag", None)
                if isinstance(raw_o, dict):
                    for _k in (
                        "method",
                        "orthbicrit_alpha",
                        "orthbicrit_beta",
                        "selected_old_token_count_before_fill",
                        "selected_old_token_count_final",
                        "used_direct_safety_fill",
                        "orth_residual_k_mean",
                        "orth_residual_v_mean",
                        "orth_residual_joint_mean",
                        "feature_level",
                        "basis_rank_k",
                        "basis_rank_v",
                    ):
                        if _k in raw_o:
                            orth_diag_out[_k] = raw_o[_k]

            orthbonus_diag_out: dict = {}
            if is_cords_method(self.compression_method) and self.model is not None:
                raw_ob = getattr(self.model, "_coreset_bicrit_orthbonus_diag", None)
                if isinstance(raw_ob, dict):
                    orthbonus_diag_out = dict(raw_ob)
            layer_diag_out = {}
            if self.model is not None:
                raw_ld = getattr(self.model, "_compression_layer_diag", None)
                if isinstance(raw_ld, dict):
                    for _k in (
                        "compression_layer_mode",
                        "compression_layer_indices_resolved",
                        "num_active_layers",
                    ):
                        if _k in raw_ld:
                            layer_diag_out[_k] = raw_ld[_k]

            # Evaluate result
            pred_answer = extract_answer(response, dataset_name)
            ground_truth = data_item["answer"]
            is_correct = pred_answer == ground_truth
            
            if is_correct:
                correct_count += 1
            total_count += 1
            
            # Update task stats
            task_type = data_item.get("task_type", "unknown")
            if task_type not in task_type_stats:
                task_type_stats[task_type] = {"correct": 0, "total": 0}
            task_type_stats[task_type]["total"] += 1
            if is_correct:
                task_type_stats[task_type]["correct"] += 1

            mlvu_grp = mlvu_task_to_group(task_type) if is_mlvu else None
            if is_mlvu and mlvu_group_stats is not None:
                if mlvu_grp:
                    mlvu_group_stats[mlvu_grp]["total"] += 1
                    if is_correct:
                        mlvu_group_stats[mlvu_grp]["correct"] += 1
                else:
                    mlvu_unmapped_total += 1
                    if is_correct:
                        mlvu_unmapped_correct += 1
                    mlvu_unmapped_by_task[task_type] = mlvu_unmapped_by_task.get(task_type, 0) + 1
            
            # Update duration stats (VideoMME)
            if dataset_name == "videomme" and "duration" in data_item:
                duration = data_item["duration"]
                if duration in duration_stats:
                    duration_stats[duration]["total"] += 1
                    if is_correct:
                        duration_stats[duration]["correct"] += 1
            
            # Store result
            result = {
                "video_name": data_item["video_name"],
                "question": data_item["questions"],
                "ground_truth": ground_truth,
                "predicted_answer": pred_answer,
                "model_response": response,
                "is_correct": is_correct,
                "task_type": task_type,
                "inference_time": inference_time,
                "video_path": data_item["video"]
            }
            if direct_diag_out:
                result["direct_coreset_diagnostics"] = direct_diag_out
            if bic_diag_out:
                result["bicriteria_coreset_diagnostics"] = bic_diag_out
            if probe_diag_out:
                result["probe_coreset_diagnostics"] = probe_diag_out
            if orth_diag_out:
                result["orthbicrit_coreset_diagnostics"] = orth_diag_out
            if orthbonus_diag_out:
                result["bicrit_orthbonus_coreset_diagnostics"] = orthbonus_diag_out
            if layer_diag_out:
                result["compression_layer_diagnostics"] = layer_diag_out
            if dataset_name == "videomme":
                result["duration"] = data_item.get("duration")
                result["choices"] = data_item.get("choices")
            if is_mlvu:
                result["mlvu_group"] = mlvu_grp
            results.append(result)
            
            if idx % 100 == 0:
                torch.cuda.empty_cache()
        
        # Build final results
        overall_accuracy = correct_count / total_count if total_count > 0 else 0
        task_accuracy = self._compute_accuracy(task_type_stats)
        
        final_results = {
            "results": results,
            "accuracy_statistics": {
                "overall_accuracy": overall_accuracy,
                "total_questions": total_count,
                "total_correct": correct_count,
                "task_type_accuracy": task_accuracy,
                "task_type_details": task_type_stats,
                "type_wise_summary": self._create_summary(task_type_stats)
            },
            "experiment_config": {
                "dataset": dataset_name,
                "model_path": self.model_path,
                "mlvu_context_cap": bool(self.mlvu_context_cap),
                "max_frames": self.max_frames_num,
                "block_size": self.block_size,
                "compress_frame_num": self.compress_frame_num,
                "compression_method": self.compression_method,
                "load_dumped": self.load_dumped,
                "per_frame": self.per_frame,
                "coreset_num_iters": self.coreset_num_iters,
                "coreset_on_value": self.coreset_on_value,
                "coreset_candidate_multiplier": self.coreset_candidate_multiplier,
                "coreset_bicrit_alpha": self.coreset_bicrit_alpha,
                "coreset_feature_mode": self.coreset_feature_mode,
                "coreset_recent_aware": self.coreset_recent_aware,
                "coreset_recent_summary_k": self.coreset_recent_summary_k,
                "coreset_direct_trim_mode": self.coreset_direct_trim_mode,
                "coreset_bicriteria_alpha": self.coreset_bicriteria_alpha,
                "coreset_bicriteria_mode": self.coreset_bicriteria_mode,
                "probe_mode": self.probe_mode,
                "probe_feature_mode": self.probe_feature_mode,
                "num_probe_vectors": self.num_probe_vectors,
                "coreset_orthbicrit_alpha": self.coreset_orthbicrit_alpha,
                "coreset_orthbicrit_beta": self.coreset_orthbicrit_beta,
                "coreset_orthbonus_lambda": self.coreset_orthbonus_lambda,
                "coreset_orthbonus_eta": self.coreset_orthbonus_eta,
                "coreset_orthbonus_mode": self.coreset_orthbonus_mode,
                "coreset_orthbonus_beta": self.coreset_orthbonus_beta,
                "coreset_orthbonus_prefilter_ratio": self.coreset_orthbonus_prefilter_ratio,
                "coreset_orthbonus_score_norm": self.coreset_orthbonus_score_norm,
                "compression_layer_mode": self.compression_layer_mode,
                "compression_layer_indices": self.compression_layer_indices,
                "cascade_policy": self.cascade_policy,
                "resolved_kv_compression": resolved_kv,
            }
        }

        if is_mlvu and mlvu_group_stats is not None:
            group_accuracy = {}
            for name in ("Holistic", "Single", "Multi"):
                s = mlvu_group_stats[name]
                group_accuracy[name] = (s["correct"] / s["total"]) if s["total"] else None
            all_three = all(mlvu_group_stats[g]["total"] > 0 for g in mlvu_group_stats)
            avg_group = None
            if all(group_accuracy[g] is not None for g in group_accuracy):
                avg_group = sum(group_accuracy[g] for g in group_accuracy) / 3.0
            timing = self._mlvu_aggregate_inference_times(results)
            final_results["accuracy_statistics"]["mlvu_group_statistics"] = {
                "group_correct_total": mlvu_group_stats,
                "group_accuracy": group_accuracy,
                "avg_group_accuracy": avg_group,
                "all_three_groups_populated": all_three,
                "unmapped": {
                    "correct": mlvu_unmapped_correct,
                    "total": mlvu_unmapped_total,
                    "by_task_type_counts": dict(sorted(mlvu_unmapped_by_task.items())),
                },
                **timing,
            }
        
        if dataset_name == "videomme":
            final_results["accuracy_statistics"]["duration_accuracy"] = self._compute_accuracy(duration_stats)
            final_results["accuracy_statistics"]["duration_details"] = duration_stats
            final_results["accuracy_statistics"]["duration_wise_summary"] = self._create_summary(duration_stats)
        
        # Save and print results
        output_path = self._save_results(final_results, dataset_name, output_dir, exp_tag)
        self._print_summary(final_results, dataset_name, output_path, last_question, last_response)
        
        return final_results


def main():
    parser = argparse.ArgumentParser(description="Offline Video Understanding Evaluation")
    parser.add_argument("--model_path", type=str, default="Qwen/Qwen2-VL-7B-Instruct",
                        help="Path to the Qwen2VL model")
    parser.add_argument("--dataset", type=str, required=True,
                        choices=["videomme", "mlvu", "lvb", "egoschema", "sample"],
                        help="Dataset to evaluate on")
    parser.add_argument("--data_path", type=str, default=None,
                        help="Path to dataset (auto-detected if not provided)")
    parser.add_argument("--output_dir", type=str, default="results/ovu",
                        help="Output directory for results")
    parser.add_argument("--exp_tag", type=str, default="baseline",
                        help="Experiment tag for output naming")
    
    # Video processing parameters
    parser.add_argument("--max_frames_num", type=int, default=32,
                        help="Maximum number of frames to sample")
    parser.add_argument("--load_dumped", action="store_true",
                        help="Load dumped preprocessed inputs if available")
    
    # Block processing parameters
    parser.add_argument("--use_block_processing", action="store_true",
                        help="Use block processing instead of standard generation")
    parser.add_argument("--block_size", type=int, default=-1,
                        help="Block size for block processing (-1 for no blocking)")
    parser.add_argument("--compress_frame_num", type=int, default=0,
                        help="Number of frames to compress in kv cache")
    parser.add_argument("--compression_method", type=str, default="cords",
                        choices=["cords", "uniform", "swa"],
                        help="KV cache compression strategy. "
                        "cords: coreset-based representative and diverse selection (this work). "
                        "uniform: uniform frame KV selection. "
                        "swa: sliding window attention (sink + recent tokens).")
    parser.add_argument(
        "--compression_layer_mode",
        type=str,
        default="bottom25",
        choices=["all", "last", "top25", "top50", "bottom25", "even", "odd", "custom"],
        help="Which transformer layers apply KV compression",
    )
    parser.add_argument(
        "--compression_layer_indices",
        type=str,
        default=None,
        help="Comma-separated layer ids for --compression_layer_mode custom (e.g. 28,29,30,31)",
    )
    parser.add_argument(
        "--cascade_policy_json",
        type=str,
        default=None,
        help="Cross-layer cascade policy JSON. Overrides --compression_layer_mode.",
    )
    parser.add_argument("--coreset_num_iters", type=int, default=4,
                        help="K-means Lloyd iterations for coreset selection (ignored for non-coreset methods)")
    parser.add_argument("--coreset_on_value", action="store_true",
                        help="Optional V-side k-means coreset on candidates before final cut")
    parser.add_argument("--coreset_candidate_multiplier", type=float, default=1.5,
                        help="Candidate pool size = ceil(old_token_budget * this) for coreset selection")
    parser.add_argument("--coreset_bicrit_alpha", type=float, default=0.5,
                        help="Weight on pooled V-norm vs key L2 norm in bicriteria rerank [0,1]")
    parser.add_argument(
        "--coreset_bicriteria_alpha",
        type=float,
        default=0.25,
        help="Weight on K-space vs V-space in bicriteria mixed distance [0,1]",
    )
    parser.add_argument(
        "--coreset_bicriteria_mode",
        type=str,
        default="mixed",
        choices=["mixed", "separate_merge"],
        help="mixed: joint d_mix selection; separate_merge: K-only + V-only coresets, union, mixed trim",
    )
    parser.add_argument(
        "--coreset_feature_mode",
        type=str,
        default="kv_joint",
        choices=["k", "v", "kv_joint", "k_recent_residual", "kv_recent_residual"],
        help="Feature space for direct coreset (default kv_joint)",
    )
    parser.add_argument(
        "--coreset_recent_aware",
        action="store_true",
        help="Subtract protected K/V mean from old-token features for direct coreset (on for -direct-recent)",
    )
    parser.add_argument(
        "--coreset_recent_summary_k",
        type=int,
        default=-1,
        help="Protected summary uses last K tokens (<=0: all protected tokens)",
    )
    parser.add_argument(
        "--coreset_direct_trim_mode",
        type=str,
        default="farthest",
        choices=["farthest", "first"],
        help="When frame expansion exceeds old_budget, trim tokens with D^2 or take first sorted",
    )
    parser.add_argument(
        "--probe_mode",
        type=str,
        default="centroid",
        choices=["random", "centroid", "temporal_centroid_bank"],
        help="Surrogate probes (no question text). "
        "temporal_centroid_bank: equal-time bin means over frame-summary pool only.",
    )
    parser.add_argument(
        "--probe_feature_mode",
        type=str,
        default="kv_joint",
        choices=["k", "v", "kv_joint"],
        help="Feature space for probe responses",
    )
    parser.add_argument(
        "--num_probe_vectors",
        type=int,
        default=8,
        help="Number of fixed surrogate probe directions",
    )
    parser.add_argument(
        "--coreset_orthbicrit_alpha",
        type=float,
        default=0.25,
        help="Weight on K vs V orthogonal residual energy [0,1]",
    )
    parser.add_argument(
        "--coreset_orthbicrit_beta",
        type=float,
        default=0.0,
        help="Mix pooled V-norm importance vs residual score; 0 = pure orthogonal residual",
    )
    parser.add_argument(
        "--coreset_orthbonus_lambda",
        type=float,
        default=0.25,
        help="Weight on orth-bonus term inside cords "
        "(inner = base_bicrit + lambda * orthbonus before beta mixing)",
    )
    parser.add_argument(
        "--coreset_orthbonus_eta",
        type=float,
        default=0.25,
        help="K vs V weight inside orth bonus (maxcos/lowrank_frame/residual_l2) for bicrit-orthbonus-d2",
    )
    parser.add_argument(
        "--coreset_orthbonus_mode",
        type=str,
        default="maxcos",
        choices=["maxcos", "lowrank_frame", "residual_l2"],
        help="Orth bonus style for bicrit-orthbonus-d2",
    )
    parser.add_argument(
        "--coreset_orthbonus_beta",
        type=float,
        default=0.15,
        help="Importance vs inner score: final = beta*importance + (1-beta)*inner "
        "(bicrit-orthbonus-d2; inner = base_bicrit + lambda*orthbonus)",
    )
    parser.add_argument(
        "--coreset_orthbonus_prefilter_ratio",
        type=float,
        default=1.0,
        help="Top fraction of remaining candidates by base bicriteria d_mix before orth rerank; "
        "1.0 disables. prefilter-d2 method requires < 1.0.",
    )
    parser.add_argument(
        "--coreset_orthbonus_score_norm",
        type=str,
        default="minmax",
        choices=["none", "minmax", "zscore"],
        help="Per-step normalization of score components over the shortlist pool (bicrit-orthbonus-d2)",
    )
    parser.add_argument("--tar_ratio", type=float, default=0.5,
                        help="Ratio for tar vs other methods")
    parser.add_argument("--query_ratio", type=float, default=0.25,
                        help="Ratio of query frames for tar method")
    parser.add_argument("--adaptive_pooling", action="store_true",
                        help="Use adaptive pooling for KV cache compression")
    parser.add_argument("--per_frame", action="store_true",
                        help="Select complete frames instead of individual tokens (for val_norm method)")
    parser.add_argument("--verbose", action="store_true",
                        help="Verbose output")
    parser.add_argument("--max_eval_samples", type=int, default=None,
                        help="Evaluate only the first N samples (default: full dataset)")
    parser.add_argument("--eval_sample_seed", type=int, default=0,
                        help="When --max_eval_samples is set, deterministically shuffle "
                        "(seed) and stratify by duration/task_type before slicing so the "
                        "subset has wide variety. Set to a negative number to keep the "
                        "raw dataset order (legacy behavior).")
    parser.add_argument(
        "--no_mlvu_context_cap",
        action="store_true",
        help="Disable MLVU adaptive max_frames/max_pixels cap (may exceed model context or OOM)",
    )
    args = parser.parse_args()
    
    # Initialize evaluator
    evaluator = OfflineVideoEval(
        model_path=args.model_path,
        max_frames_num=args.max_frames_num,
        block_size=args.block_size,
        compress_frame_num=args.compress_frame_num,
        compression_method=args.compression_method,
        tar_ratio=args.tar_ratio,
        query_ratio=args.query_ratio,
        adaptive_pooling=args.adaptive_pooling,
        load_dumped=args.load_dumped,
        per_frame=args.per_frame,
        verbose=args.verbose,
        coreset_num_iters=args.coreset_num_iters,
        coreset_on_value=args.coreset_on_value,
        coreset_candidate_multiplier=args.coreset_candidate_multiplier,
        coreset_bicrit_alpha=args.coreset_bicrit_alpha,
        coreset_bicriteria_alpha=args.coreset_bicriteria_alpha,
        coreset_bicriteria_mode=args.coreset_bicriteria_mode,
        coreset_feature_mode=args.coreset_feature_mode,
        coreset_recent_aware=args.coreset_recent_aware,
        coreset_recent_summary_k=args.coreset_recent_summary_k,
        coreset_direct_trim_mode=args.coreset_direct_trim_mode,
        probe_mode=args.probe_mode,
        probe_feature_mode=args.probe_feature_mode,
        num_probe_vectors=args.num_probe_vectors,
        coreset_orthbicrit_alpha=args.coreset_orthbicrit_alpha,
        coreset_orthbicrit_beta=args.coreset_orthbicrit_beta,
        coreset_orthbonus_lambda=args.coreset_orthbonus_lambda,
        coreset_orthbonus_eta=args.coreset_orthbonus_eta,
        coreset_orthbonus_mode=args.coreset_orthbonus_mode,
        coreset_orthbonus_beta=args.coreset_orthbonus_beta,
        coreset_orthbonus_prefilter_ratio=args.coreset_orthbonus_prefilter_ratio,
        coreset_orthbonus_score_norm=args.coreset_orthbonus_score_norm,
        compression_layer_mode=args.compression_layer_mode,
        compression_layer_indices=args.compression_layer_indices,
        cascade_policy=load_cascade_policy(args.cascade_policy_json),
        mlvu_context_cap=not args.no_mlvu_context_cap,
    )
    
    # Load dataset
    dataset = evaluator.load_dataset(args.dataset, args.data_path)
    if args.max_eval_samples is not None and args.max_eval_samples > 0:
        N = int(args.max_eval_samples)
        seed = int(args.eval_sample_seed)
        if seed < 0:
            dataset.data = dataset.data[:N]
        else:
            import random
            rng = random.Random(seed)
            # Stratify by duration (videomme) or task_type (mlvu/lvb), so 50 samples
            # cover the spread of difficulty. EgoSchema has no natural strata -> shuffle.
            strat_key = None
            if args.dataset == "videomme":
                strat_key = "duration"
            elif args.dataset in ("mlvu", "lvb"):
                strat_key = "task_type"
            if strat_key is not None:
                buckets = {}
                for it in dataset.data:
                    buckets.setdefault(it.get(strat_key), []).append(it)
                for k in buckets:
                    rng.shuffle(buckets[k])
                # Round-robin pick across buckets so distribution is even.
                picked = []
                bkeys = list(buckets.keys())
                pos = {k: 0 for k in bkeys}
                while len(picked) < N:
                    progressed = False
                    for k in bkeys:
                        if len(picked) >= N:
                            break
                        if pos[k] < len(buckets[k]):
                            picked.append(buckets[k][pos[k]])
                            pos[k] += 1
                            progressed = True
                    if not progressed:
                        break
                dataset.data = picked
            else:
                shuffled = list(dataset.data)
                rng.shuffle(shuffled)
                dataset.data = shuffled[:N]

    if args.verbose:
        print(f"Dataset: {args.dataset}")
        print(f"Number of samples: {len(dataset)}")
        print(f"Model: {args.model_path}")
        print(f"Load dumped: {args.load_dumped}")
        print(f"Block processing: {args.use_block_processing}")
        if args.use_block_processing:
            print(f"Block size: {args.block_size}")
            print(f"Compress frames: {args.compress_frame_num}")
            print(f"Compression method: {args.compression_method}")
        print(f"\n=== Starting Evaluation ===")
    
    # Run evaluation
    results = evaluator.evaluate_dataset(
        dataset=dataset,
        dataset_name=args.dataset,
        output_dir=args.output_dir,
        exp_tag=args.exp_tag
    )
    if args.dataset != "sample":
        print(f"\n=== Evaluation Complete ===")
        print(f"Overall Accuracy: {results['accuracy_statistics']['overall_accuracy']:.4f}")
        print(f"Total Questions: {results['accuracy_statistics']['total_questions']}")
        print(f"Total Correct: {results['accuracy_statistics']['total_correct']}")


if __name__ == "__main__":
    main()
