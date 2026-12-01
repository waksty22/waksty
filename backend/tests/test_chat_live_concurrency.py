"""Cross-channel concurrency regression for Chat and Gemini Live."""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager


class _ClientSocket:
    def __init__(self):
        self.payloads = [{"action": "audio_chunk", "pcm_data": "AQI="}]
        self.sent = []
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def send_json(self, payload):
        self.sent.append(payload)

    async def receive_json(self):
        if self.payloads:
            return self.payloads.pop(0)
        await asyncio.Future()

    async def close(self, code=1000, reason=""):
        self.closed = True


class _LiveProvider:
    def __init__(self, overlap):
        self.overlap = overlap
        self.ready = asyncio.Event()
        self.sent = []

    async def send(self, raw):
        payload = json.loads(raw)
        self.sent.append(payload)
        if isinstance(payload.get("realtimeInput"), dict):
            self.ready.set()
            self.overlap.set()

    async def recv(self):
        return json.dumps({"setupComplete": {}})

    def __aiter__(self):
        return self

    async def __anext__(self):
        await asyncio.wait_for(self.ready.wait(), timeout=5)
        self.ready.clear()
        if getattr(self, "yielded", False):
            raise StopAsyncIteration
        self.yielded = True
        return json.dumps({"serverContent": {
            "inputTranscription": {"text": "nebulaire"},
            "outputTranscription": {"text": "nebulaire"},
            "modelTurn": {"parts": [{"text": "nebulaire"}]},
            "turnComplete": True,
        }})


def test_chat_and_live_concurrent_turns_share_storage_without_cross_channel_loss(
    monkeypatch, tmp_path
):
    """Actual Chat and Live handlers overlap while writing to one isolated user store."""
    import server

    database_path = tmp_path / "chat-live-concurrent.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    overlap = asyncio.Event()
    live_provider = _LiveProvider(overlap)

    async def fake_chat_provider(contents, user_id, query=""):
        await asyncio.wait_for(overlap.wait(), timeout=5)
        return {"parts": [{"text": query}]}

    @asynccontextmanager
    async def fake_live_connection(websocket):
        yield live_provider

    monkeypatch.setattr(server, "call_gemini", fake_chat_provider)
    monkeypatch.setattr(
        server, "supervised_gemini_connection", fake_live_connection
    )

    async def exercise():
        ticket = server.live_ws_tickets.issue("creator")
        client = _ClientSocket()
        chat_task = asyncio.create_task(server.api_chat(
            server.ChatRequest(message="quasar"), auth="creator"
        ))
        live_task = asyncio.create_task(
            server.websocket_endpoint(client, ticket=ticket)
        )
        chat_result, _ = await asyncio.wait_for(
            asyncio.gather(chat_task, live_task), timeout=10
        )
        return chat_result, client

    chat_result, client = asyncio.run(exercise())

    assert chat_result["reply"] == "quasar"
    assert client.accepted
    assert any(item.get("type") == "turn_complete" for item in client.sent)
    assert any(
        item.get("type") == "text" and item.get("text") == "nebulaire"
        for item in client.sent
    )

    with server.db_connection() as db:
        user_turns = {
            row["content"] for row in db.execute(
                """SELECT content FROM conversations
                   WHERE user_id=? AND role='user'""",
                ("creator",),
            ).fetchall()
        }
        assistant_turns = {
            row["content"] for row in db.execute(
                """SELECT content FROM conversations
                   WHERE user_id=? AND role='assistant'""",
                ("creator",),
            ).fetchall()
        }
        vocabulary = {
            row["word"] for row in db.execute(
                "SELECT word FROM personal_vocabulary WHERE user_id=?",
                ("creator",),
            ).fetchall()
        }

    assert {"quasar", "nebulaire"} <= user_turns
    assert {"quasar", "nebulaire"} <= assistant_turns
    assert {"quasar", "nebulaire"} <= vocabulary
