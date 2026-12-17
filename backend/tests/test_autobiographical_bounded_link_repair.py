"""Repair pages contain only actionable links, on disposable local storage."""
from contextlib import closing
import sqlite3

import libsql
import pytest

from memory.autobiographical import init_autobiographical_tables, sync_autobiographical_events
from storage.libsql_adapter import LibSQLConnectionAdapter


class CountedConnection:
    def __init__(self, db):
        self.db = db
        self.statements = []

    def __getattr__(self, name):
        return getattr(self.db, name)

    def execute(self, sql, params=()):
        self.statements.append(sql.strip())
        return self.db.execute(sql, params)


@pytest.fixture(params=["sqlite", "libsql"])
def db(request, tmp_path):
    path = str(tmp_path / "memory.db")
    if request.param == "sqlite":
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
    else:
        connection = LibSQLConnectionAdapter(libsql.connect(path))
    with closing(connection):
        counted = CountedConnection(connection)
        counted.execute(
            "CREATE TABLE conversations(id INTEGER PRIMARY KEY, user_id, role, content, created_at)"
        )
        counted.execute("CREATE INDEX owner_history ON conversations(user_id, id DESC)")
        init_autobiographical_tables(counted)
        yield counted


def _seed(db, rows):
    db.executemany("INSERT INTO conversations VALUES (?, ?, ?, ?, '2026-12-15')", rows)
    db.commit()
    sync_autobiographical_events(db, "owner", include_counts=False)
    db.execute("DELETE FROM autobiographical_links")
    db.commit()


def _links(db):
    return [tuple(row) for row in db.execute("""
        SELECT source.source_conversation_id, target.source_conversation_id
        FROM autobiographical_links AS link
        JOIN autobiographical_events AS source ON source.id=link.source_event_id
        JOIN autobiographical_events AS target ON target.id=link.target_event_id
        ORDER BY source.source_conversation_id, target.source_conversation_id
    """).fetchall()]


def _assert_read_only_replay(db):
    db.statements.clear()
    assert sync_autobiographical_events(db, "owner", limit=1, include_counts=False) == {
        "inserted": 0,
    }
    assert len(db.statements) == 2
    assert all(sql.startswith("SELECT") for sql in db.statements)
    assert not db.in_transaction


@pytest.mark.parametrize("corrupted_source", [1, 2])
def test_unrepairable_old_link_does_not_starve_valid_page(db, corrupted_source):
    _seed(db, [
        (1, "owner", "user", "old question"),
        (2, "owner", "assistant", "old answer"),
        (3, "owner", "user", "later question"),
        (4, "other", "user", "private"),
        (5, "owner", "assistant", "later answer"),
        (6, "owner", "user", "last question"),
        (7, "owner", "assistant", "last answer"),
    ])
    db.execute("UPDATE autobiographical_events SET content='tampered' WHERE source_conversation_id=?",
               (corrupted_source,))
    db.commit()

    sync_autobiographical_events(db, "owner", limit=1, include_counts=False)
    assert _links(db) == [(3, 5)]
    sync_autobiographical_events(db, "owner", limit=1, include_counts=False)
    assert _links(db) == [(3, 5), (6, 7)]
    _assert_read_only_replay(db)


def test_ambiguous_previous_turn_does_not_consume_repair_page(db):
    _seed(db, [
        (1, "owner", "user", "first unanswered"),
        (2, "owner", "user", "second question"),
        (3, "owner", "assistant", "ambiguous answer"),
        (4, "owner", "user", "clear question"),
        (5, "owner", "assistant", "clear answer"),
    ])
    sync_autobiographical_events(db, "owner", limit=1, include_counts=False)
    assert _links(db) == [(4, 5)]
    _assert_read_only_replay(db)


def test_unrelated_existing_link_does_not_prevent_repair_of_exact_pair(db):
    _seed(db, [
        (1, "owner", "user", "question one"),
        (2, "owner", "assistant", "answer one"),
        (3, "owner", "user", "question two"),
        (4, "owner", "assistant", "answer two"),
    ])
    db.execute("""
        INSERT INTO autobiographical_links
            (user_id, source_event_id, target_event_id, relation_type, created_at)
        SELECT 'owner', source.id, target.id, 'same_dialogue_turn', '2026-12-15'
        FROM autobiographical_events source, autobiographical_events target
        WHERE source.source_conversation_id=3 AND target.source_conversation_id=2
    """)
    db.commit()

    sync_autobiographical_events(db, "owner", limit=1, include_counts=False)
    assert _links(db) == [(1, 2), (3, 2)]
    sync_autobiographical_events(db, "owner", limit=1, include_counts=False)
    assert _links(db) == [(1, 2), (3, 2), (3, 4)]
    _assert_read_only_replay(db)


def test_complete_history_repair_scan_has_bounded_sqlite_work():
    """A complete 1,000-turn history must not do a quadratic join on links."""
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.row_factory = sqlite3.Row
        db = CountedConnection(connection)
        db.execute(
            "CREATE TABLE conversations(id INTEGER PRIMARY KEY, user_id, role, content, created_at)"
        )
        db.execute("CREATE INDEX owner_history ON conversations(user_id, id DESC)")
        init_autobiographical_tables(db)
        db.executemany(
            "INSERT INTO conversations VALUES (?, 'owner', ?, ?, '2026-12-15')",
            [(i, "user" if i % 2 else "assistant", f"message {i}") for i in range(1, 2001)],
        )
        db.commit()
        sync_autobiographical_events(db, "owner", limit=2000, include_counts=False)
        assert connection.execute("SELECT COUNT(*) FROM autobiographical_links").fetchone()[0] == 1000

        ticks = 0

        def progress():
            nonlocal ticks
            ticks += 1
            return 0

        # Use VM instructions rather than elapsed time: this is independent of
        # CPU speed. The old repair scan executes more than 5 million opcodes.
        connection.set_progress_handler(progress, 100)
        try:
            _assert_read_only_replay(db)
        finally:
            connection.set_progress_handler(None, 0)
        assert ticks < 5000  # Fewer than ~500,000 instructions.
