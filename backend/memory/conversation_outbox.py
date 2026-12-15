"""Durable outbox for post-commit conversation finalization.

Conversation rows and their pending finalization marker are committed in the
same database transaction. A later process can safely retry consolidation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_conversation_finalization_outbox(db: Any) -> None:
    # Both enqueue and recovery run on every Live turn. Check the table and
    # both indexes together, without caching schema state across connections.
    ready = db.execute("""
        SELECT COUNT(*) FROM sqlite_master
        WHERE tbl_name='conversation_finalization_outbox'
          AND ((type='table' AND name='conversation_finalization_outbox')
               OR (type='index' AND name IN (
                   'idx_conversation_finalization_pending',
                   'idx_conversation_finalization_user_pending'
               )))
    """).fetchone()
    if ready is not None and ready[0] == 3:
        return
    db.execute("""
        CREATE TABLE IF NOT EXISTS conversation_finalization_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            through_conversation_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'completed')),
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            last_attempt_at TEXT NOT NULL DEFAULT '',
            completed_at TEXT NOT NULL DEFAULT '',
            UNIQUE(user_id, through_conversation_id)
        )
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_conversation_finalization_pending
        ON conversation_finalization_outbox(status, id)
    """)
    db.execute("""
        CREATE INDEX IF NOT EXISTS idx_conversation_finalization_user_pending
        ON conversation_finalization_outbox(user_id, status, id)
    """)


def enqueue_conversation_finalization(
    db: Any, user_id: str, through_conversation_id: int,
) -> bool:
    if not isinstance(user_id, str):
        raise ValueError("A valid user and conversation cursor are required")
    user = user_id.strip()
    if not user or len(user) > 128:
        raise ValueError("A valid user and conversation cursor are required")
    if type(through_conversation_id) is not int or not 1 <= through_conversation_id < 2**63:
        raise ValueError("A valid user and conversation cursor are required")
    through_id = through_conversation_id
    init_conversation_finalization_outbox(db)
    cursor = db.execute("""
        INSERT OR IGNORE INTO conversation_finalization_outbox
            (user_id, through_conversation_id, status, attempts, created_at)
        VALUES (?, ?, 'pending', 0, ?)
    """, (user, through_id, _now()))
    return cursor.rowcount == 1


# SQLite affinity alone does not guarantee integer cursors or counters.
# Leave malformed jobs untouched for diagnosis, including saturated counters.
_RETRYABLE = """typeof(user_id)='text'
    AND length(CAST(user_id AS BLOB)) BETWEEN 1 AND 512
    AND typeof(through_conversation_id)='integer' AND through_conversation_id > 0
    AND typeof(attempts)='integer' AND attempts BETWEEN 0 AND 9223372036854775806"""


def list_pending_conversation_finalizations(
    db: Any, limit: int = 100, user_id: str | None = None,
    after_id: int | None = None,
) -> list[dict[str, Any]]:
    """Expose invalid job IDs during global scans, never as retryable owner jobs."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("A valid outbox limit is required")
    if user_id is not None and (not isinstance(user_id, str) or not user_id.strip()):
        raise ValueError("A valid user filter is required")
    if after_id is not None and (type(after_id) is not int or not 0 <= after_id < 2**63):
        raise ValueError("A valid outbox cursor is required")
    init_conversation_finalization_outbox(db)
    where = "status='pending'"
    params: list[Any] = []
    if user_id is not None:
        # Filter before LIMIT so a full page of bad rows cannot starve Live.
        where += f" AND user_id=? AND {_RETRYABLE}"
        params.append(user_id.strip())
    if after_id is not None:
        where += " AND id>?"
        params.append(after_id)
    params.append(max(1, min(limit, 500)))
    # Keep every position when paging at startup, even a whole damaged page.
    # Fetch owner bytes to isolate invalid UTF-8 before the driver decodes it.
    rows = db.execute(f"""
        SELECT id, CASE WHEN {_RETRYABLE} THEN CAST(user_id AS BLOB) END AS owner,
               CASE WHEN typeof(through_conversation_id)='integer'
                    THEN through_conversation_id END AS cursor_id,
               CASE WHEN typeof(attempts)='integer' THEN attempts END AS attempts
        FROM conversation_finalization_outbox
        WHERE {where}
        ORDER BY id ASC
        LIMIT ?
    """, params).fetchall()
    result = []
    for row in rows:
        try:
            owner = (row["owner"] or b"").decode("utf-8")
        except UnicodeDecodeError:
            owner = ""
        if not owner or owner != owner.strip() or len(owner) > 128:
            result.append({"id": row["id"], "invalid": True})
            continue
        result.append({
            "id": row["id"], "user_id": owner,
            "through_conversation_id": row["cursor_id"], "attempts": row["attempts"],
        })
    return result


def mark_conversation_finalization(
    db: Any, job_id: int, error: str | None = None,
) -> None:
    _mark_jobs(db, [job_id], error, user_id=None)


def mark_conversation_finalizations(
    db: Any, user_id: str, job_ids: list[int], error: str | None = None,
) -> int:
    """Acknowledge only pending jobs read for this owner in one outbox page."""
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("A valid user filter is required")
    return _mark_jobs(db, job_ids, error, user_id=user_id)


def _mark_jobs(db: Any, job_ids: list[int], error: str | None, user_id: str | None) -> int:
    if not isinstance(job_ids, list) or len(job_ids) > 500 or any(
        type(job_id) is not int or not 1 <= job_id < 2**63 for job_id in job_ids
    ):
        raise ValueError("A valid outbox job identifier is required")
    if not job_ids:
        return 0
    now = _now()
    params: list[Any]
    if error is not None:
        assignments = "last_error=?, last_attempt_at=?"
        params = [str(error)[:1000], now]
    else:
        assignments = "last_error='', last_attempt_at=?, status='completed', completed_at=?"
        params = [now, now]
    placeholders = ",".join("?" for _ in job_ids)
    params.extend(job_ids)
    owner_filter = ""
    if user_id is not None:
        owner_filter = " AND user_id=?"
        params.append(user_id)
    cursor = db.execute(f"""
        UPDATE conversation_finalization_outbox
        SET attempts=attempts+1, {assignments}
        WHERE status='pending' AND id IN ({placeholders}){owner_filter} AND {_RETRYABLE}
    """, params)
    return cursor.rowcount
