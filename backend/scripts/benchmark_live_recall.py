"""Measure local Chat/Live overlap with synthetic PCM and provider, never production.

Run as a separate process from the repository root with the test dependencies.
One sample starts a fresh Live session on a growing SQLite history while a
written turn runs for the same owner. No network or microphone timing is implied.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch


async def measure(samples: int, directory: Path) -> dict:
    import server

    if server.DB_PATH != directory / "synthetic.sqlite" or server.STORAGE_MIGRATION_PENDING_CUTOVER:
        raise RuntimeError("Expected disposable local storage")
    server.init_db()
    return await _measure_workload(server, samples)


async def _measure_workload(server, samples: int, *, timeout=30):
    """Same synthetic provider and application handlers on an already isolated store."""
    from test_chat_live_shared_learning_e2e import FakeClientWebSocket, FakeGeminiLiveSocket

    class AudioProvider(FakeGeminiLiveSocket):
        async def __anext__(self):
            message = json.loads(await super().__anext__())
            message["serverContent"]["modelTurn"]["parts"].append({
                "inlineData": {"data": "AQI=", "mimeType": "audio/pcm;rate=24000"},
            })
            return json.dumps(message)

    class TimedClient(FakeClientWebSocket):
        async def receive_json(self):
            payload = await super().receive_json()
            self.times["pcm"] = time.perf_counter()
            return payload

        async def send_json(self, payload):
            self.times.setdefault(payload["type"], time.perf_counter())
            await super().send_json(payload)

    @asynccontextmanager
    async def live_provider(_client):
        yield AudioProvider("zorbital", "zorbital")

    async def chat_provider(contents, user_id, query=""):
        return {"parts": [{"text": "zorbital"}]}

    startup, response, complete = [], [], []
    with patch.object(server, "supervised_gemini_connection", live_provider), \
            patch.object(server, "call_gemini", chat_provider):
        for _ in range(samples):
            client = TimedClient([{"action": "audio_chunk", "pcm_data": "AQI="}])
            client.times = {}
            ticket = server.live_ws_tickets.issue("creator")
            start = time.perf_counter()
            _, chat = await asyncio.wait_for(asyncio.gather(
                server.websocket_endpoint(client, ticket=ticket),
                server.api_chat(server.ChatRequest(message="zorbital"), auth="creator"),
            ), timeout=timeout)
            if chat["reply"] != "zorbital" or "turn_complete" not in client.times:
                raise AssertionError("Missing completed turn")
            startup.append(client.times["connected"] - start)
            response.append(client.times["audio_stream"] - client.times["pcm"])
            complete.append(time.perf_counter() - start)
        await asyncio.gather(*server._conversation_finalization_tasks)

    with server.db_connection() as db:
        turns = db.execute(
            "SELECT count(*) FROM cognitive_cycle_runs WHERE status='completed'"
        ).fetchone()[0]
        messages = db.execute("SELECT count(*) FROM conversations").fetchone()[0]
        if turns != samples * 2 or messages != samples * 4:
            raise AssertionError(f"Expected two durable turns per sample, got {turns} cycles and {messages} messages")

        # Check actual decisions and payloads, not just successful HTTP responses.
        values = db.execute("""
            SELECT
              (SELECT COUNT(*) FROM sensory_observations WHERE user_id='creator'
               AND modality='audio' AND source='gemini_live_transcription' AND content='zorbital'),
              (SELECT COUNT(*) FROM autobiographical_events e JOIN conversations c
               ON c.id=e.source_conversation_id AND e.user_id=c.user_id
               WHERE c.user_id='creator' AND e.content=c.content AND c.content='zorbital'
               AND e.actor=c.role),
              (SELECT COUNT(*) FROM conversations WHERE role='user' AND content='zorbital'),
              (SELECT COUNT(*) FROM conversation_finalization_outbox WHERE status='completed'),
              (SELECT exposure_count FROM personal_vocabulary
               WHERE user_id='creator' AND state='heard' AND word='zorbital'),
              (SELECT COUNT(*) FROM affective_history WHERE user_id='creator' AND source='gemini_live'),
              (SELECT COUNT(*) FROM affective_history WHERE user_id='creator' AND source='classic_chat')
        """).fetchone()
        if tuple(values) != (samples, messages, turns, turns, turns, samples, samples):
            raise AssertionError("Synthetic transcript, memory, finalization or learning mismatch")

    def summary(times):
        return {f"p{p}": round(sorted(times)[math.ceil(p * samples / 100) - 1] * 1000, 2)
                for p in (50, 95)}

    return {"workload": "synthetic-pcm-chat-zorbital-v1",
            "checks": dict(zip(("audio", "episodes", "user_messages", "finalized",
                                "heard_exposures", "live_affect", "chat_affect"), values)),
            "samples": samples, "cycles": turns, "messages": messages,
            "startup_ms": summary(startup), "pcm_to_first_audio_ms": summary(response),
            "chat_live_completion_ms": summary(complete)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("samples must be in 1..100")
    backend = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(backend), str(backend / "tests")]
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        os.environ.update(
            CHAPPIE_STORAGE_BACKEND="sqlite", CHAPPIE_DATA_DIR=str(directory),
            CHAPPIE_SQLITE_PATH=str(directory / "synthetic.sqlite"),
            CHAPPIE_COGNITIVE_CYCLE_STORAGE="1", CHAPPIE_OWNER_ID="creator",
            TURSO_DATABASE_URL="", TURSO_AUTH_TOKEN="", CHAPPIE_ALLOW_TURSO_MIGRATION="0",
            GEMINI_API_KEY="synthetic", PYTHON_DOTENV_DISABLED="1",
        )
        with patch("socket.socket.connect", side_effect=RuntimeError("Network disabled")):
            print(json.dumps(asyncio.run(measure(args.samples, directory))))
