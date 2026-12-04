#!/usr/bin/env python3
"""Content-based guard against leaking the hidden Tacit test split.

Loads the hidden test items (ids, states, questions, options) and their label
rationales from a private checkout of the benchmark (default ../tacit-private,
override with TACIT_PRIVATE), builds 6-word shingles of every test text, drops
shingles that also occur in public text (the Tacit dev split, default ../tacit,
override with TACIT_PUBLIC) or in the already-published tree (LEAK_GUARD_BASE,
default origin/main), and then scans git blobs for:
  * any hidden-test item id (e.g. ABC-012), as a whole word
  * any remaining distinctive shingle of a hidden-test text

Usage:
  benchmark_leak_guard.py --range origin/main..HEAD   # blobs added/changed by these commits
  benchmark_leak_guard.py --tree HEAD                 # every blob in a tree
  benchmark_leak_guard.py --pre-push                  # read pre-push stdin refs
Exit 1 on any hit (or if the private data cannot be loaded: fail closed).
"""
import json, os, re, subprocess, sys
from pathlib import Path

N = 6
REPO = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
PRIV = Path(os.environ.get("TACIT_PRIVATE", REPO.parent / "tacit-private"))
PUB = Path(os.environ.get("TACIT_PUBLIC", REPO.parent / "tacit"))
ZERO = "0" * 40
WORD = re.compile(r"\w+", re.UNICODE)


def words(s):
    return WORD.findall(s.lower())


def shingles(s):
    w = words(s)
    return {" ".join(w[i:i + N]) for i in range(len(w) - N + 1)}


def item_texts(it):
    yield it.get("state", "")
    yield it.get("question", "")
    for o in it.get("options", []) or []:
        yield o.get("text", "") if isinstance(o, dict) else str(o)


def label_texts(rec):
    # every free-text field (writer rationale, labeler reasons, notes)
    if isinstance(rec, dict):
        for k, v in rec.items():
            if k in ("id", "gold", "answer", "model", "who", "commit", "date", "event", "stratum", "decision", "set", "family"):
                continue
            yield from label_texts(v)
    elif isinstance(rec, list):
        for v in rec:
            yield from label_texts(v)
    elif isinstance(rec, str) and len(rec.split()) >= N:
        yield rec


def load():
    test_dir = PRIV / "data" / "test"
    items = [json.loads(l) for l in open(test_dir / "items.jsonl", encoding="utf-8") if l.strip()]
    ids = {it["id"] for it in items}
    secret = {}
    for it in items:
        for t in item_texts(it):
            for sh in shingles(t):
                secret.setdefault(sh, it["id"])
    for fn in ("labels.jsonl", "adjudication.jsonl"):
        p = test_dir / fn
        if p.exists():
            for l in open(p, encoding="utf-8"):
                if l.strip():
                    rec = json.loads(l)
                    for t in label_texts(rec):
                        for sh in shingles(t):
                            secret.setdefault(sh, rec.get("id", "?"))
    public = set()
    for p in sorted((PUB / "data" / "dev").glob("*.jsonl")) if (PUB / "data" / "dev").exists() else []:
        public |= shingles(p.read_text(encoding="utf-8"))
    # text already public in this repo's published history is not a new leak
    # (old exp 03/04 items share template phrasing with the new ones)
    base = os.environ.get("LEAK_GUARD_BASE", "origin/main")
    try:
        for line in git("ls-tree", "-r", base).decode().splitlines():
            meta, path = line.split("\t", 1)
            if meta.split()[1] == "blob":
                public |= shingles(git("cat-file", "-p", meta.split()[2]).decode("utf-8", "replace"))
    except subprocess.CalledProcessError:
        print(f"leak guard: base {base} not found, not whitelisting published text", file=sys.stderr)
    secret = {k: v for k, v in secret.items() if k not in public}
    if len(ids) < 100 or len(secret) < 1000:
        raise SystemExit(f"leak guard: test data looks incomplete ({len(ids)} ids, {len(secret)} shingles); refusing")
    id_re = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(sorted(map(re.escape, ids), key=len, reverse=True)) + r")(?![0-9])")
    return id_re, secret


def git(*a):
    return subprocess.check_output(["git", *a], cwd=REPO)


def blobs_in_range(rng):
    out = {}
    for c in git("rev-list", rng).decode().split():
        diff = git("diff-tree", "-r", "--root", "--no-renames", "--diff-filter=AM", c).decode()
        for line in diff.splitlines():
            if not line.startswith(":"):
                continue
            meta, path = line.split("\t", 1)
            sha = meta.split()[3]
            if sha != ZERO:
                out[(sha, path)] = c[:7]
        # also scan the commit message
        out[("msg:" + c, "(commit message)")] = c[:7]
    return out


def blobs_in_tree(ref):
    out = {}
    for line in git("ls-tree", "-r", ref).decode().splitlines():
        meta, path = line.split("\t", 1)
        mode, typ, sha = meta.split()
        if typ == "blob":
            out[(sha, path)] = ref
    return out


def content(sha):
    if sha.startswith("msg:"):
        return git("log", "-1", "--format=%B", sha[4:]).decode("utf-8", "replace")
    return git("cat-file", "-p", sha).decode("utf-8", "replace")


def scan(blobs, id_re, secret):
    hits = []
    for (sha, path), where in sorted(blobs.items(), key=lambda kv: kv[0][1]):
        txt = content(sha)
        ids = sorted(set(id_re.findall(txt)))
        sh = shingles(txt) & secret.keys()
        if ids or sh:
            ex = sorted(sh)[:3]
            hits.append((where, path, ids, len(sh), ex, sorted({secret[s] for s in sh})[:10]))
    return hits


def main():
    a = sys.argv[1:]
    blobs = {}
    if not a or a[0] == "--pre-push":
        lines = sys.stdin.read().split("\n") if a else []
        rngs = []
        for l in lines:
            p = l.split()
            if len(p) != 4 or p[1] == ZERO:
                continue
            local, remote = p[1], p[3]
            rngs.append(f"{remote}..{local}" if remote != ZERO else local)
        if not rngs:
            rngs = ["origin/main..HEAD"]
        for r in rngs:
            if r.count("..") == 0:
                # new remote branch: everything not already on any remote
                cs = git("rev-list", r, "--not", "--remotes").decode().split()
                for c in cs:
                    blobs.update(blobs_in_range(f"{c}^!"))
            else:
                blobs.update(blobs_in_range(r))
    elif a[0] == "--range":
        blobs = blobs_in_range(a[1])
    elif a[0] == "--tree":
        blobs = blobs_in_tree(a[1])
    else:
        raise SystemExit(__doc__)
    id_re, secret = load()
    hits = scan(blobs, id_re, secret)
    print(f"leak guard: scanned {len(blobs)} blobs/messages against {len(secret)} hidden-test shingles", file=sys.stderr)
    for where, path, ids, nsh, ex, src in hits:
        print(f"HIT {where} {path}: ids={ids[:10]}{'...' if len(ids) > 10 else ''} shingles={nsh} from={src} e.g. {ex}", file=sys.stderr)
    if hits:
        print(f"BLOCKED: {len(hits)} file(s) contain hidden Tacit test-split content. See BENCHMARK_LEAK_GUARD.md.", file=sys.stderr)
        return 1
    print("leak guard: clean", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
