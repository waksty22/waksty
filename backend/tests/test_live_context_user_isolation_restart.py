"""Prove that the real Live WebSocket keeps user context isolated after restart."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_live_websocket_does_not_leak_private_context_after_process_restart(tmp_path):
    database = tmp_path / "live-user-isolation-restart.sqlite3"
    backend_dir = str(Path(__file__).resolve().parents[1])
    env = os.environ.copy()
    env["PYTHONPATH"] = backend_dir + os.pathsep + env.get("PYTHONPATH", "")
    env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    env["CHAPPIE_SQLITE_PATH"] = str(database)
    env.pop("TURSO_DATABASE_URL", None)
    env.pop("TURSO_AUTH_TOKEN", None)
    env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)

    writer = r'''
import os, sys
os.environ["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
os.environ["CHAPPIE_SQLITE_PATH"] = sys.argv[1]
os.environ.pop("TURSO_DATABASE_URL", None)
os.environ.pop("TURSO_AUTH_TOKEN", None)
import server
from learning.language import record_heard_word
server.init_db()
with server.db_connection() as db:
    record_heard_word(
        db, "creator", "zorbital",
        "Mot privé confirmé avant le redémarrage du processus.",
    )
    db.commit()
'''
    first = subprocess.run(
        [sys.executable, "-c", writer, str(database)],
        cwd=backend_dir, env=env, capture_output=True, text=True,
        check=False, timeout=30,
    )
    assert first.returncode == 0, first.stdout + first.stderr

    reader = r'''
import asyncio, json, os, sys
from contextlib import asynccontextmanager
os.environ["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
os.environ["CHAPPIE_SQLITE_PATH"] = sys.argv[1]
os.environ["GEMINI_API_KEY"] = "test-only-provider-key"
os.environ.pop("TURSO_DATABASE_URL", None)
os.environ.pop("TURSO_AUTH_TOKEN", None)
import server
server.init_db()

class ClientSocket:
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

class ProviderSocket:
    def __init__(self):
        self.sent = []
        self.ready = asyncio.Event()
        self.yielded = False
    async def send(self, raw):
        payload = json.loads(raw)
        self.sent.append(payload)
        if isinstance(payload.get("realtimeInput"), dict):
            self.ready.set()
    async def recv(self):
        return json.dumps({"setupComplete": {}})
    def __aiter__(self):
        return self
    async def __anext__(self):
        if self.yielded:
            raise StopAsyncIteration
        await asyncio.wait_for(self.ready.wait(), timeout=5)
        self.yielded = True
        return json.dumps({"serverContent": {
            "inputTranscription": {"text": ""},
            "outputTranscription": {"text": ""},
            "modelTurn": {"parts": [{"text": ""}]},
            "turnComplete": True,
        }})

def extract_context(provider):
    chunks = []
    for payload in provider.sent:
        content = payload.get("clientContent")
        if not isinstance(content, dict):
            continue
        for turn in content.get("turns", []):
            for part in turn.get("parts", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    chunks.append(part["text"])
    return "\n".join(chunks)

async def run_session(user_id):
    provider = ProviderSocket()
    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider
    server.supervised_gemini_connection = fake_connection
    client = ClientSocket()
    ticket = server.live_ws_tickets.issue(user_id)
    await server.websocket_endpoint(client, ticket=ticket)
    assert client.accepted
    assert any(item.get("type") == "connected" for item in client.sent)
    return extract_context(provider)

async def main():
    creator_context = await run_session("creator")
    original_owner = server.CHAPPIE_OWNER_ID
    server.CHAPPIE_OWNER_ID = "another-user"
    try:
        other_context = await run_session("another-user")
    finally:
        server.CHAPPIE_OWNER_ID = original_owner

    assert "zorbital" in creator_context, creator_context
    assert "zorbital" not in other_context, other_context
    print(json.dumps({
        "live_websocket": "executed",
        "process_restart": True,
        "creator_receives_own_private_word": "zorbital" in creator_context,
        "other_identity_excluded": "zorbital" not in other_context,
    }))

asyncio.run(main())
'''
    second = subprocess.run(
        [sys.executable, "-c", reader, str(database)],
        cwd=backend_dir, env=env, capture_output=True, text=True,
        check=False, timeout=45,
    )
    assert second.returncode == 0, second.stdout + second.stderr
    assert '"creator_receives_own_private_word": true' in second.stdout
    assert '"other_identity_excluded": true' in second.stdout
