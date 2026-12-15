from __future__ import annotations

import sqlite3
import sys
import types

from storage.turso_compat import inspect_turso_driver


def test_turso_compatibility_checks_the_production_adapter(monkeypatch):
    monkeypatch.setenv("TURSO_DATABASE_URL", "libsql://test.invalid")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "test-token")
    monkeypatch.setitem(
        sys.modules,
        "libsql",
        types.SimpleNamespace(
            connect=lambda **kwargs: sqlite3.connect(":memory:")
        ),
    )

    result = inspect_turso_driver()

    assert result["configured"] is True
    assert result["connected"] is True
    assert result["compatible"] is True
    assert result["read_only"] is True
    assert result["data_contents_exposed"] is False
    assert result["compatibility_basis"] == "production_libsql_adapter"
    assert result["blockers"] == []
    assert result["checks"]["production_adapter"] is True
    assert result["checks"]["named_row_access"] is True
    assert "sqlite_connection_type" not in result["checks"]
    assert "sqlite_row_factory" not in result["checks"]


def test_turso_spatial_recall_respects_expression_limit_and_consent():
    from cognition.shared_brain import TABLES, _rows
    from storage.libsql_adapter import LibSQLConnectionAdapter

    raw = sqlite3.connect(":memory:")
    try:
        raw.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        raw.executescript("""
            CREATE TABLE spatial_sessions(user_id, session_id, consented, started_at);
            CREATE TABLE spatial_visits(user_id, session_id, recorded_at);
            CREATE TABLE place_memories(user_id, session_id, label, description,
                                        visual_signature, confirmation_evidence, last_seen_at);
            INSERT INTO spatial_sessions VALUES
                ('creator','old',1,'2020-01-01'),
                ('creator','recent',1,'2025-01-01'),
                ('creator','denied',0,'2026-01-01');
            INSERT INTO spatial_visits SELECT user_id, session_id, started_at FROM spatial_sessions;
            INSERT INTO place_memories
                SELECT user_id, session_id, '', '', '',
                       CASE WHEN session_id='recent' THEN 'gare' ELSE 'musée' END, started_at
                FROM spatial_sessions;
        """)
        db = LibSQLConnectionAdapter(raw)
        query = " ".join([f"absent{i}" for i in range(11)] + ["musee"])
        for key in ("spatial_sessions", "spatial_visits", "place_memories"):
            rows = _rows(db, *TABLES[key], "creator", 8, query)
            assert [row["session_id"] for row in rows] == ["old", "recent"]
    finally:
        raw.close()
