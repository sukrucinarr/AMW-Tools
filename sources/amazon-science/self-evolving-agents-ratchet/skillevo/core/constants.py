# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Non-configurable constants used across the package."""

SKILL_FILE_SUFFIX = ".yaml"
META_SKILL_FILE_SUFFIX = ".yaml"
DEFAULT_SEED_SKILL_AUTHOR = "human"
DEFAULT_SYNTHESIZED_SKILL_AUTHOR = "synth"

# Sentinel skill_id for capsules that record a failure before any skill
# was selected (e.g. empty-output from the agent, harness errors). Using
# a shared constant keeps these capsules findable by the aggregator and
# curator, which treat them as "ran but nothing to score".
NO_SKILL_SENTINEL = "(none)"
