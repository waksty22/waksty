"""Prove Chat and Live exchange confirmed learning across OS process restarts."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]


def _run(script: str, database: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR) + os.pathsep + env.get("PYTHONPATH", "")
    env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    env["CHAPPIE_SQLITE_PATH"] = str(database)
    env["GEMINI_API_KEY"] = "test-only-provider-key"
    env.pop("TURSO_DATABASE_URL", None)
    env.pop("TURSO_AUTH_TOKEN", None)
    env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)
    return subprocess.run(
        [sys.executable, "-c", script, str(database)],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )


def test_chat_live_learning_crosses_two_independent_process_restarts(tmp_path):
    """Chat learns first, Live recalls and adds a word, then Chat recalls it."""
    database = tmp_path / "chat-live-cross-process.sqlite3"

    chat_writer = r'''
import asyncio, json, os, sys
os.environ["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
os.environ["CHAPPIE_SQLITE_PATH"] = sys.argv[1]
os.environ["GEMINI_API_KEY"] = "test-only-provider-key"
os.environ.pop("TURSO_DATABASE_URL", None)
os.environ.pop("TURSO_AUTH_TOKEN", None)
import server

server.init_db()

class FakeResponse:
    status_code = 200
    text = ""
    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": "zorbital"}]}}]}

class FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, exc_type, exc, traceback):
        return False
    async def post(self, url, *, params, json):
        return FakeResponse()

server.httpx.AsyncClient = FakeAsyncClient
result = asyncio.run(
    server.api_chat(server.ChatRequest(message="zorbital"), auth="creator")
)
assert result["reply"] == "zorbital", result
with server.db_connection() as db:
    words = {row["word"] for row in db.execute(
        "SELECT word FROM personal_vocabulary WHERE user_id=?",
        ("creator",),
    ).fetchall()}
assert "zorbital" in words, words
print(json.dumps({"chat_learned": "zorbital" in words}))
'''
    first = _run(chat_writer, database)
    assert first.returncode == 0, first.stdout + first.stderr
    assert '"chat_learned": true' in first.stdout

    live_turn = r'''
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
        self.payloads = [{"action": "audio_chunk", "pcm_data": "AQID"}]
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
            "inputTranscription": {"text": "velociraptor"},
            "outputTranscription": {"text": "zorbital"},
            "modelTurn": {"parts": [{"text": "zorbital"}]},
            "turnComplete": True,
        }})

provider = ProviderSocket()
@asynccontextmanager
async def fake_connection(websocket):
    yield provider
server.supervised_gemini_connection = fake_connection

client = ClientSocket()
ticket = server.live_ws_tickets.issue("creator")
asyncio.run(server.websocket_endpoint(client, ticket=ticket))
assert client.accepted
assert any(item.get("type") == "turn_complete" for item in client.sent)
context_chunks = []
for payload in provider.sent:
    content = payload.get("clientContent")
    if not isinstance(content, dict):
        continue
    for turn in content.get("turns", []):
        for part in turn.get("parts", []):
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                context_chunks.append(part["text"])
initial_context = "\n".join(context_chunks)
assert "zorbital" in initial_context, initial_context
with server.db_connection() as db:
    words = {row["word"] for row in db.execute(
        "SELECT word FROM personal_vocabulary WHERE user_id=?",
        ("creator",),
    ).fetchall()}
assert {"zorbital", "velociraptor"} <= words, words
print(json.dumps({
    "live_recalled_chat_word": "zorbital" in initial_context,
    "live_added_new_word": "velociraptor" in words,
}))
'''
    second = _run(live_turn, database)
    assert second.returncode == 0, second.stdout + second.stderr
    assert '"live_recalled_chat_word": true' in second.stdout
    assert '"live_added_new_word": true' in second.stdout

    chat_reader = r'''
import asyncio, json, os, sys
os.environ["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
os.environ["CHAPPIE_SQLITE_PATH"] = sys.argv[1]
os.environ["GEMINI_API_KEY"] = "test-only-provider-key"
os.environ.pop("TURSO_DATABASE_URL", None)
os.environ.pop("TURSO_AUTH_TOKEN", None)
import server
server.init_db()
captured = {}

class FakeResponse:
    status_code = 200
    text = ""
    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": "velociraptor"}]}}]}

class FakeAsyncClient:
    def __init__(self, *args, **kwargs):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, exc_type, exc, traceback):
        return False
    async def post(self, url, *, params, json):
        captured["context"] = json["contents"][0]["parts"][0]["text"]
        return FakeResponse()

server.httpx.AsyncClient = FakeAsyncClient
result = asyncio.run(
    server.api_chat(
        server.ChatRequest(message="Rappelle le mot entendu en Live."),
        auth="creator",
    )
)
assert result["reply"] == "velociraptor", result
context = captured["context"]
assert "zorbital" in context, context
assert "velociraptor" in context, context
assert "ESPACE COGNITIF COMMUN" in context, context
print(json.dumps({
    "chat_recalled_live_word": "velociraptor" in context,
    "chat_retained_original_word": "zorbital" in context,
    "shared_brain_context": "ESPACE COGNITIF COMMUN" in context,
}))
'''
    third = _run(chat_reader, database)
    assert third.returncode == 0, third.stdout + third.stderr
    assert '"chat_recalled_live_word": true' in third.stdout
    assert '"chat_retained_original_word": true' in third.stdout
    assert '"shared_brain_context": true' in third.stdout
