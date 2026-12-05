#!/usr/bin/env python3
"""Search Awesome-REA's public metadata exports. Python 3.9+, standard library."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.request import Request, urlopen


API = "https://awesomerea.org/api/v1"
CACHE_TTL = 24 * 60 * 60
MAX_EXPORT = 64 * 1024 * 1024
ERRORS = (ValueError, OSError, http.client.HTTPException)


def download(url, limit):
    request = Request(url, headers={"User-Agent": "DevFlow-Kit/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=25) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"oversized response from {url}")
    return data


def object_from(raw):
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def check_descriptor(meta, collection):
    if (meta.get("url") != f"{API}/{collection}.json"
            or not isinstance(meta.get("version"), str) or not meta["version"].startswith("1.")
            or not isinstance(meta.get("generated_at"), str) or not meta["generated_at"]
            or not isinstance(meta.get("sha256"), str) or not re.fullmatch("[0-9a-f]{64}", meta["sha256"])
            or type(meta.get("bytes")) is not int or not 0 < meta["bytes"] <= MAX_EXPORT
            or type(meta.get("records")) is not int or meta["records"] < 0):
        raise ValueError(f"invalid Awesome-REA v1 descriptor for {collection}")


def strings(values):
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ValueError("expected a list of strings")
    return values


def candidate_result(row):
    if row.get("review_status") != "unreviewed":
        raise ValueError("unexpected candidate review status")
    # The v1 candidate schema only guarantees identification and review metadata.
    text = {k: v for k, v in row.items() if isinstance(v, str) and v.strip()}
    evidence = [text["readme_url"]] if "readme_url" in text else []
    listings = row.get("listings")
    if isinstance(listings, list):
        for listing in listings:
            link = listing.get("evidence_url") if isinstance(listing, dict) else None
            if isinstance(link, str) and link.strip():
                evidence.append(link)
    item = {
        "collection": "candidates", "id": text["id"], "url": text["url"],
        "name": text.get("full_name") or text.get("name") or text["url"],
        "description": text.get("description") or text.get("reproduced", ""),
        "review_status": "unreviewed", "verification": text["verification"],
        "evidence_urls": list(dict.fromkeys(evidence)), "targets": [],
        "runtime_tested": row.get("runtime_tested") if isinstance(row.get("runtime_tested"), bool) else None,
    }
    for key in ("kind", "category", "kind_hint", "class", "entry_url", "observed_at", "candidate_type",
                "scope_limitations_en", "evidence_status", "license"):
        if key in text:
            item[key] = text[key]
    for key in ("targets", "topics", "requirements", "requirement_facets"):
        if isinstance(row.get(key), list):
            item[key] = [v for v in row[key] if isinstance(v, str)]
    if "source_unavailable" in row:
        item["source_unavailable"] = row["source_unavailable"]
    return item


def result(row, collection):
    """Keep publisher review, evidence and runtime claims distinct for every result."""
    if collection == "candidates":
        return candidate_result(row)
    if (row.get("verification") != "source-reviewed"
            or not isinstance(row.get("verified_at"), str) or not row["verified_at"]):
        raise ValueError("missing source-review evidence")
    name = row["title"] if collection == "papers" else row["name"]
    description = row["description_en"]
    evidence = (row["evidence_urls"] if collection == "papers"
                else [row["evidence_url"], *strings(row.get("additional_evidence_urls", []))])

    for value in (row["id"], name, row["url"], row["verification"]):
        if not isinstance(value, str) or not value.strip():
            raise ValueError("missing record identifier, name, URL or verification")
    if not isinstance(description, str) or not strings(evidence) or not all(evidence):
        raise ValueError("invalid description or evidence")
    if row.get("runtime_tested") is not None and type(row["runtime_tested"]) is not bool:
        raise ValueError("invalid runtime_tested value")
    for key in ("category", "kind", "scope_limitations_en"):
        if key in row and not isinstance(row[key], str):
            raise ValueError(f"invalid {key}")
    item = {
        "collection": collection, "id": row["id"], "name": name, "url": row["url"],
        "description": description, "targets": strings(row.get("targets", [])),
        "review_status": "source-reviewed", "verified_at": row["verified_at"],
        "verification": row["verification"], "evidence_urls": evidence,
        "runtime_tested": row.get("runtime_tested"),
    }
    for key in ("kind", "category", "entry_url", "observed_at", "candidate_type", "source_unavailable",
                "scope_limitations_en", "evidence_status", "license"):
        if key in row:
            item[key] = row[key]
    for key in ("requirements", "requirement_facets", "topics"):
        if key in row:
            item[key] = strings(row[key])
    return item


def decode_export(raw, meta, collection):
    if len(raw) != meta["bytes"] or hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError(f"{collection} size or SHA-256 mismatch")
    doc = object_from(raw)
    rows = doc.get(collection)
    if (doc.get("kind") != f"awesome-rea-{collection}" or doc.get("version") != meta["version"]
            or doc.get("generated_at") != meta["generated_at"]
            or not isinstance(rows, list) or len(rows) != meta["records"]):
        raise ValueError(f"{collection} export disagrees with the manifest")
    try:
        return [result(row, collection) for row in rows]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid {collection} record: {exc}") from exc


def save_snapshot(path, meta, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps(meta).encode("utf-8") + b"\n")
            handle.write(raw)
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


class Catalog:
    def __init__(self, cache_dir, offline):
        self.cache_dir = cache_dir
        self.offline = offline
        self.index = None

    def descriptor(self, collection):
        if self.index is None:
            self.index = object_from(download(f"{API}/index.json", 1024 * 1024))
        files = self.index.get("files")
        if self.index.get("kind") != "awesome-rea-api-index" or not isinstance(files, list):
            raise ValueError("invalid Awesome-REA manifest")
        url = f"{API}/{collection}.json"
        for file in files:
            if isinstance(file, dict) and file.get("url") == url:
                meta = {k: file.get(k) for k in ("url", "bytes", "sha256", "records")}
                meta.update({k: self.index.get(k) for k in ("version", "generated_at")})
                check_descriptor(meta, collection)
                return meta
        raise ValueError(f"manifest has no descriptor for {collection}")

    def load(self, collection):
        path = self.cache_dir / f"{collection}.snapshot"
        cached = None
        try:
            with path.open("rb") as handle:
                meta = object_from(handle.readline(8192))
                check_descriptor(meta, collection)
                raw = handle.read(meta["bytes"] + 1)
                cached = decode_export(raw, meta, collection)
                age = time.time() - os.fstat(handle.fileno()).st_mtime
            if self.offline or 0 <= age < CACHE_TTL:
                return cached, dict(meta, mode="offline-cache" if self.offline else "cache")
        except FileNotFoundError:
            pass
        except ERRORS as exc:
            print(f"Cannot use {collection} cache: {exc}", file=sys.stderr)
        if self.offline:
            raise ValueError(f"no valid offline cache for {collection} in {self.cache_dir}")

        try:
            fresh = self.descriptor(collection)
            if cached is None or fresh != meta:
                raw = download(fresh["url"], fresh["bytes"])
                items = decode_export(raw, fresh, collection)
            else:
                items = cached
        except ERRORS as exc:
            if cached is None:
                raise
            print(f"{collection} refresh failed ({exc}). Using stale cache.", file=sys.stderr)
            return cached, dict(meta, mode="stale-cache")
        try:
            save_snapshot(path, fresh, raw)
        except OSError as exc:
            print(f"Cannot save {collection} cache: {exc}", file=sys.stderr)
        return items, dict(fresh, mode="online")


def ranked(items, words):
    matches = []
    for item in items:
        name = item["name"].casefold()
        fields = [name, item["description"], item.get("category", ""), item.get("kind", ""),
                  item.get("class", ""), item.get("kind_hint", ""), *item["targets"], *item.get("topics", [])]
        searchable = " ".join(fields).casefold()
        if all(word in searchable for word in words):
            score = (name != " ".join(words), -sum(word in name for word in words), name, item["id"])
            matches.append((score, item))
    return [item for _, item in sorted(matches, key=lambda pair: pair[0])]


def merge_paper_evidence(results, resources, papers):
    resources_by_url = {row["url"].rstrip("/"): row for row in resources}
    for paper in papers:
        url = paper["url"].rstrip("/")
        if url not in results or url not in resources_by_url:
            continue
        resource = resources_by_url[url]
        merged = results[url].copy()
        merged["evidence_urls"] = list(dict.fromkeys(resource["evidence_urls"] + paper["evidence_urls"]))
        merged.update({k: paper[k] for k in ("scope_limitations_en", "runtime_tested") if k in paper})
        merged.update({k: resource[k] for k in ("requirements", "requirement_facets") if k in resource})
        merged["source_records"] = [
            {k: row[k] for k in ("collection", "id", "verified_at", "evidence_urls")}
            for row in (resource, paper)
        ]
        results[url] = merged


def search(catalog, words, limit, papers=False, include_candidates=False):
    sources, errors, results = {}, {}, {}

    def fetch(collection):
        try:
            items, sources[collection] = catalog.load(collection)
            return items
        except ERRORS as exc:
            errors[collection] = str(exc)
            return []

    def add(items):
        for item in ranked(items, words):
            key = item["url"].rstrip("/")
            if key not in results:
                results[key] = item
                if len(results) == limit:
                    break

    resources = fetch("resources")
    articles = fetch("papers") if papers else []
    add(resources + articles)
    if articles:
        merge_paper_evidence(results, resources, articles)
    if include_candidates and len(results) < limit and not errors:
        add(fetch("candidates"))
    return {"source": "Awesome-REA", "datasets": sources, "errors": errors, "results": list(results.values())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("words", nargs="+", help="require every search term")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--papers", action="store_true", help="also search source-reviewed papers")
    parser.add_argument("--include-candidates", action="store_true", help="fill remaining slots with unreviewed leads")
    parser.add_argument("--offline", action="store_true", help="read validated cache only")
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / ".cache" / "awesome-rea")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    words = " ".join(args.words).casefold().split()
    if args.limit <= 0 or not words:
        parser.error("provide search terms and a positive limit")
    report = search(Catalog(args.cache_dir, args.offline), words, args.limit,
                    args.papers, args.include_candidates)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for key, meta in report["datasets"].items():
            print(f"Awesome-REA {key} | {meta['generated_at']} | {meta['mode']}")
        for item in report["results"]:
            date = item.get("verified_at") or item.get("observed_at", "")
            print(f"[{item['review_status']}] {item['name']} | {date}\n  {item['url']}\n  {item['description']}")
            print("  Evidence: " + (", ".join(item["evidence_urls"]) or "none listed"))
            if item.get("requirements"):
                print("  Requirements: " + " ".join(item["requirements"]))
            if item.get("scope_limitations_en"):
                print("  Scope: " + item["scope_limitations_en"])
            if item.get("source_unavailable"):
                print("  Source marked unavailable by Awesome-REA.")
        if not report["results"] and not report["errors"]:
            print("No matches.")
    for key, error in report["errors"].items():
        print(f"Awesome-REA {key}: {error}", file=sys.stderr)
    return int(bool(report["errors"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
