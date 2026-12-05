"""
Diversity Controller: Self-regulating vocabulary constraint for self-play.

Maintains diversity homeostasis by dynamically adjusting vocabulary constraints
based on compression ratio — a theoretically grounded metric derived from
Kolmogorov complexity / Minimum Description Length principle.

When outputs become more repetitive/templated, they compress better.
The controller detects this and tightens vocabulary constraints to force diversity.

Usage:
    controller = DiversityController(tokenizer)
    
    for batch in batches:
        allowed = controller.get_allowed_tokens()
        outputs = model.generate(prompts, allowed_token_ids=allowed)
        controller.observe([o.text for o in outputs])
        controller.step()
"""

import json
import zlib
import numpy as np
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional
from pathlib import Path


@dataclass
class ControllerConfig:
    """Configuration for DiversityController."""
    buffer_size: int = 50             # Number of recent questions to track
    k_p: float = 2.0                  # Proportional gain for control (higher = more aggressive)
    min_ratio: float = 0.1            # Minimum vocab ratio (tightest constraint)
    max_ratio: float = 1.0            # Maximum vocab ratio (no constraint)
    warmup_batches: int = 2           # Batches before starting control
    use_topk: bool = True             # Use topk (by ID) vs random sampling


def compute_compression_ratio(texts: List[str]) -> float:
    """
    Compute compression ratio of texts.
    
    Based on Kolmogorov complexity / MDL principle:
    - More redundant/repetitive text compresses better (lower ratio)
    - More diverse text compresses worse (higher ratio)
    
    Returns:
        Compression ratio: compressed_size / original_size
        Range ~0.1 to ~0.5 typically for text
        Lower = more compressible = less diverse
    """
    if not texts:
        return 0.5  # Neutral default
    
    combined = "\n".join(texts)
    original_bytes = combined.encode('utf-8')
    compressed_bytes = zlib.compress(original_bytes, level=6)
    
    return len(compressed_bytes) / len(original_bytes)


class DiversityController:
    """
    Self-regulating vocabulary constraint controller.
    
    Uses compression ratio as diversity metric:
    - Compression ratio measures redundancy (grounded in Kolmogorov complexity)
    - No predefined categories or regex patterns
    - Captures all forms of repetition: topics, phrasing, templates
    
    The controller maintains the initial compression ratio (diversity level)
    by adjusting vocabulary constraints when redundancy increases.
    """
    
    def __init__(
        self,
        tokenizer,
        config: Optional[ControllerConfig] = None,
    ):
        self.tokenizer = tokenizer
        self.config = config or ControllerConfig()
        
        # Question buffer for computing compression ratio
        self.buffer: List[str] = []
        
        # Control state
        self.current_ratio = self.config.max_ratio  # Start fully relaxed
        self.initial_compression = None  # Set from first meaningful observation
        self.batch_count = 0
        
        # History for logging/analysis
        self.history: List[Dict] = []
        
        # Cache vocab size
        self._vocab_size = len(tokenizer)
        
    def observe(self, texts: List[str]) -> None:
        """
        Add generated texts to observation buffer.
        
        Args:
            texts: List of generated text strings (questions)
        """
        self.buffer.extend(texts)
        
        # Keep buffer bounded
        if len(self.buffer) > self.config.buffer_size:
            self.buffer = self.buffer[-self.config.buffer_size:]
            
        self.batch_count += 1
        
    def compute_diversity(self) -> float:
        """
        Compute current diversity via compression ratio.
        
        Higher ratio = less compressible = more diverse.
        """
        return compute_compression_ratio(self.buffer)
    
    def step(self) -> float:
        """
        Update controller and return new vocab ratio.
        
        Should be called after observe() for each batch.
        
        Control logic:
        - If compression ratio drops (more redundant), tighten vocab
        - If compression ratio rises (more diverse), relax vocab
        
        Returns:
            Current vocab ratio (0.0 to 1.0)
        """
        current_compression = self.compute_diversity()
        
        # Set baseline from first meaningful batch (after warmup)
        if self.initial_compression is None and self.batch_count >= self.config.warmup_batches:
            self.initial_compression = current_compression
            
        # Don't control during warmup
        if self.initial_compression is None:
            self._log_step(current_compression, 0.0)
            return self.current_ratio
            
        # Control: maintain initial compression ratio (diversity level)
        # error > 0 means compression improved (more redundant) = diversity dropped
        # We want to TIGHTEN vocab when this happens
        error = self.initial_compression - current_compression
        
        # Adjustment: positive error → tighten (decrease ratio)
        adjustment = -self.config.k_p * error
        
        self.current_ratio = np.clip(
            self.current_ratio + adjustment,
            self.config.min_ratio,
            self.config.max_ratio
        )
        
        self._log_step(current_compression, error)
        
        return self.current_ratio
    
    def _log_step(self, current_compression: float, error: float) -> None:
        """Log controller state for analysis."""
        self.history.append({
            'batch': self.batch_count,
            'compression_ratio': current_compression,
            'target_compression': self.initial_compression,
            'error': error,
            'vocab_ratio': self.current_ratio,
            'buffer_size': len(self.buffer),
        })
    
    def get_allowed_tokens(self) -> Optional[List[int]]:
        """
        Get allowed token IDs based on current vocab ratio.
        
        Returns:
            List of allowed token IDs, or None if no constraint (ratio >= 1.0)
        """
        if self.current_ratio >= 1.0:
            return None
        
        num_allowed = max(1, int(self._vocab_size * self.current_ratio))
        
        if self.config.use_topk:
            # TopK by token ID (lower IDs = more common tokens)
            allowed = list(range(num_allowed))
        else:
            # Random subset (for ablation)
            rng = np.random.RandomState(42)
            allowed = sorted(rng.choice(self._vocab_size, num_allowed, replace=False))
        
        # Always include special tokens
        allowed = self._ensure_special_tokens(allowed)
        allowed = self._ensure_format_tokens(allowed)
        
        return allowed
    
    def _ensure_special_tokens(self, allowed: List[int]) -> List[int]:
        """Ensure special tokens (EOS, PAD, etc.) are always allowed."""
        result = set(allowed)
        
        for attr in ['eos_token_id', 'pad_token_id', 'bos_token_id', 'unk_token_id']:
            token_id = getattr(self.tokenizer, attr, None)
            if token_id is not None:
                result.add(token_id)
        
        if hasattr(self.tokenizer, 'additional_special_tokens_ids'):
            result.update(self.tokenizer.additional_special_tokens_ids)
        
        return sorted(result)
    
    def _ensure_format_tokens(self, allowed: List[int]) -> List[int]:
        """Ensure critical formatting tokens for math problems are allowed."""
        result = set(allowed)
        
        critical_formats = [
            '<question>', '</question>',
            '\\boxed', '\\boxed{',
            '{', '}', '[', ']', '(', ')',
            '\\frac', '\\sqrt', '\\sum', '\\int',
            '\\left', '\\right', '\\cdot', '\\times',
            '$', '$$',
        ]
        
        for fmt in critical_formats:
            try:
                token_ids = self.tokenizer.encode(fmt, add_special_tokens=False)
                result.update(token_ids)
            except Exception:
                pass
        
        return sorted(result)
    
    def get_state(self) -> Dict:
        """Return current state for logging."""
        return {
            'vocab_ratio': self.current_ratio,
            'compression_ratio': self.compute_diversity(),
            'target_compression': self.initial_compression,
            'buffer_size': len(self.buffer),
            'batch_count': self.batch_count,
        }
    
    def save_history(self, path: str) -> None:
        """Save control history for analysis."""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump({
                'config': {
                    'buffer_size': self.config.buffer_size,
                    'k_p': self.config.k_p,
                    'min_ratio': self.config.min_ratio,
                    'max_ratio': self.config.max_ratio,
                    'warmup_batches': self.config.warmup_batches,
                },
                'metric': 'compression_ratio',
                'theory': 'Kolmogorov complexity / MDL',
                'history': self.history,
            }, f, indent=2)
    
    def __repr__(self) -> str:
        compression = self.compute_diversity()
        target = self.initial_compression
        target_str = f"{target:.3f}" if target is not None else "warmup"
        return (
            f"DiversityController("
            f"vocab_ratio={self.current_ratio:.2f}, "
            f"compression={compression:.3f}, "
            f"target={target_str})"
        )

