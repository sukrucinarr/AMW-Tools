# Benchmark leak guard

Experiment 09's 852 new items are the Tacit benchmark (https://github.com/tacit-bench/tacit). 200 of them are public
in its dev split; the other **652 form the hidden test split and must never be pushed to this public repo** (texts,
labels, labeler answers, review sheets, per-item predictions or item ids). The full, unsanitised history of
experiments 09 and 10 is kept only in the local branch `backup/exp09-10-full`, which must never be pushed. The test
data itself lives in the private repo `../tacit-private` (`data/test/`).

## The guard

`tools/benchmark_leak_guard.py`, run by the local `pre-push` hook (`.git/hooks/pre-push`, not versioned; recreate it
in a fresh clone with the snippet below).

1. Loads the hidden test split from `../tacit-private/data/test/` (override with `TACIT_PRIVATE`): the 652 item ids,
   and every 6-word shingle (lower-cased word 6-grams) of each item's state, question and options and of the free text
   in `labels.jsonl` (writer rationale, labeler reasons) and in the notes of `adjudication.jsonl`.
2. Drops shingles that also occur in public text: the Tacit dev split (`../tacit/data/dev/*.jsonl`, override with
   `TACIT_PUBLIC`; items share template headers and questions) and every file already published on `origin/main`
   (override with `LEAK_GUARD_BASE`; experiments 03/04 share phrasing with the new items).
3. For every commit being pushed (the pushed range from the hook's stdin, else `origin/main..HEAD`), scans every added
   or modified blob and the commit message for any test id as a whole word (e.g. `ABC-012`; experiments 03/04 ids
   such as `D22` or `BNK08` do not match) and for any remaining test shingle.
4. Any hit blocks the push and prints the file, the ids and example shingles. If the private data cannot be loaded
   the guard refuses (fails closed).

Manual runs:

```bash
python3 tools/benchmark_leak_guard.py --range origin/main..HEAD   # what a push would send
python3 tools/benchmark_leak_guard.py --tree HEAD                 # the whole current tree
```

Hook (`.git/hooks/pre-push`, `chmod +x`):

```sh
#!/bin/sh
exec python3 "$(git rev-parse --show-toplevel)/tools/benchmark_leak_guard.py" --pre-push
```

## Limits

The guard catches verbatim reuse (ids, or six consecutive words of a test text). It does not catch paraphrases,
per-item outputs keyed only by row number, or numeric fingerprints. So the rule stays: per-item files for new
experiment 09 items do not go into this repo at all; describe errors generically ("an amount exactly equal to the
threshold"), and link to Tacit for item-level data. Do not bypass with `--no-verify`.
