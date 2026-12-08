"""Regression tests for bounded autobiographical recall metadata round-trips."""
from __future__ import annotations

import sqlite3

from backend.memory.autobiographical import search_autobiographical_events


class CountingConnection:
    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self.metadata_checks = 0

    def execute(self, sql, parameters=()):
        if "sqlite_master" in sql:
            self.metadata_checks += 1
        return self.connection.execute(sql, parameters)


def test_autobiographical_search_checks_source_table_once_across_pages():
    raw = sqlite3.connect(":memory:")
    raw.row_factory = sqlite3.Row
    raw.execute(
        """CREATE TABLE conversations (
            id INTEGER PRIMARY KEY, user_id TEXT, role TEXT,
            content TEXT, created_at TEXT
        )"""
    )
    raw.execute(
        """CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY, user_id TEXT, source_conversation_id INTEGER,
            actor TEXT, event_type TEXT, content TEXT, happened_at TEXT,
            importance INTEGER
        )"""
    )
    timestamp = "2026-12-01T10:00:00Z"
    conversations = [
        (event_id, "creator", "assistant", "cobalt memory note", timestamp)
        for event_id in range(1, 502)
    ]
    events = [
        (event_id, "creator", event_id, "assistant", "chappie_response",
         "cobalt memory note", timestamp, 2)
        for event_id in range(1, 502)
    ]
    raw.executemany(
        "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)", conversations
    )
    raw.executemany(
        """INSERT INTO autobiographical_events
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        events,
    )
    raw.commit()
    db = CountingConnection(raw)

    results = search_autobiographical_events(db, "creator", "cobalt memory", limit=3)

    assert len(results) == 3
    assert all(item["content"] == "cobalt memory note" for item in results)
    assert db.metadata_checks == 1


def test_autobiographical_source_validation_keeps_missing_table_compatibility():
    from backend.memory.autobiographical import (
        _matching_autobiographical_source_event_ids,
    )

    raw = sqlite3.connect(":memory:")
    db = CountingConnection(raw)
    items = [{"id": 7, "source_conversation_id": 70}]

    assert _matching_autobiographical_source_event_ids(
        db, "creator", items, source_table_exists=False
    ) == {7}
    assert db.metadata_checks == 0
