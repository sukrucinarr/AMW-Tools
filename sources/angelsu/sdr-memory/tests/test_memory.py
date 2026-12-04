"""Tests for MemoryStore and MemoryDaemon."""

from __future__ import annotations

from pathlib import Path

from sdr_memory.memory import MemoryDaemon, MemoryStore


class TestMemoryStore:
    def test_store_and_count(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        assert store.count() == 0
        store.store("database connection pool exhausted on production server", {"session": "s1"})
        assert store.count() == 1

    def test_store_returns_id(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        row_id = store.store("payment gateway returned error 503", {"source": "test"})
        assert isinstance(row_id, int)
        assert row_id >= 1

    def test_all_rows(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        store.store("first memory about a critical timeout in the authentication service", {"n": 1})
        store.store("second memory about resolving a billing gateway outage", {"n": 2})
        rows = store.all_rows()
        assert len(rows) == 2
        assert rows[0].text.startswith("first memory")
        assert rows[1].text.startswith("second memory")

    def test_row_fields(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        store.store("the root cause of the alert was a dns misconfiguration", {"key": "val"})
        row = store.all_rows()[0]
        assert row.id >= 1
        assert "root cause" in row.text
        assert isinstance(row.bitvec, bytes)
        assert row.active_bits > 0
        assert row.metadata == {"key": "val"}
        assert row.created_ts > 0
        assert row.updated_ts > 0

    def test_creates_parent_dirs(self, tmp_path: Path) -> None:
        deep = tmp_path / "a" / "b" / "c" / "test.db"
        store = MemoryStore(deep)
        store.store("nested directory creation works for the error tracking module", {})
        assert store.count() == 1

    def test_query_method(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        store.store("Database connection pool exhausted after traffic spike", {})
        store.store("Payment gateway returns error 503 during maintenance", {})
        store.store("DNS resolution timeout was the root cause", {})
        results = store.query("database timeout", limit=3)
        assert len(results) == 3
        assert results[0]["score"] > results[2]["score"]
        assert "text" in results[0]
        assert "metadata" in results[0]
        assert "id" in results[0]

    def test_query_empty(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        results = store.query("", limit=3)
        assert results == []

    def test_store_without_metadata(self, tmp_db: Path) -> None:
        store = MemoryStore(tmp_db)
        row_id = store.store("Database timeout after connection pool exhaustion")
        assert row_id == 1
        assert store.count() == 1

    def test_string_path(self, tmp_path: Path) -> None:
        store = MemoryStore(str(tmp_path / "test.db"))
        store.store("String path constructor works for the memory store module", {})
        assert store.count() == 1


class TestMemoryDaemon:
    def test_ping(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({"action": "ping"})
        assert resp["ok"] is True
        assert resp["action"] == "pong"

    def test_stats(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({"action": "stats"})
        assert resp["ok"] is True
        assert resp["count"] == 0

    def test_store_accepted(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({
            "action": "store",
            "text": "database connection timeout after 30 seconds on the primary replica",
            "metadata": {"session": "test"},
        })
        assert resp["ok"] is True
        assert resp["status"] == "stored"
        assert "id" in resp

    def test_store_rejected_short(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({"action": "store", "text": "hi"})
        assert resp["ok"] is False
        assert resp["reason"] == "too_short"

    def test_query(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        daemon.handle({
            "action": "store",
            "text": "the payment gateway returned a critical error during the nightly batch process",
            "metadata": {"source": "test"},
        })
        resp = daemon.handle({"action": "query", "text": "payment error", "limit": 5})
        assert resp["ok"] is True
        assert resp["count"] >= 1
        assert len(resp["results"]) >= 1
        assert "score" in resp["results"][0]

    def test_query_empty(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({"action": "query", "text": ""})
        assert resp["ok"] is False
        assert resp["error"] == "empty_query"

    def test_unknown_action(self, tmp_db: Path) -> None:
        daemon = MemoryDaemon(tmp_db)
        resp = daemon.handle({"action": "does_not_exist"})
        assert resp["ok"] is False
        assert "unknown_action" in resp["error"]
