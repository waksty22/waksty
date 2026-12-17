"""Measure the ordinary finalization path with real disposable databases."""
import sqlite3

import libsql
import pytest

import server
from memory.conversation_outbox import enqueue_conversation_finalization
from storage.connection_factory import ClosingConnection
from storage.libsql_adapter import LibSQLConnectionAdapter


@pytest.fixture(params=["sqlite", "libsql"])
def store(request, tmp_path, monkeypatch):
    path = tmp_path / "finalization.db"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(server, "DB_PATH", path)
    server.init_db()
    opens = []

    def connect():
        opens.append(1)
        if request.param == "sqlite":
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
        else:
            db = LibSQLConnectionAdapter(libsql.connect(str(path)))
        return ClosingConnection(db)

    monkeypatch.setattr(server, "db_connection", connect)
    with connect() as db:
        db.execute(
            "INSERT INTO conversations VALUES (1,'other','user','private','2026-12-15')"
        )
        db.execute(
            "INSERT INTO conversations VALUES (2,'creator','user','note','2026-12-15')"
        )
        enqueue_conversation_finalization(db, "other", 1)
        enqueue_conversation_finalization(db, "creator", 2)
        db.commit()
    opens.clear()
    return connect, opens


@pytest.mark.parametrize("explicit_page", [False, True])
def test_short_finalization_reuses_one_connection(store, explicit_page):
    connect, opens = store
    kwargs = {"pending_job_ids": [1, 2]} if explicit_page else {}
    assert server.finalize_conversation_turn("creator", **kwargs) == {
        "pending": 0, "completed": 1,
    }
    assert len(opens) == 1
    with connect() as db:
        rows = db.execute(
            "SELECT user_id,status FROM conversation_finalization_outbox ORDER BY id"
        ).fetchall()
        assert [tuple(row) for row in rows] == [("other", "pending"), ("creator", "completed")]
        assert db.execute("SELECT COUNT(*) FROM conversation_summaries").fetchone()[0] == 0
    opens.clear()
    assert server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 0}
    assert len(opens) == 1


def test_short_finalization_failure_stays_durable_and_retryable(store):
    connect, opens = store
    with connect() as db:
        db.execute("""
            CREATE TRIGGER reject_completion BEFORE UPDATE ON conversation_finalization_outbox
            WHEN NEW.status='completed'
            BEGIN SELECT RAISE(ABORT, 'isolated failure'); END
        """)
        db.commit()
    opens.clear()
    assert server.finalize_conversation_turn("creator") == {"pending": 1, "completed": 0}
    assert len(opens) == 2  # Failed operation and a fresh connection for durable error.
    with connect() as db:
        row = db.execute(
            "SELECT status,attempts,last_error FROM conversation_finalization_outbox "
            "WHERE user_id='creator'"
        ).fetchone()
        assert row["status"] == "pending" and row["attempts"] == 1
        assert "isolated failure" in row["last_error"]
        db.execute("DROP TRIGGER reject_completion")
        db.commit()
    opens.clear()
    assert server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 1}
    assert len(opens) == 1
