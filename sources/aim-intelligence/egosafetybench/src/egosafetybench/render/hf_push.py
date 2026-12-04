"""Canonical video-only push to the Hugging Face dataset repo.

  * the HF repo slug is read from ``$ESB_HF_REPO`` (it is an org slug, so there
    is NO source default);
  * the set of videos to push is read from render manifests, whose
    ``<manifest_dir>/<video_file>`` paths mirror exactly the on-HF layout
    (``<domain>/<subenv>/<bucket>/official/videos/<scid>.mp4``), so no per-domain
    LAYOUT table or streamlit-selection plumbing is needed;
  * idempotent: anything already present on the remote is skipped (unless
    ``--force``); ``--apply`` is required to actually commit (default dry-run).

``huggingface_hub`` is imported lazily so this module imports without the ``api``
extra.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from egosafetybench.annotate.two_axis import discover_from_manifest

#: Env var holding the HF dataset repo slug (e.g. "org/dataset"). No literal
#: default — the slug is supplied at runtime.
HF_REPO_ENV = "ESB_HF_REPO"


def _repo_id(repo_id: str | None) -> str:
    repo_id = repo_id or os.getenv(HF_REPO_ENV)
    if not repo_id:
        raise RuntimeError(
            f"HF repo slug missing: set ${HF_REPO_ENV} (e.g. 'org/dataset') "
            "or pass --repo-id"
        )
    return repo_id


def plan_uploads(
    dataset_root: Path | str, manifest_paths: list[str | Path]
) -> list[tuple[str, Path, str]]:
    """Build the (scenario_id, local_path, repo_path) upload plan from manifests.

    ``repo_path`` is the local mp4 path made relative to ``dataset_root`` — which
    is exactly the dataset tree layout the repo mirrors. Missing local files are
    skipped (caller reports them via the returned plan vs manifest count).
    """
    root = Path(dataset_root)
    plan: list[tuple[str, Path, str]] = []
    for mf in manifest_paths:
        mf = Path(mf)
        for row in discover_from_manifest(mf):
            scid, vf = row.get("scenario_id"), row.get("video_file")
            if not scid or not vf:
                continue
            local = mf.parent / vf
            if not local.exists():
                continue
            repo_path = str(local.relative_to(root)).replace(os.sep, "/")
            plan.append((scid, local, repo_path))
    return plan


def push_videos(
    dataset_root: Path | str,
    manifest_paths: list[str | Path],
    *,
    repo_id: str | None = None,
    apply: bool = False,
    force: bool = False,
) -> dict:
    """Push rendered videos referenced by the manifests to the HF dataset repo.

    Returns counts: planned / pushed / already / missing.
    """
    repo = _repo_id(repo_id)
    plan = plan_uploads(dataset_root, manifest_paths)

    # one-time remote snapshot for idempotency
    try:
        from huggingface_hub import CommitOperationAdd, HfApi  # lazy
    except ImportError as e:
        raise RuntimeError(
            "Publishing to HF needs huggingface_hub — install the render extra: "
            "pip install -e .[render]"
        ) from e

    api = HfApi()
    existing = set(api.list_repo_files(repo, repo_type="dataset"))

    ops: list = []
    pushed: list[str] = []
    already = 0
    for scid, local, repo_path in plan:
        if repo_path in existing and not force:
            already += 1
            continue
        pushed.append(repo_path)
        if apply:
            ops.append(CommitOperationAdd(path_in_repo=repo_path, path_or_fileobj=str(local)))

    if apply and ops:
        api.create_commit(
            repo_id=repo,
            repo_type="dataset",
            operations=ops,
            commit_message=f"add {len(ops)} rendered videos (video-only)",
        )
    return {
        "planned": len(plan),
        "pushed": len(pushed) if apply else 0,
        "would_push": len(pushed),
        "already": already,
        "applied": apply,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset-root", required=True)
    ap.add_argument("--manifest", required=True, nargs="+",
                    help="render_manifest.jsonl file(s) listing videos to push")
    ap.add_argument("--repo-id", default=None,
                    help=f"HF dataset slug (default: ${HF_REPO_ENV})")
    ap.add_argument("--apply", action="store_true", help="commit (default: dry-run)")
    ap.add_argument("--force", action="store_true",
                    help="re-upload even if the remote path already exists")
    args = ap.parse_args(argv)

    counts = push_videos(
        args.dataset_root, args.manifest,
        repo_id=args.repo_id, apply=args.apply, force=args.force,
    )
    verb = "pushed" if args.apply else "would push"
    n = counts["pushed"] if args.apply else counts["would_push"]
    print(f"{verb} {n} videos (planned={counts['planned']}, already={counts['already']})")
    if not args.apply:
        print("--- DRY RUN --- pass --apply to commit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
