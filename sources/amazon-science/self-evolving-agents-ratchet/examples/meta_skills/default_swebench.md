---
id: default_swebench
description: Authoring guidance for SWE-bench workflow-level skills.
suite: swebench
status: active
---
## Scope
Real-repo GitHub issue resolution: localize → understand → fix → test.
Each skill is one reusable workflow, not a code pattern.

## Do
- signals_match: error type, traceback shape, or file-path hint.
- applies_when: when this workflow applies (e.g. "deprecation warning
  with backward-compat risk").
- key_insight: the workflow in 3-7 steps; include concrete commands
  where useful (pytest -k ..., git log ..., grep ...).
- common_pitfalls: ≥3, phrased as negative constraints. Cover the
  standard traps: "don't modify tests to make them pass", "don't add
  new deps", "don't change public API signatures".
- verify_before_returning: adjacent tests still pass; only the target
  files changed.

## Don't
- Couple to a specific issue id ("fix #1234"); skills must be reusable.
- Use only positive directives; pitfalls are the load-bearing field.
- Refactor code unrelated to the failing test.
- Restate the issue text.
