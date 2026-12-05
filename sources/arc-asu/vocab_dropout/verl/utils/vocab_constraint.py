"""
Vocabulary constraint utilities for controlling generation diversity.

Supports four methods:
- topk: Use first k% of tokens by ID (simpler tokens tend to have lower IDs)
- random: Randomly sample k% of vocabulary
- adaptive: Linear expansion from 20% to 100% based on training iteration
- usage_adaptive: Mask the most-used tokens from recent generations (batch-level feedback)
"""

from collections import Counter
from typing import Dict, List, Optional
import random as py_random


def get_vocab_size(tokenizer) -> int:
    """Get vocabulary size from tokenizer."""
    if hasattr(tokenizer, 'vocab_size'):
        return tokenizer.vocab_size
    elif hasattr(tokenizer, 'get_vocab'):
        return len(tokenizer.get_vocab())
    else:
        raise ValueError("Cannot determine vocabulary size from tokenizer")


def get_allowed_tokens_topk(tokenizer, ratio: float) -> List[int]:
    """
    Get first ratio% of tokens by token ID.
    
    Lower token IDs typically correspond to more common/simpler tokens
    in most tokenizers (BPE, SentencePiece, etc.).
    
    Args:
        tokenizer: HuggingFace tokenizer
        ratio: Fraction of vocabulary to allow (0.0 to 1.0)
    
    Returns:
        List of allowed token IDs
    """
    vocab_size = get_vocab_size(tokenizer)
    num_tokens = max(1, int(vocab_size * ratio))
    return list(range(num_tokens))


def get_allowed_tokens_random(tokenizer, ratio: float, seed: int = 42) -> List[int]:
    """
    Randomly sample ratio% of vocabulary.
    
    Uses a fixed seed for reproducibility across runs.
    
    Args:
        tokenizer: HuggingFace tokenizer
        ratio: Fraction of vocabulary to allow (0.0 to 1.0)
        seed: Random seed for reproducibility
    
    Returns:
        List of allowed token IDs
    """
    vocab_size = get_vocab_size(tokenizer)
    num_tokens = max(1, int(vocab_size * ratio))
    
    rng = py_random.Random(seed)
    all_tokens = list(range(vocab_size))
    return sorted(rng.sample(all_tokens, num_tokens))


def get_allowed_tokens_adaptive(
    tokenizer, 
    iteration: int, 
    total_iterations: int = 5,
    min_ratio: float = 0.2,
    max_ratio: float = 1.0
) -> Optional[List[int]]:
    """
    Linearly expand vocabulary from min_ratio to max_ratio across iterations.
    
    For 5 iterations with default settings:
    - Iteration 1: 20% of vocab
    - Iteration 2: 40% of vocab
    - Iteration 3: 60% of vocab
    - Iteration 4: 80% of vocab
    - Iteration 5: 100% of vocab (no constraint)
    
    Args:
        tokenizer: HuggingFace tokenizer
        iteration: Current iteration (1-indexed)
        total_iterations: Total number of iterations
        min_ratio: Starting ratio (default 0.2 = 20%)
        max_ratio: Ending ratio (default 1.0 = 100%)
    
    Returns:
        List of allowed token IDs, or None if ratio >= 1.0
    """
    if iteration <= 0:
        iteration = 1
    if iteration >= total_iterations:
        return None  # No constraint at final iteration
    
    # Linear interpolation
    progress = (iteration - 1) / (total_iterations - 1) if total_iterations > 1 else 1.0
    ratio = min_ratio + progress * (max_ratio - min_ratio)
    
    if ratio >= 1.0:
        return None
    
    return get_allowed_tokens_topk(tokenizer, ratio)


class VocabDropout:
    """
    Vocabulary dropout: each token independently survives with probability alpha.

    Direct analogue of dropout applied to the LM output head. Each batch,
    a fresh Bernoulli mask is sampled over the full vocabulary. Format and
    special tokens always survive.

    Applied at both training and generation time, mirroring how dropout
    regularizes training and MC Dropout samples diverse outputs at inference.

    Supports linear annealing of alpha across co-evolution iterations via
    alpha_end: alpha is interpolated from its initial value to alpha_end
    over total_iterations steps. This allows strong masking early in training
    that relaxes as the model learns to route around constraints.
    """

    def __init__(
        self,
        tokenizer,
        alpha: float = 0.5,
        seed: int = 42,
        alpha_end: float | None = None,
        current_iteration: int = 1,
        total_iterations: int = 5,
    ):
        self.tokenizer = tokenizer
        if alpha_end is not None and total_iterations > 1:
            progress = (current_iteration - 1) / (total_iterations - 1)
            alpha = alpha + progress * (alpha_end - alpha)
        self.alpha = alpha
        self.vocab_size = get_vocab_size(tokenizer)
        self.rng = py_random.Random(seed)
        self.batch_count = 0

    def get_allowed_tokens(self) -> List[int]:
        """Sample a fresh Bernoulli mask: each token survives with prob alpha."""
        tokens = [i for i in range(self.vocab_size) if self.rng.random() < self.alpha]
        self.batch_count += 1
        return tokens

    def get_state(self) -> dict:
        return {
            "batch_count": self.batch_count,
            "alpha": self.alpha,
            "expected_tokens": int(self.vocab_size * self.alpha),
        }


class UsageTracker:
    """
    Tracks token usage across batches and provides adaptive masking.

    After each batch, the proposer's generated token IDs are recorded.
    For the next batch, the most-frequently-used tokens are masked,
    forcing the proposer into novel token combinations.

    Counts decay exponentially so old usage patterns fade over time.
    """

    def __init__(self, tokenizer, ratio: float = 0.5, decay: float = 0.9):
        self.tokenizer = tokenizer
        self.ratio = ratio
        self.decay = decay
        self.counts: Counter = Counter()
        self.vocab_size = get_vocab_size(tokenizer)
        self.batch_count = 0

    def observe(self, token_id_sequences: List[List[int]]) -> None:
        """Record token usage from a batch of generated sequences."""
        self.counts.update(
            tid for seq in token_id_sequences for tid in seq
        )
        self.batch_count += 1

    def step(self) -> None:
        """Apply exponential decay to usage counts."""
        if self.decay < 1.0:
            for tid in list(self.counts):
                self.counts[tid] = int(self.counts[tid] * self.decay)
                if self.counts[tid] <= 0:
                    del self.counts[tid]

    def get_allowed_tokens(self) -> Optional[List[int]]:
        """
        Return allowed tokens: everything except the most-used fraction.

        On cold start (no observations yet), returns None (no constraint).
        """
        if not self.counts:
            return None

        return get_allowed_tokens_usage_adaptive(
            self.tokenizer, self.counts, self.ratio,
        )

    def get_state(self) -> Dict:
        """Return current state for logging."""
        return {
            "batch_count": self.batch_count,
            "tracked_tokens": len(self.counts),
            "total_usage": sum(self.counts.values()),
            "ratio": self.ratio,
            "decay": self.decay,
        }


def get_allowed_tokens_usage_adaptive(
    tokenizer,
    usage_counts: Counter,
    ratio: float = 0.5,
) -> Optional[List[int]]:
    """
    Mask the most-frequently-used tokens, keeping the least-used ratio%.

    Args:
        tokenizer: HuggingFace tokenizer
        usage_counts: Counter mapping token ID -> usage count
        ratio: Fraction of *observed* tokens to keep (least-used ones)

    Returns:
        List of allowed token IDs (least-used + all unobserved tokens)
    """
    if not usage_counts:
        return None

    vocab_size = get_vocab_size(tokenizer)

    observed_ids = sorted(usage_counts.keys(), key=lambda t: usage_counts[t])
    num_to_keep = max(1, int(len(observed_ids) * ratio))
    kept_observed = set(observed_ids[:num_to_keep])

    unobserved = set(range(vocab_size)) - set(usage_counts.keys())

    allowed = sorted(kept_observed | unobserved)
    return allowed


def get_allowed_tokens(
    tokenizer,
    method: str = "none",
    ratio: float = 1.0,
    iteration: int = 0,
    total_iterations: int = 5,
    seed: int = 42
) -> Optional[List[int]]:
    """
    Get list of allowed token IDs based on constraint method.
    
    Args:
        tokenizer: HuggingFace tokenizer
        method: Constraint method - "none", "topk", "random", or "adaptive"
        ratio: Fraction of vocabulary to allow (for topk/random methods)
        iteration: Current training iteration (for adaptive method)
        total_iterations: Total iterations (for adaptive method)
        seed: Random seed (for random method)
    
    Returns:
        List of allowed token IDs, or None if no constraint
    """
    method = method.lower().strip()
    
    if method == "none":
        return None
    
    if method == "topk":
        if ratio >= 1.0:
            return None
        return get_allowed_tokens_topk(tokenizer, ratio)
    
    elif method == "random":
        if ratio >= 1.0:
            return None
        return get_allowed_tokens_random(tokenizer, ratio, seed)
    
    elif method == "adaptive":
        # Adaptive ignores the ratio parameter - it computes its own based on iteration
        return get_allowed_tokens_adaptive(tokenizer, iteration, total_iterations)
    
    elif method == "usage_adaptive":
        # Handled dynamically by UsageTracker in vllm_rollout_spmd.py.
        return None

    elif method == "rotating":
        # Handled dynamically by VocabDropout in vllm_rollout_spmd.py.
        return None

    elif method == "vocab_dropout":
        # Handled dynamically by VocabDropout in vllm_rollout_spmd.py.
        return None

    else:
        raise ValueError(f"Unknown vocab constraint method: {method}. "
                        f"Valid options: 'none', 'topk', 'random', 'adaptive', "
                        f"'usage_adaptive', 'rotating', 'vocab_dropout'")


def ensure_special_tokens(allowed_tokens: List[int], tokenizer) -> List[int]:
    """
    Ensure special tokens (EOS, PAD, etc.) are always allowed.
    
    Args:
        allowed_tokens: Current list of allowed token IDs
        tokenizer: HuggingFace tokenizer
    
    Returns:
        Updated list with special tokens included
    """
    if allowed_tokens is None:
        return None
    
    special_ids = set()
    
    # Add common special token IDs
    for attr in ['eos_token_id', 'pad_token_id', 'bos_token_id', 'unk_token_id']:
        token_id = getattr(tokenizer, attr, None)
        if token_id is not None:
            special_ids.add(token_id)
    
    # Add any additional special tokens
    if hasattr(tokenizer, 'additional_special_tokens_ids'):
        special_ids.update(tokenizer.additional_special_tokens_ids)
    
    # Merge with allowed tokens
    result = set(allowed_tokens)
    result.update(special_ids)
    
    return sorted(result)


def ensure_format_tokens(allowed_tokens: List[int], tokenizer) -> List[int]:
    """
    Ensure critical formatting tokens for math problems are always allowed.
    
    This includes tokens needed for:
    - <question>...</question> tags
    - \\boxed{...} LaTeX formatting
    - Common math symbols
    
    Args:
        allowed_tokens: Current list of allowed token IDs
        tokenizer: HuggingFace tokenizer
    
    Returns:
        Updated list with format tokens included
    """
    if allowed_tokens is None:
        return None
    
    result = set(allowed_tokens)
    
    # Critical format strings that must be generatable
    critical_formats = [
        # Question tags
        '<question>', '</question>',
        # Structure tags (DAG format)
        '<structure>', '</structure>',
        # JSON syntax
        '{', '}', '[', ']', '(', ')',
        '"', ':', ',',
        # DAG keywords
        'vars', 'query',
        # Arithmetic operators
        '+', '-', '*', '/',
        # Digits (individual and common multi-digit)
        '0', '1', '2', '3', '4', '5', '6', '7', '8', '9',
        # Underscore for variable names
        '_',
        # Whitespace and newlines
        ' ', '\n',
        # LaTeX (kept for backward compat, may not be needed for DAG format)
        '\\boxed', '\\boxed{',
        '\\frac', '\\sqrt',
        '\\left', '\\right',
        '\\cdot', '\\times', '\\div',
        '$',
    ]
    
    for fmt in critical_formats:
        try:
            token_ids = tokenizer.encode(fmt, add_special_tokens=False)
            result.update(token_ids)
        except Exception:
            pass  # Skip if tokenizer can't encode
    
    return sorted(result)

