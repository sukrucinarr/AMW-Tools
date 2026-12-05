"""Exercise the adapter's CLI against local fixtures in the public v1 format."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "awesome_rea.py"
spec = importlib.util.spec_from_file_location("awesome_rea", SCRIPT)
rea = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rea)

PUBLICATION = {"version": "1.1.0", "generated_at": "2026-11-20T00:56:12Z"}
RESOURCE = {
    "id": "tokens", "name": "Example", "url": "https://example.org/tool",
    "description_en": "Inspect design tokens", "verification": "source-reviewed",
    "verified_at": "2026-10-15", "evidence_url": "https://example.org/docs",
    "requirements": ["Node.js"], "targets": ["website"],
}
PAPER = {
    "id": "study", "title": "Design tokens", "url": "https://example.org/study",
    "description_en": "A study", "verification": "source-reviewed",
    "verified_at": "2026-11-01", "evidence_urls": ["https://example.org/paper"],
    "runtime_tested": False, "scope_limitations_en": "Small sample",
}
DISCOVERY = {
    "id": "scan-1", "full_name": "design/tokens", "url": "https://example.org/repo",
    "verification": "automated-readme-scan", "review_status": "unreviewed",
    "observed_at": "2026-11-19", "readme_url": "https://example.org/repo/README",
}
LEAD = {
    "id": "lead-1", "name": "Design Tokens", "url": "https://example.org/lead",
    "verification": "automated-source-lead", "review_status": "unreviewed",
    "listings": [{"evidence_url": "https://example.org/list"}],
}


class AwesomeReaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.files = {}
        self.descriptors = {}
        self.publish("resources", [RESOURCE])
        self.publish("papers", [PAPER])
        self.publish("candidates", [DISCOVERY, LEAD, dict(DISCOVERY, url=RESOURCE["url"])])
        self.http = patch.object(rea, "download", side_effect=lambda url, limit: self.files[url]).start()
        self.addCleanup(patch.stopall)

    def publish(self, name, records):
        url = f"{rea.API}/{name}.json"
        raw = json.dumps({**PUBLICATION, "kind": f"awesome-rea-{name}", name: records}).encode()
        self.files[url] = raw
        self.descriptors[name] = {"bytes": len(raw), "records": len(records), "url": url,
                                  "sha256": sha256(raw).hexdigest()}
        self.files[f"{rea.API}/index.json"] = json.dumps({
            **PUBLICATION, "kind": "awesome-rea-api-index", "files": list(self.descriptors.values()),
        }).encode()

    def cli(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = rea.main([*args, "--cache-dir", str(self.cache), "--json"])
        return code, json.loads(stdout.getvalue()), stderr.getvalue()

    def test_default_search_uses_only_reviewed_resources_and_marks_unknown_runtime(self):
        code, report, _ = self.cli("design", "tokens")
        self.assertEqual(code, 0)
        self.assertEqual(set(report["datasets"]), {"resources"})
        row, = report["results"]
        self.assertEqual((row["verified_at"], row["evidence_urls"], row["requirements"]),
                         ("2026-10-15", [RESOURCE["evidence_url"]], ["Node.js"]))
        self.assertIsNone(row["runtime_tested"])
        self.http.reset_mock()
        code, report, _ = self.cli("design", "--include-candidates", "--limit", "1")
        self.assertEqual((code, report["datasets"]["resources"]["mode"]), (0, "cache"))
        self.http.assert_not_called()

    def test_candidate_fill_is_deduplicated_labeled_and_after_reviewed_records(self):
        code, report, _ = self.cli("design", "tokens", "--include-candidates")
        self.assertEqual(code, 0)
        rows = report["results"]
        self.assertEqual([row["review_status"] for row in rows], ["source-reviewed", "unreviewed", "unreviewed"])
        self.assertEqual({row["url"] for row in rows}, {RESOURCE["url"], DISCOVERY["url"], LEAD["url"]})
        self.assertEqual({row["evidence_urls"][0] for row in rows[1:]},
                         {DISCOVERY["readme_url"], LEAD["listings"][0]["evidence_url"]})
        self.assertTrue(all("verified_at" not in row for row in rows[1:]))

    def test_papers_rank_with_reviewed_resources_and_keep_scope(self):
        code, report, _ = self.cli("design tokens", "--papers", "--limit", "1", "--include-candidates")
        self.assertEqual((code, set(report["datasets"])), (0, {"resources", "papers"}))
        row, = report["results"]
        self.assertEqual((row["collection"], row["scope_limitations_en"], row["runtime_tested"]),
                         ("papers", "Small sample", False))

    def test_shared_paper_url_keeps_both_sources_even_with_limit_one(self):
        shared = "https://example.org/shared-evidence"
        self.publish("resources", [dict(RESOURCE, name="Tokens", additional_evidence_urls=[shared])])
        self.publish("papers", [dict(PAPER, url=RESOURCE["url"] + "/",
                                     evidence_urls=[shared, *PAPER["evidence_urls"]])])
        for query, collection in [("tokens", "resources"), ("design tokens", "papers"),
                                  ("inspect", "resources"), ("study", "papers")]:
            with self.subTest(query=query):
                code, report, _ = self.cli(query, "--papers", "--limit", "1")
                self.assertEqual(code, 0)
                row, = report["results"]
                self.assertEqual(row["collection"], collection)
                self.assertCountEqual(row["evidence_urls"], [RESOURCE["evidence_url"], shared, *PAPER["evidence_urls"]])
                self.assertEqual(row["requirements"], RESOURCE["requirements"])
                self.assertEqual(row["scope_limitations_en"], PAPER["scope_limitations_en"])
                self.assertIs(row["runtime_tested"], False)
                sources = {r["id"]: r for r in row["source_records"]}
                self.assertEqual(sources[PAPER["id"]]["verified_at"], PAPER["verified_at"])
                self.assertEqual(sources[RESOURCE["id"]]["evidence_urls"], [RESOURCE["evidence_url"], shared])

    def test_minimal_candidate_keeps_siblings_and_marks_missing_evidence(self):
        minimal = {"candidate_type": "repository-discovery", "id": "minimal", "url": "https://example.org/design",
                   "review_status": "unreviewed", "verification": "automated-readme-scan", "batch_id": "batch-1"}
        self.publish("candidates", [DISCOVERY, minimal])
        code, report, _ = self.cli("design", "--include-candidates")
        self.assertEqual((code, report["errors"]), (0, {}))
        rows = {row["id"]: row for row in report["results"]}
        self.assertEqual(set(rows), {RESOURCE["id"], DISCOVERY["id"], minimal["id"]})
        self.assertEqual(rows["minimal"]["name"], minimal["url"])
        self.assertEqual(rows["minimal"]["evidence_urls"], [])
        self.assertEqual(rows["minimal"]["review_status"], "unreviewed")
        self.http.reset_mock()
        code, cached, _ = self.cli("design", "--include-candidates", "--offline")
        self.assertEqual((code, cached["results"]), (0, report["results"]))
        with redirect_stdout(io.StringIO()) as display:
            self.assertEqual(rea.main(["design", "--cache-dir", str(self.cache),
                                       "--offline", "--include-candidates"]), 0)
        self.assertIn("Evidence: none listed", display.getvalue())
        self.http.assert_not_called()

    def test_followed_source_lead_matches_class_and_kind_hint(self):
        lead = dict(LEAD, name="MarioKart64Recomp", candidate_type="followed-source-lead",
                    kind_hint="case-study", **{"class": "game"})
        self.publish("candidates", [lead])
        for terms in (["game"], ["case-study"], ["game", "case-study"]):
            with self.subTest(terms=terms):
                code, report, _ = self.cli("MarioKart64Recomp", *terms, "--include-candidates")
                self.assertEqual(code, 0)
                self.assertEqual([(r["id"], r["review_status"]) for r in report["results"]],
                                 [(lead["id"], "unreviewed")])

    def test_offline_partial_and_empty_results_are_distinct(self):
        self.cli("design")
        self.http.reset_mock()
        code, report, _ = self.cli("unknown", "--offline")
        self.assertEqual((code, report["results"], report["errors"]), (0, [], {}))
        code, report, _ = self.cli("design", "--offline", "--papers", "--include-candidates")
        self.assertEqual((code, set(report["errors"]), len(report["results"])), (1, {"papers"}, 1))
        self.assertEqual(report["datasets"]["resources"]["mode"], "offline-cache")
        self.http.assert_not_called()

    def test_bad_refresh_keeps_old_snapshot_and_corrupt_cache_is_rejected_offline(self):
        self.cli("design")
        snapshot = self.cache / "resources.snapshot"
        before = snapshot.read_bytes()
        os.utime(snapshot, (1, 1))
        self.publish("resources", [dict(RESOURCE, name="Updated")])
        url = self.descriptors["resources"]["url"]
        self.files[url] = self.files[url].replace(b"Updated", b"Altered")
        code, report, stderr = self.cli("design")
        self.assertEqual((code, report["datasets"]["resources"]["mode"]), (0, "stale-cache"))
        self.assertIn("SHA-256 mismatch", stderr)
        self.assertEqual(snapshot.read_bytes(), before)
        snapshot.write_bytes(before[:-1])
        self.http.reset_mock()
        code, report, _ = self.cli("design", "--offline")
        self.assertEqual((code, set(report["errors"]), report["results"]), (1, {"resources"}, []))
        self.http.assert_not_called()

    def test_unreviewed_record_in_reviewed_export_cannot_be_promoted(self):
        self.publish("resources", [dict(RESOURCE, verification="automated-readme-scan")])
        code, report, _ = self.cli("design", "--include-candidates")
        self.assertEqual((code, set(report["errors"]), report["results"]), (1, {"resources"}, []))
        self.assertFalse((self.cache / "resources.snapshot").exists())


if __name__ == "__main__":
    unittest.main()
