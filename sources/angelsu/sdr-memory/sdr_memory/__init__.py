"""SDR Memory — long-term memory for LLM agents using Sparse Distributed Representations."""

from sdr_memory.memory import MemoryDaemon, MemoryStore
from sdr_memory.salience import is_salient
from sdr_memory.sdr import (
    SDR_BITS,
    SDR_BYTES,
    MAX_ACTIVE_BITS,
    hamming_distance,
    pack_bits,
    sdr_from_text,
    to_trigrams,
    unpack_bits,
)

# Convenience alias
SDRMemory = MemoryStore

__all__ = [
    "SDRMemory",
    "MemoryStore",
    "MemoryDaemon",
    "is_salient",
    "SDR_BITS",
    "SDR_BYTES",
    "MAX_ACTIVE_BITS",
    "to_trigrams",
    "sdr_from_text",
    "pack_bits",
    "unpack_bits",
    "hamming_distance",
]
