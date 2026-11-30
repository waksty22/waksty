"""API regression tests for the metacognitive audit route."""
from __future__ import annotations

import asyncio


def test_cognition_audit_route_uses_database_and_persists_audit(
    monkeypatch, tmp_path
):
    import server

    database_path = tmp_path / "metacognition-audit.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)

    server.init_db()
    with server.db_connection() as db:
        server.log_cognitive_trace(
            db,
            "creator",
            "test_reasoning",
            "Trace de test pour vérifier l'audit métacognitif.",
            "verify",
            0.8,
        )
        db.commit()

    response = asyncio.run(server.api_cognition_audit(auth="creator"))

    assert response["audit"]["user_id"] == "creator"
    assert response["audit"]["trace_count"] == 1
    assert response["audit"]["confidence_available"] is True
    assert response["audit"]["confidence_sample_count"] == 1
    assert response["audit"]["findings"]["reasoning_quality_verified"] is False

    with server.db_connection() as db:
        rows = db.execute(
            "SELECT user_id, trace_count FROM metacognition_logs"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["user_id"] == "creator"
        assert rows[0]["trace_count"] == 1


def test_cognition_audit_is_user_scoped_and_does_not_rewrite_source_traces(
    monkeypatch, tmp_path
):
    import server

    database_path = tmp_path / "metacognition-user-isolation.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)

    server.init_db()
    with server.db_connection() as db:
        for user_id, decision in (
            ("creator", "owner decision"),
            ("another-user", "private decision"),
        ):
            server.log_cognitive_trace(
                db,
                user_id,
                "test_reasoning",
                "isolated trace",
                decision,
                0.4,
            )
        db.commit()

    response = asyncio.run(server.api_cognition_audit(auth="creator"))

    assert response["audit"]["user_id"] == "creator"
    assert response["audit"]["trace_count"] == 1
    assert response["audit"]["findings"]["reasoning_quality_verified"] is False

    with server.db_connection() as db:
        source_rows = db.execute(
            "SELECT user_id, decision_made FROM cognitive_traces ORDER BY user_id"
        ).fetchall()
        assert [(row["user_id"], row["decision_made"]) for row in source_rows] == [
            ("another-user", "private decision"),
            ("creator", "owner decision"),
        ]

        audit_rows = db.execute(
            "SELECT user_id, trace_count, findings FROM metacognition_logs"
        ).fetchall()
        assert len(audit_rows) == 1
        assert audit_rows[0]["user_id"] == "creator"
        assert audit_rows[0]["trace_count"] == 1
        assert '"reasoning_quality_verified": false' in audit_rows[0]["findings"]


def test_cognition_audit_reports_confidence_unavailable_without_traces(
    monkeypatch, tmp_path
):
    import server

    database_path = tmp_path / "metacognition-empty-audit.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)

    server.init_db()
    response = asyncio.run(server.api_cognition_audit(auth="creator"))

    assert response["audit"]["trace_count"] == 0
    assert response["audit"]["confidence_available"] is False
    assert response["audit"]["confidence_sample_count"] == 0
    assert response["audit"]["confidence_average"] == 0.0
    assert response["audit"]["confidence_trend"] == "insufficient_data"
