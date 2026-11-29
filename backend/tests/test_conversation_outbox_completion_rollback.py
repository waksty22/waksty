""""Conversation finalization outbox rollback tests for completion failures."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import server
from memory.conversation_outbox import list_pending_conversation_finalizations


def test_outbox_completion_failure_rolls_back_all_markers_and_can_retry(
    tmp_path, monkeypatch
):
    database = tmp_path / "outbox-completion-rollback.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database)
    server.init_db()

    # Keep a reference to the real finalizer while suppressing its automatic
    # invocation during save, so the committed outbox item remains pending.
    real_finalizer = server.finalize_conversation_turn
    monkeypatch.setattr(
        server, "finalize_conversation_turn",
        lambda _user_id: {"pending": 0, "completed": 0},
    )
    server.save_conversation_turn(
        "creator", "Message durable.", "Réponse durable."
    )
    monkeypatch.setattr(server, "finalize_conversation_turn", real_finalizer)

    with server.db_connection() as db:
        pending_before = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
        assert len(pending_before) == 1
        db.execute(
            """
            CREATE TRIGGER reject_outbox_completion
            BEFORE UPDATE OF status ON conversation_finalization_outbox
            WHEN NEW.status = 'completed'
            BEGIN
                SELECT RAISE(ABORT, 'injected outbox completion failure');
            END
            """
        )
        db.commit()

    report = server.finalize_conversation_turn("creator")
    assert report == {"pending": 1, "completed": 0}
    with server.db_connection() as db:
        pending_after_failure = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
        job = db.execute(
            "SELECT status, attempts, last_error "
            "FROM conversation_finalization_outbox WHERE user_id=?",
            ("creator",),
        ).fetchone()
        assert len(pending_after_failure) == 1
        assert job["status"] == "pending"
        assert job["attempts"] == 1
        assert "injected outbox completion failure" in job["last_error"]
        db.execute("DROP TRIGGER reject_outbox_completion")
        db.commit()

    retry = server.finalize_conversation_turn("creator")
    assert retry == {"pending": 0, "completed": 1}
    with server.db_connection() as db:
        assert list_pending_conversation_finalizations(
            db, user_id="creator"
        ) == []
        completed = db.execute(
            "SELECT status, attempts, completed_at "
            "FROM conversation_finalization_outbox WHERE user_id=?",
            ("creator",),
        ).fetchone()
    assert completed["status"] == "completed"
    assert completed["attempts"] == 2
    assert completed["completed_at"]



def test_outbox_read_failure_after_source_commit_does_not_fail_saved_turn(
    tmp_path, monkeypatch
):
    """A transient post-commit outbox read failure must defer, not lose, the turn."""
    database = tmp_path / "outbox-post-commit-read-failure.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database)
    server.init_db()

    real_db_connection = server.db_connection
    calls = 0

    def fail_once_during_finalization():
        nonlocal calls
        calls += 1
        # First connection commits the source turn. Fail the next connection,
        # which is the outbox read at the start of post-commit finalization.
        if calls == 2:
            raise sqlite3.OperationalError("temporary outbox read failure")
        return real_db_connection()

    monkeypatch.setattr(server, "db_connection", fail_once_during_finalization)
    saved_turn_id = server.save_conversation_turn(
        "creator", "Message durable malgré une panne.", "Réponse durable."
    )

    assert saved_turn_id is not None
    assert calls >= 3  # the guarded failure path also attempts bookkeeping

    monkeypatch.setattr(server, "db_connection", real_db_connection)
    with server.db_connection() as db:
        source_rows = db.execute(
            "SELECT role, content FROM conversations WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
        pending = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
    assert [(row["role"], row["content"]) for row in source_rows] == [
        ("user", "Message durable malgré une panne."),
        ("assistant", "Réponse durable."),
    ]
    assert len(pending) == 1

    report = server.recover_pending_conversation_finalizations()
    assert report == {
        "users_checked": 1,
        "jobs_completed": 1,
        "jobs_still_pending": 0,
    }
    with server.db_connection() as db:
        assert list_pending_conversation_finalizations(
            db, user_id="creator"
        ) == []
