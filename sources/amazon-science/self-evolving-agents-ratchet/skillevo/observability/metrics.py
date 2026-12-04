# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Tiny metric sink abstraction so we can swap in statsd/prom later."""

from __future__ import annotations

from collections import defaultdict
from typing import Protocol


class MetricSink(Protocol):
    def incr(self, name: str, value: float = 1.0, **tags) -> None: ...
    def timing(self, name: str, ms: float, **tags) -> None: ...


class NullMetricSink:
    def incr(self, name: str, value: float = 1.0, **tags) -> None: ...
    def timing(self, name: str, ms: float, **tags) -> None: ...


class InMemoryMetricSink:
    def __init__(self) -> None:
        self.counts: dict[str, float] = defaultdict(float)
        self.timings: dict[str, list[float]] = defaultdict(list)

    def incr(self, name: str, value: float = 1.0, **tags) -> None:
        self.counts[_key(name, tags)] += value

    def timing(self, name: str, ms: float, **tags) -> None:
        self.timings[_key(name, tags)].append(ms)


def _key(name: str, tags: dict) -> str:
    if not tags:
        return name
    return name + "|" + ",".join(f"{k}={v}" for k, v in sorted(tags.items()))
