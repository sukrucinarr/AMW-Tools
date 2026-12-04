# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Canonical default meta-skills, one per suite.

Each entry becomes a ``<id>.md`` file on disk and a SQLite row. The
body goes into the Synthesizer prompt verbatim — so it must be pure
rules, no documentation / commentary / headers about what a meta-skill
is. The Skill YAML schema itself is fixed inside ``synthesize_skill``;
these bodies only carry the *domain-specific authoring wisdom*.
"""

from __future__ import annotations


_MBPP_BODY = """\
## Scope
Single-function Python from a prompt + assert. Each skill is one
reusable coding pattern the solver applies on a future task.

## Do
- One pattern per skill. If the trace shows two distinct idioms,
  split them — the router picks ONE skill per task.
- Ground every pitfall in an error actually seen in the cluster, not
  a generic warning.
- Prefer named stdlib idioms (collections.Counter, itertools.groupby,
  functools.lru_cache) over free-form advice.
- Name the trap, not the algorithm. "Guard against empty input"
  beats "reduce over the list".

## Don't
- Use language / benchmark words in signals_match (python, mbpp,
  function, assert). They match every task.
- Write positive platitudes ("follow best practices"). Negative
  constraints carry the signal.
- Restate the problem or quote test values — skills must generalise
  past the cluster they came from.
- Reference third-party packages; MBPP+ graders run stdlib only.
"""

_SWEBENCH_BODY = """\
## Scope
Real-repo issue resolution. Solver emits a unified diff, not a shell
session. Each skill is one reusable *workflow*: the shape of the
change, not the code.

## Do
- signals_match: 2-4 workflow-shape words (deprecation, version_bump,
  signature_change, traceback_keyerror). Abstract the failure class,
  not the traceback text.
- Frame key_insight as the *change pattern* — the solver decides
  the exact edit.
- Pitfalls are load-bearing. Write ≥3 negative constraints grounded
  in what went wrong in the cluster.
- Apply SWE-bench invariants: don't modify tests, add deps,
  change public API, or refactor unrelated code.

## Don't
- Use benchmark / language / framework words in signals_match
  (swebench, python, django, diff, patch).
- Put shell commands (pytest, grep, git) in key_insight — the solver
  produces a diff; shell output breaks the grader.
- Couple to a specific issue id, file path, or traceback line.
- Restate the issue text or quote the traceback verbatim.
"""


DEFAULT_METASKILLS: list[dict] = [
    {
        "id": "default_mbpp",
        "suite": "mbpp",
        "description": "Authoring guidance for MBPP+ pattern-level skills.",
        "body": _MBPP_BODY,
    },
    {
        "id": "default_swebench",
        "suite": "swebench",
        "description": "Authoring guidance for SWE-bench workflow-level skills.",
        "body": _SWEBENCH_BODY,
    },
]
