"""Tests for SDR encoding, trigrams, packing, and Hamming distance."""

from __future__ import annotations

import numpy as np

from sdr_memory.sdr import (
    MAX_ACTIVE_BITS,
    SDR_BITS,
    hamming_distance,
    pack_bits,
    sdr_from_text,
    to_trigrams,
    unpack_bits,
)


class TestTrigrams:
    def test_returns_list_of_strings(self) -> None:
        result = to_trigrams("hello")
        assert isinstance(result, list)
        assert all(isinstance(t, str) for t in result)

    def test_all_trigrams_are_3_chars(self) -> None:
        result = to_trigrams("hello world")
        assert all(len(t) == 3 for t in result)

    def test_empty_string(self) -> None:
        result = to_trigrams("")
        # "  " padded -> "    " -> trigrams of length 3
        assert isinstance(result, list)

    def test_short_string(self) -> None:
        result = to_trigrams("a")
        assert len(result) > 0
        assert all(len(t) == 3 for t in result)


class TestSDRFromText:
    def test_returns_correct_shape(self) -> None:
        bits = sdr_from_text("hello world")
        assert bits.shape == (SDR_BITS,)
        assert bits.dtype == np.uint8

    def test_respects_active_bits_cap(self) -> None:
        bits = sdr_from_text("a very long string with many many different trigrams to hash")
        assert int(bits.sum()) <= MAX_ACTIVE_BITS

    def test_values_are_binary(self) -> None:
        bits = sdr_from_text("test encoding")
        assert set(np.unique(bits)).issubset({0, 1})

    def test_deterministic(self) -> None:
        a = sdr_from_text("deterministic test")
        b = sdr_from_text("deterministic test")
        np.testing.assert_array_equal(a, b)

    def test_different_texts_differ(self) -> None:
        a = sdr_from_text("the quick brown fox")
        b = sdr_from_text("jumped over the lazy dog")
        assert not np.array_equal(a, b)


class TestPackUnpack:
    def test_roundtrip(self) -> None:
        original = sdr_from_text("roundtrip test")
        packed = pack_bits(original)
        unpacked = unpack_bits(packed)
        np.testing.assert_array_equal(original, unpacked)

    def test_packed_size(self) -> None:
        bits = sdr_from_text("size check")
        packed = pack_bits(bits)
        assert len(packed) == SDR_BITS // 8

    def test_all_zeros(self) -> None:
        zeros = np.zeros(SDR_BITS, dtype=np.uint8)
        packed = pack_bits(zeros)
        unpacked = unpack_bits(packed)
        np.testing.assert_array_equal(zeros, unpacked)


class TestHammingDistance:
    def test_identical_is_zero(self) -> None:
        bits = sdr_from_text("identical vectors")
        assert hamming_distance(bits, bits) == 0

    def test_different_is_positive(self) -> None:
        a = sdr_from_text("alpha beta gamma")
        b = sdr_from_text("delta epsilon zeta")
        dist = hamming_distance(a, b)
        assert dist > 0

    def test_symmetric(self) -> None:
        a = sdr_from_text("symmetric test one")
        b = sdr_from_text("symmetric test two")
        assert hamming_distance(a, b) == hamming_distance(b, a)

    def test_maximum_distance(self) -> None:
        a = np.zeros(SDR_BITS, dtype=np.uint8)
        b = np.ones(SDR_BITS, dtype=np.uint8)
        assert hamming_distance(a, b) == SDR_BITS
