"""Read-only integrity diagnostics for autobiographical memory.

This module deliberately never repairs, deletes, or rewrites memory rows.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from .autobiographical import (
    _is_valid_autobiographical_event,
    _validated_user_id,
)


def autobiographical_integrity_report(
    db: sqlite3.Connection, user_id: str
) -> dict[str, int | bool]:
    """Describe memory/source inconsistencies without mutating either table."""
    user_id = _validated_user_id(user_id)
    source_table = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='conversations'"
    ).fetchone()
    if source_table is None:
        return {
            "source_table_available": False,
            "total_events": int(db.execute(
                "SELECT COUNT(*) FROM autobiographical_events WHERE user_id=?",
                (user_id,),
            ).fetchone()[0]),
            "valid_events": 0,
            "malformed_events": 0,
            "missing_source_events": 0,
            "mismatched_source_events": 0,
            "unindexed_valid_sources": 0,
        }

    # Count eligible source messages in SQL, but stream indexed events and
    # their referenced conversations in bounded pages. A diagnostic request
    # must not materialize a user's complete lifelong history in Render RAM.
    valid_source_count = int(db.execute(
        """
        SELECT COUNT(*)
        FROM conversations
        WHERE user_id=?
          AND typeof(id)='integer' AND id > 0
          AND role IN ('user', 'assistant')
          AND typeof(content)='text' AND length(trim(content, char(9)||char(10)||char(11)||char(12)||char(13)||' '||char(28)||char(29)||char(30)||char(31)||char(133)||char(160)||char(5760)||char(8192)||char(8193)||char(8194)||char(8195)||char(8196)||char(8197)||char(8198)||char(8199)||char(8200)||char(8201)||char(8202)||char(8232)||char(8233)||char(8239)||char(8287)||char(12288))) > 0
          AND typeof(created_at)='text'
          AND julianday(created_at) IS NOT NULL
        """,
        (user_id,),
    ).fetchone()[0])

    total_events = 0
    malformed = 0
    missing_source = 0
    mismatched_source = 0
    valid = 0
    indexed_valid_source_count = 0
    page_size = 500
    last_seen_id = 0

    while True:
        events = db.execute(
            """
            SELECT id, source_conversation_id, actor, event_type, content,
                   happened_at, importance
            FROM autobiographical_events
            WHERE user_id=? AND id>?
            ORDER BY id ASC
            LIMIT ?
            """,
            (user_id, last_seen_id, page_size),
        ).fetchall()
        if not events:
            break

        total_events += len(events)
        last_seen_id = int(events[-1]["id"])
        valid_items = [
            dict(row) for row in events
            if _is_valid_autobiographical_event(dict(row))
        ]
        source_ids = list(dict.fromkeys(
            item["source_conversation_id"] for item in valid_items
        ))
        if source_ids:
            placeholders = ",".join("?" for _ in source_ids)
            sources = db.execute(
                f"""
                SELECT id, user_id, role, content, created_at
                FROM conversations
                WHERE user_id=? AND id IN ({placeholders})
                """,
                (user_id, *source_ids),
            ).fetchall()
            source_by_id = {row["id"]: row for row in sources}
        else:
            source_by_id = {}

        indexed_source_ids: set[int] = set()
        for row in events:
            item = dict(row)
            if not _is_valid_autobiographical_event(item):
                malformed += 1
                continue
            source = source_by_id.get(item["source_conversation_id"])
            if source is None:
                missing_source += 1
                continue
            content = source["content"]
            matches = (
                source["role"] == item["actor"]
                and isinstance(content, str)
                and content.strip()[:8000] == item["content"]
                and source["created_at"] == item["happened_at"]
            )
            if not matches:
                mismatched_source += 1
                continue
            valid += 1
            indexed_source_ids.add(item["source_conversation_id"])

        # The schema's UNIQUE(user_id, source_conversation_id) constraint
        # makes source IDs unique across pages; only the current page's IDs
        # are retained in memory.
        indexed_valid_source_count += len(indexed_source_ids)
        if len(events) < page_size:
            break

    return {
        "source_table_available": True,
        "total_events": total_events,
        "valid_events": valid,
        "malformed_events": malformed,
        "missing_source_events": missing_source,
        "mismatched_source_events": mismatched_source,
        "unindexed_valid_sources": valid_source_count - indexed_valid_source_count,
    }
