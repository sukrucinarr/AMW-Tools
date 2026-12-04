# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Lifecycle decisions for skills.

Invariant: retired (DEPRECATED) entries stay in the database with their
full evidence log; nothing is archived or deleted during a run.
MetaSkill retirement is handled inside ``MetaSynthesizer`` via the
single-active invariant, so there is no separate meta-skill curator.
"""

from skillevo.curator.conflict import ConflictDetector
from skillevo.curator.lifecycle import LifecycleCurator
from skillevo.curator.policy import LifecyclePolicy

__all__ = [
    "ConflictDetector",
    "LifecycleCurator",
    "LifecyclePolicy",
]
