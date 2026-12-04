---
id: default_mbpp
description: Authoring guidance for MBPP+ pattern-level skills.
suite: mbpp
status: active
---
## Scope
Single-function Python from a prompt + assert example. Each skill is
one reusable coding pattern.

## Do
- signals_match: 2-4 pattern words (sliding_window, counter, two_pointer).
- applies_when: the task shape the pattern fits, not its difficulty.
- key_insight: name the idiom and the stdlib tool (collections.Counter,
  itertools.groupby, functools.lru_cache).
- common_pitfalls: ≥1 observed from the failure trace (off-by-one,
  empty input, int vs tuple return shape).
- verify_before_returning: a concrete post-check (types, edge cases).

## Don't
- Mix multiple patterns in one skill (split them).
- Use third-party libraries; stdlib only.
- Write "follow best practices" / "understand the problem" / other
  vague guidance.
- Repeat the problem statement.
- Produce skills whose procedure is more than ~10 lines of code.
