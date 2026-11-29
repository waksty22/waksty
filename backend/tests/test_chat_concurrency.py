"""Concurrency regression tests for the real authenticated Chat handler."""
from __future__ import annotations

import asyncio

import pytest


def test_concurrent_chat_requests_for_same_user_persist_independent_turns(
    monkeypatch, tmp_path
):
    """Two overlapping /api/chat calls must both complete without losing turns."""
    import server

    database_path = tmp_path / "concurrent-chat.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider_calls = 0
    both_requests_reached_provider = asyncio.Event()

    async def concurrent_fake_provider(contents, user_id, query=""):
        nonlocal provider_calls
        provider_calls += 1
        if provider_calls == 2:
            both_requests_reached_provider.set()
        await asyncio.wait_for(both_requests_reached_provider.wait(), timeout=5)
        return {"parts": [{"text": query}]}

    monkeypatch.setattr(server, "call_gemini", concurrent_fake_provider)

    async def exercise():
        first, second = await asyncio.gather(
            server.api_chat(
                server.ChatRequest(message="nebulaire"),
                auth="creator",
            ),
            server.api_chat(
                server.ChatRequest(message="quasar"),
                auth="creator",
            ),
        )
        return first, second

    first, second = asyncio.run(exercise())

    assert provider_calls == 2
    assert first["reply"] == "nebulaire"
    assert second["reply"] == "quasar"

    with server.db_connection() as db:
        turns = db.execute(
            """SELECT content FROM conversations
               WHERE user_id=? AND role='user'
               ORDER BY id""",
            ("creator",),
        ).fetchall()
        assert {row["content"] for row in turns} == {"nebulaire", "quasar"}

        vocabulary = {
            row["word"]
            for row in db.execute(
                "SELECT word FROM personal_vocabulary WHERE user_id=?",
                ("creator",),
            ).fetchall()
        }
        assert {"nebulaire", "quasar"} <= vocabulary

        saved_turns = db.execute(
            """SELECT COUNT(*) FROM conversations
               WHERE user_id=? AND role='assistant'
                 AND content IN ('nebulaire', 'quasar')""",
            ("creator",),
        ).fetchone()[0]
        assert saved_turns == 2
