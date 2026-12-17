"""Durable conversation finalization outbox regression tests."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import sys

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import server
from memory.conversation_outbox import (
    enqueue_conversation_finalization,
    init_conversation_finalization_outbox,
    list_pending_conversation_finalizations,
)


def _isolate_database(monkeypatch, path: Path) -> None:
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(path.parent))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", path)
    server.init_db()


def test_live_turn_can_defer_consolidation_after_durable_commit(tmp_path, monkeypatch):
    database = tmp_path / "live-deferred-finalization.sqlite3"
    _isolate_database(monkeypatch, database)
    real_finalize = server.finalize_conversation_turn

    def unexpected_inline_finalize(_user_id: str):
        raise AssertionError("Live finalization must not run in the response path")

    monkeypatch.setattr(server, "finalize_conversation_turn", unexpected_inline_finalize)
    turn_id = server.save_conversation_turn(
        "creator", "Question vocale", "Réponse vocale",
        source="gemini_live", defer_finalization=True,
    )
    assert turn_id is not None
    with server.db_connection() as db:
        pending = list_pending_conversation_finalizations(db, user_id="creator")
        rows = db.execute(
            "SELECT role, content FROM conversations WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
    assert [row["content"] for row in rows] == ["Question vocale", "Réponse vocale"]
    assert len(pending) == 1

    monkeypatch.setattr(server, "finalize_conversation_turn", real_finalize)
    report = server.recover_pending_conversation_finalizations()
    assert report["jobs_completed"] == 1
    assert report["jobs_still_pending"] == 0


def test_failed_consolidation_survives_connection_reopen_and_is_recovered(
    tmp_path, monkeypatch
):
    database = tmp_path / "outbox-recovery.sqlite3"
    _isolate_database(monkeypatch, database)
    real_consolidate = server.consolidate_conversation

    def fail_consolidation(_user_id: str):
        raise RuntimeError("temporary consolidation failure")

    monkeypatch.setattr(server, "consolidate_conversation", fail_consolidation)
    for index in range(5):
        server.save_conversation_turn(
            "creator",
            f"Message de test numéro {index}.",
            f"Réponse de test numéro {index}.",
        )

    # A fresh connection observes the durable pending job and its failed attempt.
    with server.db_connection() as db:
        pending = list_pending_conversation_finalizations(db)
        row = db.execute(
            "SELECT attempts, status, last_error FROM conversation_finalization_outbox "
            "WHERE status='pending' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert len(pending) == 1
    assert row["attempts"] == 1
    assert row["status"] == "pending"
    assert row["last_error"] == "temporary consolidation failure"

    monkeypatch.setattr(server, "consolidate_conversation", real_consolidate)
    report = server.recover_pending_conversation_finalizations()
    assert report == {
        "users_checked": 1,
        "jobs_completed": 1,
        "jobs_still_pending": 0,
    }
    with server.db_connection() as db:
        assert list_pending_conversation_finalizations(db) == []
        summary = db.execute(
            "SELECT through_conversation_id FROM conversation_summaries "
            "WHERE user_id=? ORDER BY id DESC LIMIT 1",
            ("creator",),
        ).fetchone()
        completed = db.execute(
            "SELECT status, attempts, completed_at FROM conversation_finalization_outbox "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert summary["through_conversation_id"] == 10
    assert completed["status"] == "completed"
    assert completed["attempts"] == 2
    assert completed["completed_at"]


def test_conversation_and_outbox_marker_roll_back_together(tmp_path, monkeypatch):
    database = tmp_path / "outbox-atomicity.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        init_conversation_finalization_outbox(db)
        db.commit()

    original_enqueue = server.enqueue_conversation_finalization

    def enqueue_then_fail(db, user_id, through_id):
        original_enqueue(db, user_id, through_id)
        raise RuntimeError("injected failure after outbox insert")

    monkeypatch.setattr(server, "enqueue_conversation_finalization", enqueue_then_fail)
    with pytest.raises(RuntimeError, match="injected failure"):
        server.save_conversation_turn(
            "creator", "Message atomique.", "Réponse atomique."
        )

    with server.db_connection() as db:
        conversation_count = db.execute(
            "SELECT COUNT(*) FROM conversations WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]
        journal_count = db.execute(
            "SELECT COUNT(*) FROM journal WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]
        outbox_count = db.execute(
            "SELECT COUNT(*) FROM conversation_finalization_outbox WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]
    assert conversation_count == 0
    assert journal_count == 0
    assert outbox_count == 0


def test_outbox_enqueue_is_idempotent_for_user_and_cursor(tmp_path):
    database = tmp_path / "outbox-idempotence.sqlite3"
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    try:
        init_conversation_finalization_outbox(db)
        assert enqueue_conversation_finalization(db, "creator", 42) is True
        assert enqueue_conversation_finalization(db, "creator", 42) is False
        assert enqueue_conversation_finalization(db, "another-user", 42) is True
        db.commit()
        rows = db.execute(
            "SELECT user_id, through_conversation_id FROM conversation_finalization_outbox "
            "ORDER BY user_id"
        ).fetchall()
        assert [(row["user_id"], row["through_conversation_id"]) for row in rows] == [
            ("another-user", 42),
            ("creator", 42),
        ]
    finally:
        db.close()


def test_outbox_works_with_real_local_libsql_adapter():
    libsql = pytest.importorskip("libsql")
    from storage.libsql_adapter import adapt_libsql_connection

    db = adapt_libsql_connection(libsql.connect(database=":memory:"))
    try:
        init_conversation_finalization_outbox(db)
        assert enqueue_conversation_finalization(db, "creator", 17) is True
        pending = list_pending_conversation_finalizations(db)
        assert pending == [{
            "id": 1,
            "user_id": "creator",
            "through_conversation_id": 17,
            "attempts": 0,
        }]
        db.commit()
    finally:
        db.close()


def test_recovery_drains_more_than_one_consolidation_page(tmp_path, monkeypatch):
    database = tmp_path / "outbox-multipage.sqlite3"
    _isolate_database(monkeypatch, database)
    real_consolidate = server.consolidate_conversation

    def fail_consolidation(_user_id: str):
        raise RuntimeError("temporary offline consolidation")

    monkeypatch.setattr(server, "consolidate_conversation", fail_consolidation)
    for index in range(45):
        server.save_conversation_turn(
            "creator", f"Message long backlog {index}.",
            f"Réponse long backlog {index}.",
        )

    with server.db_connection() as db:
        pending_before = list_pending_conversation_finalizations(db)
    assert pending_before

    monkeypatch.setattr(server, "consolidate_conversation", real_consolidate)
    report = server.recover_pending_conversation_finalizations()
    assert report["users_checked"] == 1
    assert report["jobs_completed"] == len(pending_before)
    assert report["jobs_still_pending"] == 0

    with server.db_connection() as db:
        summary = db.execute(
            "SELECT through_conversation_id FROM conversation_summaries "
            "WHERE user_id=? ORDER BY id DESC LIMIT 1", ("creator",)
        ).fetchone()
        pending_after = list_pending_conversation_finalizations(db)
    assert summary["through_conversation_id"] == 90
    assert pending_after == []


def test_user_finalization_is_not_starved_by_other_users_pending_jobs(
    tmp_path, monkeypatch
):
    database = tmp_path / "outbox-user-scope.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        for index in range(500):
            enqueue_conversation_finalization(db, f"other-user-{index}", index + 1)
        enqueue_conversation_finalization(db, "creator", 1)
        db.commit()

    report = server.finalize_conversation_turn("creator")
    assert report == {"pending": 0, "completed": 1}

    with server.db_connection() as db:
        creator_jobs = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
        other_jobs = list_pending_conversation_finalizations(db, limit=500)
    assert creator_jobs == []
    assert len(other_jobs) == 500


def test_startup_recovery_scans_all_pending_jobs_in_bounded_pages(
    tmp_path, monkeypatch
):
    database = tmp_path / "outbox-startup-pagination.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        for index in range(501):
            enqueue_conversation_finalization(db, "creator", index + 1)
        db.commit()

    monkeypatch.setattr(server, "valid_user", lambda user_id: user_id)
    calls = []

    finalize = server.finalize_conversation_turn

    def complete_page(user_id, *, pending_job_ids):
        calls.append((user_id, len(pending_job_ids)))
        return finalize(user_id, pending_job_ids=pending_job_ids)

    monkeypatch.setattr(server, "finalize_conversation_turn", complete_page)
    report = server.recover_pending_conversation_finalizations()

    assert calls == [("creator", 500), ("creator", 1)]
    assert report == {
        "users_checked": 1,
        "jobs_completed": 501,
        "jobs_still_pending": 0,
    }


def test_outbox_pagination_cursor_is_validated(tmp_path):
    database = tmp_path / "outbox-cursor-validation.sqlite3"
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    try:
        init_conversation_finalization_outbox(db)
        for invalid in (-1, True, "2"):
            with pytest.raises(ValueError, match="cursor"):
                list_pending_conversation_finalizations(db, after_id=invalid)
    finally:
        db.close()


def test_new_turn_is_indexed_immediately_while_old_autobiographical_backlog_remains(
    tmp_path, monkeypatch
):
    database = tmp_path / "outbox-fresh-autobiography.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        db.executemany(
            """
            INSERT INTO conversations(user_id, role, content, created_at)
            VALUES ('creator', 'user', ?, '2026-01-01T10:00:00Z')
            """,
            [(f"Ancien échange en attente numéro {index}",) for index in range(500)],
        )
        db.commit()

    # Keep this test focused on source indexing, not summary consolidation.
    monkeypatch.setattr(
        server, "finalize_conversation_turn",
        lambda _user_id: {"pending": 0, "completed": 0},
    )
    server.save_conversation_turn(
        "creator",
        "Je viens de montrer une nouvelle boussole.",
        "Je retiens cette nouvelle boussole.",
    )

    with server.db_connection() as db:
        indexed = db.execute(
            """
            SELECT source_conversation_id, actor, content
            FROM autobiographical_events
            WHERE user_id='creator'
            ORDER BY source_conversation_id
            """
        ).fetchall()

    assert [(row["actor"], row["content"]) for row in indexed] == [
        ("user", "Je viens de montrer une nouvelle boussole."),
        ("assistant", "Je retiens cette nouvelle boussole."),
    ]
    assert [row["source_conversation_id"] for row in indexed] == [501, 502]



@pytest.mark.parametrize("bad_user", [None, 123, True, "", " ", "x" * 129])
def test_outbox_enqueue_rejects_invalid_users_without_writing(bad_user):
    db = sqlite3.connect(":memory:")
    with pytest.raises(ValueError):
        enqueue_conversation_finalization(db, bad_user, 7)
    assert db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='conversation_finalization_outbox'"
    ).fetchone() is None
    db.close()


@pytest.mark.parametrize("bad_cursor", [True, False, 1.5, "7", 0, -1])
def test_outbox_enqueue_rejects_invalid_cursors_without_writing(bad_cursor):
    db = sqlite3.connect(":memory:")
    with pytest.raises(ValueError):
        enqueue_conversation_finalization(db, "creator", bad_cursor)
    assert db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='conversation_finalization_outbox'"
    ).fetchone() is None
    db.close()


@pytest.mark.parametrize("bad_limit", [True, False, 1.5, "10", None])
def test_outbox_list_rejects_coerced_limits(bad_limit):
    db = sqlite3.connect(":memory:")
    with pytest.raises(ValueError, match="limit"):
        list_pending_conversation_finalizations(db, limit=bad_limit)
    assert db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name='conversation_finalization_outbox'"
    ).fetchone() is None
    db.close()


def test_outbox_mark_rejects_coerced_or_invalid_job_ids():
    from memory.conversation_outbox import mark_conversation_finalization

    db = sqlite3.connect(":memory:")
    init_conversation_finalization_outbox(db)
    for invalid in (True, False, 1.5, "1", 0, -1):
        with pytest.raises(ValueError, match="identifier"):
            mark_conversation_finalization(db, invalid)
    assert db.execute(
        "SELECT COUNT(*) FROM conversation_finalization_outbox"
    ).fetchone()[0] == 0
    db.close()


def test_user_scoped_pending_outbox_uses_composite_index():
    db = sqlite3.connect(":memory:")
    try:
        db.row_factory = sqlite3.Row
        init_conversation_finalization_outbox(db)
        for index in range(50):
            enqueue_conversation_finalization(db, f"other-user-{index}", index + 1)
        enqueue_conversation_finalization(db, "creator", 501)
        db.commit()

        plan = db.execute(
            """
            EXPLAIN QUERY PLAN
            SELECT id, user_id, through_conversation_id, attempts
            FROM conversation_finalization_outbox
            WHERE status='pending' AND user_id=?
            ORDER BY id ASC
            LIMIT ?
            """,
            ("creator", 100),
        ).fetchall()
        details = " ".join(str(row["detail"]) for row in plan)
        assert "idx_conversation_finalization_user_pending" in details

        creator_jobs = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
        assert len(creator_jobs) == 1
        assert creator_jobs[0]["user_id"] == "creator"
    finally:
        db.close()



def test_process_interruption_after_turn_commit_recovers_pending_finalization(
    tmp_path, monkeypatch
):
    """A crash after source commit but before consolidation must be recoverable."""
    database = tmp_path / "outbox-post-commit-crash.sqlite3"
    _isolate_database(monkeypatch, database)
    for index in range(4):
        server.save_conversation_turn(
            "creator",
            f"Message avant interruption {index}.",
            f"Réponse avant interruption {index}.",
        )

    real_finalize = server.finalize_conversation_turn

    def simulate_process_interruption(_user_id: str):
        raise RuntimeError("simulated process interruption after source commit")

    monkeypatch.setattr(
        server, "finalize_conversation_turn", simulate_process_interruption
    )
    with pytest.raises(
        RuntimeError, match="simulated process interruption"
    ):
        server.save_conversation_turn(
            "creator",
            "Dernier message avant interruption.",
            "Dernière réponse avant interruption.",
        )

    # The source turn and outbox marker committed before the interrupted work.
    with server.db_connection() as db:
        source_rows = db.execute(
            "SELECT role, content FROM conversations WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
        pending = list_pending_conversation_finalizations(
            db, user_id="creator"
        )
    assert len(source_rows) == 10
    assert source_rows[-2]["content"] == "Dernier message avant interruption."
    assert source_rows[-1]["content"] == "Dernière réponse avant interruption."
    assert len(pending) == 1
    assert pending[0]["through_conversation_id"] == 10

    # A new recovery pass (as on process restart) completes the durable work.
    monkeypatch.setattr(server, "finalize_conversation_turn", real_finalize)
    report = server.recover_pending_conversation_finalizations()
    assert report == {
        "users_checked": 1,
        "jobs_completed": 1,
        "jobs_still_pending": 0,
    }
    with server.db_connection() as db:
        summary = db.execute(
            "SELECT through_conversation_id FROM conversation_summaries "
            "WHERE user_id=? ORDER BY id DESC LIMIT 1",
            ("creator",),
        ).fetchone()
        assert list_pending_conversation_finalizations(
            db, user_id="creator"
        ) == []
    assert summary["through_conversation_id"] == 10



def test_concurrent_turn_save_failure_is_atomic_and_does_not_block_success(
    tmp_path, monkeypatch
):
    """One failed concurrent turn must roll back without damaging its sibling."""
    from concurrent.futures import ThreadPoolExecutor

    database = tmp_path / "outbox-concurrent-save-failure.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        db.execute(
            """
            CREATE TRIGGER reject_one_concurrent_turn
            BEFORE INSERT ON journal
            WHEN NEW.entry LIKE '%fail concurrent turn%'
            BEGIN
                SELECT RAISE(ABORT, 'injected concurrent source failure');
            END
            """
        )
        db.commit()

    def save(text: str, source: str):
        return server.save_conversation_turn(
            "creator", text, f"Réponse à {text}.", source=source
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        failed = pool.submit(save, "fail concurrent turn", "fail concurrent turn")
        succeeded = pool.submit(save, "successful concurrent turn", "conversation")
        with pytest.raises(sqlite3.IntegrityError, match="injected concurrent source failure"):
            failed.result(timeout=10)
        saved_turn_id = succeeded.result(timeout=10)

    assert saved_turn_id is not None
    with server.db_connection() as db:
        conversations = db.execute(
            "SELECT role, content FROM conversations WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
        journal = db.execute(
            "SELECT entry FROM journal WHERE user_id=?",
            ("creator",),
        ).fetchall()
        pending = list_pending_conversation_finalizations(
            db, user_id="creator"
        )

    assert [(row["role"], row["content"]) for row in conversations] == [
        ("user", "successful concurrent turn"),
        ("assistant", "Réponse à successful concurrent turn."),
    ]
    assert len(journal) == 1
    assert "source : conversation" in journal[0]["entry"]
    assert len(pending) == 0



def test_simultaneous_conversation_save_failures_leave_no_partial_turns(
    tmp_path, monkeypatch
):
    """Two concurrent failed saves must both roll back all source and outbox writes."""
    from concurrent.futures import ThreadPoolExecutor

    database = tmp_path / "outbox-concurrent-save-failures.sqlite3"
    _isolate_database(monkeypatch, database)
    with server.db_connection() as db:
        init_conversation_finalization_outbox(db)
        db.commit()
        db.execute(
            """
            CREATE TRIGGER reject_all_concurrent_turns
            BEFORE INSERT ON journal
            WHEN NEW.entry LIKE '%fail concurrent turn%'
            BEGIN
                SELECT RAISE(ABORT, 'injected concurrent source failure');
            END
            """
        )
        db.commit()

    def save(text: str, source: str):
        return server.save_conversation_turn(
            "creator", text, f"Réponse à {text}.", source=source
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(save, "first fail concurrent turn", "fail concurrent turn one")
        second = pool.submit(save, "second fail concurrent turn", "fail concurrent turn two")
        for future in (first, second):
            with pytest.raises(
                sqlite3.IntegrityError, match="injected concurrent source failure"
            ):
                future.result(timeout=10)

    with server.db_connection() as db:
        conversation_count = db.execute(
            "SELECT COUNT(*) FROM conversations WHERE user_id=?", ("creator",)
        ).fetchone()[0]
        journal_count = db.execute(
            "SELECT COUNT(*) FROM journal WHERE user_id=?", ("creator",)
        ).fetchone()[0]
        outbox_count = db.execute(
            "SELECT COUNT(*) FROM conversation_finalization_outbox WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]

    assert conversation_count == 0
    assert journal_count == 0
    assert outbox_count == 0


def test_consolidation_keeps_latest_correction_after_saturation_and_restart(tmp_path, monkeypatch):
    path = tmp_path / "summary.db"
    _isolate_database(monkeypatch, path)
    with server.db_connection() as db:
        db.executemany(
            "INSERT INTO conversations VALUES (?, 'creator', 'user', ?, '2026-01-01')",
            [(i, f"ancien {i} " + "x" * 450) for i in range(1, 81)],
        )
        db.commit()
    first = server.consolidate_conversation("creator")
    assert first["through_id"] == 80
    assert first["summary"].splitlines()[-1].startswith("Utilisateur : ancien 80 ")
    with server.db_connection() as db:
        db.execute("UPDATE conversations SET content='source corrigée' WHERE id=80")
        db.execute("INSERT INTO conversations VALUES (81, 'other', 'user', 'privé', '2026-01-02')")
        db.commit()
    # Four additional turns plus the correction reach the ten-message threshold.
    for index in range(4):
        server.save_conversation_turn(
            "creator", f"Question {index}", f"Réponse {index}", defer_finalization=True,
        )
    server.save_conversation_turn(
        "creator", "Correction : la porte est bleue.", "Je prends note.",
        source="gemini_live", defer_finalization=True,
    )
    server.recover_pending_conversation_finalizations()
    latest = server.get_latest_summary("creator")
    assert len(latest) <= 10000 and len(latest.splitlines()) <= 30
    assert "Utilisateur : source corrigée" in latest.splitlines()
    assert latest.splitlines()[-2:] == [
        "Utilisateur : Correction : la porte est bleue.",
        "Chappie : Je prends note.",
    ]
    assert "ancien 80 " not in latest and "privé" not in latest
    assert server.consolidate_conversation("creator") == {
        "created": False, "summary": latest, "through_id": 91
    }
    with server.db_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 91
        assert db.execute("SELECT summary FROM conversation_summaries WHERE through_conversation_id=80").fetchone()[0] == first["summary"]


def test_recovery_failure_on_one_page_does_not_retry_it_instead_of_next_page(tmp_path, monkeypatch):
    _isolate_database(monkeypatch, tmp_path / "paging.db")
    with server.db_connection() as db:
        for index in range(501):
            enqueue_conversation_finalization(db, "creator", index + 1)
        db.execute("""CREATE TRIGGER reject_first_page
            BEFORE UPDATE OF status ON conversation_finalization_outbox
            WHEN NEW.id=250 AND NEW.status='completed'
            BEGIN SELECT RAISE(ABORT, 'first page failed'); END""")
        db.commit()

    report = server.recover_pending_conversation_finalizations()
    assert report == {"users_checked": 1, "jobs_completed": 1, "jobs_still_pending": 500}
    with server.db_connection() as db:
        jobs = list_pending_conversation_finalizations(db, limit=500)
        assert [job["id"] for job in jobs] == list(range(1, 501))
        assert all(job["attempts"] == 1 for job in jobs)
        db.execute("DROP TRIGGER reject_first_page")
        db.commit()
    assert server.recover_pending_conversation_finalizations()["jobs_completed"] == 500


def test_consolidation_threshold_ignores_foreign_ids_and_batch_is_owner_scoped(tmp_path, monkeypatch):
    _isolate_database(monkeypatch, tmp_path / "scoped.db")
    with server.db_connection() as db:
        db.execute("INSERT INTO conversations VALUES (10, 'other', 'user', 'privé', '2026-01-01')")
        db.execute("INSERT INTO conversations VALUES (11, 'creator', 'user', 'bonjour', '2026-01-01')")
        enqueue_conversation_finalization(db, "creator", 11)
        enqueue_conversation_finalization(db, "other", 10)
        db.commit()
    assert server.finalize_conversation_turn("creator", pending_job_ids=[1, 2])["completed"] == 1
    assert server.get_latest_summary("creator") == ""
    with server.db_connection() as db:
        assert [job["user_id"] for job in list_pending_conversation_finalizations(db)] == ["other"]


def test_native_libsql_recovers_multiple_pages_in_one_acknowledgement(tmp_path, monkeypatch):
    from contextlib import contextmanager, closing
    import libsql
    from storage.libsql_adapter import LibSQLConnectionAdapter

    path = tmp_path / "native-outbox.db"
    _isolate_database(monkeypatch, path)
    writes = []

    class MeteredAdapter(LibSQLConnectionAdapter):
        def execute(self, sql, parameters=()):
            if sql.strip().startswith("UPDATE conversation_finalization_outbox"):
                writes.append(sql)
            return super().execute(sql, parameters)

    @contextmanager
    def connect():
        with closing(MeteredAdapter(libsql.connect(str(path)))) as db:
            yield db

    monkeypatch.setattr(server, "db_connection", connect)
    with connect() as db:
        for index in range(1, 84):
            db.execute("INSERT INTO conversations VALUES (?, 'creator', 'user', ?, '2026-01-01')",
                       (index, f"Note {index}"))
            enqueue_conversation_finalization(db, "creator", index)
        db.commit()
    assert server.recover_pending_conversation_finalizations() == {
        "users_checked": 1, "jobs_completed": 83, "jobs_still_pending": 0
    }
    assert len(writes) == 1
    assert server.get_latest_summary("creator").splitlines() == [
        f"Utilisateur : Note {index}" for index in range(54, 84)
    ]
    assert server.recover_pending_conversation_finalizations()["jobs_completed"] == 0


def test_malformed_pending_page_does_not_block_recovery_or_live_turns(tmp_path, monkeypatch):
    _isolate_database(monkeypatch, tmp_path / "malformed.db")
    with server.db_connection() as db:
        init_conversation_finalization_outbox(db)
        db.executemany("""INSERT INTO conversation_finalization_outbox
            (user_id, through_conversation_id, attempts, created_at)
            VALUES ('creator', ?, 'invalid', '2026-01-01')""", [(n,) for n in range(1, 501)])
        db.execute("""INSERT INTO conversation_finalization_outbox
            (user_id, through_conversation_id, attempts, created_at) VALUES
            ('creator', 'invalid', 0, '2026-01-01'),
            ('creator', 0.5, 0, '2026-01-01'),
            ('creator', 501, 9223372036854775807, '2026-01-01'),
            (CAST(x'FF' AS TEXT), 502, 0, '2026-01-01'),
            (' creator ', 503, 0, '2026-01-01')""")
        enqueue_conversation_finalization(db, "creator", 504)
        db.commit()
    assert server.finalize_conversation_turn("creator")["completed"] == 1
    with server.db_connection() as db:
        enqueue_conversation_finalization(db, "creator", 505)
        db.commit()
    report = server.recover_pending_conversation_finalizations()
    assert report == {"users_checked": 1, "jobs_completed": 1, "jobs_still_pending": 505}
    with server.db_connection() as db:
        assert db.execute("""SELECT count(*) FROM conversation_finalization_outbox
                          WHERE status='pending' AND last_attempt_at=''""").fetchone()[0] == 505


def test_recovery_checks_accented_owner_without_accepting_other_users(tmp_path, monkeypatch):
    _isolate_database(monkeypatch, tmp_path / "owner.db")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "créateur")
    with server.db_connection() as db:
        enqueue_conversation_finalization(db, "createur", 1)
        enqueue_conversation_finalization(db, "créateur", 2)
        db.commit()
    assert server.recover_pending_conversation_finalizations() == {
        "users_checked": 2, "jobs_completed": 1, "jobs_still_pending": 1
    }
    with server.db_connection() as db:
        pending, = list_pending_conversation_finalizations(db)
        assert pending["user_id"] == "createur"


def test_reject_out_of_range_cursors_before_binding():
    with sqlite3.connect(":memory:") as db:
        for operation in (lambda: enqueue_conversation_finalization(db, "creator", 2**63),
                          lambda: list_pending_conversation_finalizations(db, after_id=2**63)):
            with pytest.raises(ValueError):
                operation()
        assert db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0


def test_live_pair_one_insert_with_non_adjacent_sources_and_atomic_rollback(tmp_path, monkeypatch):
    from contextlib import closing, contextmanager
    import libsql
    from storage.libsql_adapter import LibSQLConnectionAdapter

    path = tmp_path / "live-pair.db"
    _isolate_database(monkeypatch, path)
    calls = []

    class Metered(LibSQLConnectionAdapter):
        def execute(self, sql, parameters=()):
            if sql.strip().startswith("INSERT"):
                calls.append(" ".join(sql.split()))
            return super().execute(sql, parameters)

    @contextmanager
    def connect():
        with closing(Metered(libsql.connect(str(path)))) as db, db:
            yield db

    monkeypatch.setattr(server, "db_connection", connect)
    with connect() as db:
        db.execute("""CREATE TRIGGER interleave AFTER INSERT ON conversations
            WHEN NEW.role='user' AND NEW.user_id='creator'
            BEGIN INSERT INTO conversations (user_id,role,content,created_at)
            VALUES ('other','user','autre',NEW.created_at); END""")
    server.ensure_user_state_initialized("creator")
    server.ensure_user_state_initialized("creator")
    assert sum("INTO skills " in s for s in calls) == 1
    assert server.save_conversation_turn("creator", "mot", "mot", "gemini_live", True) == 3
    assert sum("INTO conversations(" in s for s in calls) == 1
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM skills").fetchone()[0] == 6
        assert [tuple(row) for row in db.execute(
            "SELECT source_conversation_id,actor FROM autobiographical_events ORDER BY 1"
        )] == [(1, "user"), (3, "assistant")]
        assert db.execute(
            "SELECT through_conversation_id FROM conversation_finalization_outbox"
        ).fetchone()[0] == 3
        db.execute("""CREATE TRIGGER reject_assistant BEFORE INSERT ON conversations
            WHEN NEW.role='assistant' BEGIN SELECT RAISE(IGNORE); END""")
    with pytest.raises(RuntimeError, match="incomplète"):
        server.save_conversation_turn("creator", "refus", "refus", "gemini_live", True)
    with connect() as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM conversation_finalization_outbox").fetchone()[0] == 1
