"""Unit tests for SQLite chat persistence in docpilot.storage."""

from docpilot.storage import ChatStore


def test_init_seeds_two_sample_conversations(tmp_path):
    store = ChatStore(tmp_path / "chats.db")
    store.init()
    convs = store.list_conversations()
    assert len(convs) == 2
    assert {c["id"] for c in convs} == {"nvidia-revenue", "tesla-refusal"}

    # Re-running init() should not duplicate the seeded conversations.
    store.init()
    assert len(store.list_conversations()) == 2


def test_save_and_delete_conversation(tmp_path):
    store = ChatStore(tmp_path / "chats.db")
    store.init()

    new_conv = {
        "id": "c-test-1",
        "title": "What was Apple's gross margin?",
        "group": "Today",
        "turns": [
            {"kind": "user", "id": "u-1", "text": "What was Apple's gross margin?", "time": "10:00"},
            {
                "kind": "assistant",
                "id": "a-1",
                "time": "10:00",
                "question": "What was Apple's gross margin?",
                "mode": "auto",
                "status": "done",
                "steps": [],
                "partial": "",
                "error": None,
                "answer": {
                    "text": "Apple's gross margin was 46.2% [1].",
                    "citations": [],
                    "grounded": True,
                    "latencyMs": 1200,
                    "costUsd": 0.0001,
                    "mode": "rag",
                    "trace": [],
                },
            },
        ],
    }
    store.save_conversation(new_conv)

    convs = store.list_conversations()
    assert len(convs) == 3
    assert convs[0]["id"] == "c-test-1"
    assert len(convs[0]["turns"]) == 2
    assert convs[0]["turns"][1]["answer"]["text"] == "Apple's gross margin was 46.2% [1]."

    assert store.delete_conversation("c-test-1") is True
    assert len(store.list_conversations()) == 2


def test_langgraph_sqlite_checkpointer_shares_db(tmp_path, monkeypatch):
    from langgraph.checkpoint.sqlite import SqliteSaver
    from docpilot.agent.graph import _create_sqlite_checkpointer

    db_file = tmp_path / "chats.db"
    monkeypatch.setattr("docpilot.agent.graph.settings.CHAT_DB_PATH", db_file)

    store = ChatStore(db_file)
    store.init()
    saver = _create_sqlite_checkpointer()

    assert isinstance(saver, SqliteSaver)
    assert len(store.list_conversations()) == 2
    saver.conn.close()
