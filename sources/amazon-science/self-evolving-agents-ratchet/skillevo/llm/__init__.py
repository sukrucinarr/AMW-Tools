# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""AWS Bedrock LLM + embedding clients.

Completions: Converse API with ``global.anthropic.claude-opus-4-7`` (+
``global.anthropic.claude-sonnet-4-6`` fallback). Embeddings:
``global.cohere.embed-v4:0``. Requires ``pip install 'skillevo[bedrock]'``
and AWS credentials (``AWS_REGION`` + the usual SDK credential chain).
"""

from skillevo.llm.client import LLMClient, get_llm_client
from skillevo.llm.embedding import Embedder, get_embedder
from skillevo.llm.prompts import PROMPTS

__all__ = [
    "Embedder",
    "LLMClient",
    "PROMPTS",
    "get_embedder",
    "get_llm_client",
]
