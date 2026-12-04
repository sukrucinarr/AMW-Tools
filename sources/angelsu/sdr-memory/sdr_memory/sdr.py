"""SDR encoding: trigram hashing, bit packing, and Hamming distance."""

from __future__ import annotations

import numpy as np

SDR_BITS = 4096
SDR_BYTES = SDR_BITS // 8  # 512
MAX_ACTIVE_BITS = 80


def to_trigrams(text: str) -> list[str]:
    """Extract character-level trigrams from text.

    Pads with two spaces on each side so that leading/trailing characters
    are represented.

    >>> to_trigrams("hi")
    ['  h', ' hi', 'hi ', 'i  ']
    """
    s = f"  {text.lower()}  "
    return [s[i : i + 3] for i in range(max(0, len(s) - 2))]


def sdr_from_text(text: str, n_bits: int = SDR_BITS, cap: int = MAX_ACTIVE_BITS) -> np.ndarray:
    """Encode text as a sparse binary vector using trigram hashing.

    Each trigram is hashed to a bit position. If more than ``cap`` bits are
    active, the lowest indices are kept for deterministic sparsity.

    Returns a uint8 array of shape ``(n_bits,)`` with values 0 or 1.
    """
    bits = np.zeros(n_bits, dtype=np.uint8)
    idxs: set[int] = set()
    for tri in to_trigrams(text):
        idx = hash(tri) % n_bits
        idxs.add(idx)
    if len(idxs) > cap:
        idxs = set(sorted(idxs)[:cap])  # deterministic sparsity cap
    for idx in idxs:
        bits[idx] = 1
    return bits


def pack_bits(bits: np.ndarray) -> bytes:
    """Pack a uint8 bit-array into a compact bytes representation."""
    packed = np.packbits(bits, bitorder="little")
    return packed.tobytes()


def unpack_bits(blob: bytes, n_bits: int = SDR_BITS) -> np.ndarray:
    """Unpack bytes back into a uint8 bit-array."""
    arr = np.frombuffer(blob, dtype=np.uint8)
    bits = np.unpackbits(arr, bitorder="little")[:n_bits]
    return bits.astype(np.uint8)


def hamming_distance(a: np.ndarray, b: np.ndarray) -> int:
    """Compute Hamming distance between two uint8 bit-arrays."""
    x = np.bitwise_xor(a, b)
    return int(np.sum(x))
