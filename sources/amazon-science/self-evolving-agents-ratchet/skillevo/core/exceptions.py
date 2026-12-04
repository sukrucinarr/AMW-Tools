# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
class SkillEvoError(Exception):
    """Root exception for all errors raised by this package."""


class SkillValidationError(SkillEvoError):
    """Raised when a skill fails format or validation checks."""


class ExecutionTimeoutError(SkillEvoError):
    """Raised when a skill execution exceeds its timeout."""


class CircularDependencyError(SkillEvoError):
    """Raised when skill dependencies form a cycle."""


class StorageError(SkillEvoError):
    """Raised on storage-layer failures."""
