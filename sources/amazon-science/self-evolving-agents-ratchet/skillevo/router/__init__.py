# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Router: turn a task into a 0-or-1 skill selection via an LLM call.

Under the hood, a small-bank path passes every ACTIVE skill to the
LLM; a large-bank path pre-filters via TF-IDF ∪ embedding before
handing the shortlist to the LLM.
"""

from skillevo.router.embed_retriever import SkillEmbedRetriever
from skillevo.router.filter import SkillFilter
from skillevo.router.retriever import SkillRetriever
from skillevo.router.router import Router
from skillevo.router.selector import Selection, SkillSelector

__all__ = [
    "Router",
    "Selection",
    "SkillEmbedRetriever",
    "SkillFilter",
    "SkillRetriever",
    "SkillSelector",
]
