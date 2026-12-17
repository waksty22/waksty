"""End-to-end proof that Chat and Gemini Live share one durable learning store.

The provider is a deterministic fake WebSocket. The application Chat handler and
actual FastAPI Live WebSocket route are exercised against an isolated SQLite file.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

class FakeClientWebSocket:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.sent: list[dict] = []
        self.accepted = False
        self.closed = False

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
        self.close_code = code
        self.close_reason = reason


class FakeGeminiLiveSocket:
    def __init__(
        self,
        user_text: str = "",
        assistant_text: str = "",
        *,
        turn_complete: bool = True,
    ):
        self.user_text = user_text
        self.assistant_text = assistant_text
        self.turn_complete = turn_complete
        self.sent: list[dict] = []
        self._ready = asyncio.Event()
        self._yielded = False

    async def send(self, raw: str) -> None:
        payload = json.loads(raw)
        self.sent.append(payload)
        if isinstance(payload.get("realtimeInput"), dict):
            self._ready.set()

    async def recv(self) -> str:
        return json.dumps({"setupComplete": {}})

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        if self._yielded:
            raise StopAsyncIteration
        await asyncio.wait_for(self._ready.wait(), timeout=5)
        self._yielded = True
        server_content = {
            "inputTranscription": {"text": self.user_text},
            "outputTranscription": {"text": self.assistant_text},
            "modelTurn": {"parts": [{"text": self.assistant_text}]},
        }
        if self.turn_complete:
            server_content["turnComplete"] = True
        return json.dumps({"serverContent": server_content})

    @property
    def initial_history_text(self) -> str:
        for payload in self.sent:
            client_content = payload.get("clientContent")
            if not isinstance(client_content, dict):
                continue
            chunks = []
            for turn in client_content.get("turns", []):
                for part in turn.get("parts", []):
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        chunks.append(part["text"])
            return "\n".join(chunks)
        return ""


def test_chat_and_live_share_persisted_learning_and_interrupted_turns_are_history_only(
    monkeypatch, tmp_path
):
    import server
    from cognition.shared_brain import get_shared_brain_snapshot

    database_path = tmp_path / "shared-chat-live.sqlite3"
    database_path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    # Exercise the opt-in cognitive-cycle instrumentation on real Chat and
    # Live handlers while keeping every write inside this isolated test DB.
    monkeypatch.setenv("CHAPPIE_COGNITIVE_CYCLE_STORAGE", "1")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    replies = iter(("zorbital", "velociraptor"))

    async def fake_chat_provider(contents, user_id, query=""):
        return {"parts": [{"text": next(replies)}]}

    monkeypatch.setattr(server, "call_gemini", fake_chat_provider)

    provider_sockets: list[FakeGeminiLiveSocket] = []

    @asynccontextmanager
    async def fake_supervised_gemini_connection(websocket):
        yield provider_sockets.pop(0)

    monkeypatch.setattr(
        server, "supervised_gemini_connection", fake_supervised_gemini_connection
    )

    def run_live_session(user_id: str, fake_socket: FakeGeminiLiveSocket):
        provider_sockets.append(fake_socket)
        ticket = server.live_ws_tickets.issue(user_id)
        fake_client = FakeClientWebSocket([
            {"action": "audio_chunk", "pcm_data": "AQI="}
        ])
        asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))
        assert fake_client.accepted
        assert any(item.get("type") == "connected" for item in fake_client.sent)
        return fake_client.sent, fake_socket.initial_history_text

    # Chat -> vocabulary: this exercises the real API handler and run_brain,
    # with only the external Gemini HTTP provider replaced by a deterministic fake.
    chat_one = asyncio.run(
        server.api_chat(server.ChatRequest(message="zorbital"), auth="creator")
    )
    assert chat_one["reply"] == "zorbital"
    with server.db_connection() as cycle_db:
        chat_cycles = cycle_db.execute(
            "SELECT id, status, current_stage FROM cognitive_cycle_runs "
            "WHERE user_id=?",
            ("creator",),
        ).fetchall()
        assert len(chat_cycles) == 1
        assert chat_cycles[0]["status"] == "completed"
        assert chat_cycles[0]["current_stage"] == "consolidation"
        assert cycle_db.execute(
            "SELECT COUNT(*) FROM cognitive_cycle_events WHERE run_id=?",
            (chat_cycles[0]["id"],),
        ).fetchone()[0] == 7

    # Close and reopen the database connection before inspecting shared memory.
    with server.db_connection() as reopened:
        snapshot_after_chat = get_shared_brain_snapshot(reopened, "creator")
        assert "zorbital" in {
            row["word"] for row in snapshot_after_chat["vocabulary"]
        }

    # Live cognitive doubt uses the same evidence-based policy as Chat.
    # This fake retrieval result is isolated to the test; no production memory is touched.
    monkeypatch.setattr(
        server,
        "retrieve_memories",
        lambda user_id, query="", limit=10: [{"confidence": 0.2}],
    )

    # Chat -> Live: the real Live endpoint receives the same persisted word in
    # its initial context, then confirms and commits a new spoken word exactly once.
    live_socket = FakeGeminiLiveSocket("velociraptor", "zorbital")
    live_messages, live_context = run_live_session("creator", live_socket)
    assert "zorbital" in live_context
    assert "ESPACE COGNITIF COMMUN" in live_context
    setup = next(payload["setup"] for payload in live_socket.sent if "setup" in payload)
    assert "savoir général de Gemini" in setup["systemInstruction"]["parts"][0]["text"]
    assert "savoir général de Gemini" in server.get_identity_prompt("creator", query="zorbital")
    assert "STATISTIQUES DES DONNÉES PERSISTÉES" in live_context
    assert "velociraptor" not in live_context
    assert any(item.get("type") == "turn_complete" for item in live_messages)
    with server.db_connection() as trace_db:
        live_traces = trace_db.execute(
            "SELECT thought_type, context_summary FROM cognitive_traces WHERE user_id=?",
            ("creator",),
        ).fetchall()
        assert any(row["thought_type"] == "incertitude_contexte_memoire_gemini_live" for row in live_traces)
        assert all("velociraptor" not in row["context_summary"] for row in live_traces)
    assert any(
        item.get("type") == "text" and item.get("text") == "zorbital"
        for item in live_messages
    )
    with server.db_connection() as cycle_db:
        live_cycles = cycle_db.execute(
            "SELECT id, status, current_stage FROM cognitive_cycle_runs "
            "WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
        assert len(live_cycles) == 2
        assert all(row["status"] == "completed" for row in live_cycles)
        assert all(row["current_stage"] == "consolidation" for row in live_cycles)
        assert all(
            cycle_db.execute(
                "SELECT COUNT(*) FROM cognitive_cycle_events WHERE run_id=?",
                (row["id"],),
            ).fetchone()[0] == 7
            for row in live_cycles
        )

    with server.db_connection() as reopened:
        snapshot_after_live = get_shared_brain_snapshot(reopened, "creator")
        words = {row["word"] for row in snapshot_after_live["vocabulary"]}
        assert {"zorbital", "velociraptor"} <= words
        assert reopened.execute(
            "SELECT COUNT(*) FROM journal WHERE user_id=? AND kind='gemini_live'",
            ("creator",),
        ).fetchone()[0] == 1
        assert reopened.execute(
            "SELECT COUNT(*) FROM sensory_observations "
            "WHERE user_id=? AND source='gemini_live_transcription'",
            ("creator",),
        ).fetchone()[0] == 1

    # Live -> Chat after a fresh connection: Chat can now repeat the word
    # that was first heard and committed through Gemini Live.
    chat_two = asyncio.run(
        server.api_chat(
            server.ChatRequest(message="velociraptor"),
            auth="creator",
        )
    )
    assert chat_two["reply"] == "velociraptor"
    with server.db_connection() as cycle_db:
        assert cycle_db.execute(
            "SELECT COUNT(*) FROM cognitive_cycle_runs WHERE user_id=?",
            ("creator",),
        ).fetchone()[0] == 3

    # A second real Live endpoint session reconstructs its initial context
    # from the reopened database and sees both confirmed words.
    reconnect_socket = FakeGeminiLiveSocket("", "", turn_complete=True)
    reconnect_messages, reconnect_context = run_live_session(
        "creator", reconnect_socket
    )
    assert "zorbital" in reconnect_context
    assert "velociraptor" in reconnect_context
    assert any(item.get("type") == "turn_complete" for item in reconnect_messages)

    # A separate owner context on the same isolated database must not receive
    # the creator's transcript or vocabulary through the actual Live endpoint.
    other_user_socket = FakeGeminiLiveSocket("", "", turn_complete=True)
    owner_id = server.CHAPPIE_OWNER_ID
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "other-user")
    try:
        _, other_user_context = run_live_session(
            "other-user", other_user_socket
        )
    finally:
        monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", owner_id)
    assert "zorbital" not in other_user_context
    assert "velociraptor" not in other_user_context

    # An interrupted Live transcript remains conversation history, but must
    # not change vocabulary, emotions, mood events, or sensory observations.
    with server.db_connection() as before_db:
        before_counts = {
            table: before_db.execute(
                f"SELECT COUNT(*) FROM {table} WHERE user_id=?",
                ("creator",),
            ).fetchone()[0]
            for table in ("personal_vocabulary", "mood_events", "affective_history", "sensory_observations", "cognitive_traces", "cognitive_cycle_runs")
        }
        before_emotions = tuple(before_db.execute(
            "SELECT joy, fear, curiosity, frustration, sadness, energy "
            "FROM emotional_state WHERE user_id=?",
            ("creator",),
        ).fetchone())

    interrupted_socket = FakeGeminiLiveSocket(
        "interrompuword", "zorbital", turn_complete=False
    )
    interrupted_messages, _ = run_live_session(
        "creator", interrupted_socket
    )
    assert not any(item.get("type") == "turn_complete" for item in interrupted_messages)

    with server.db_connection() as reopened:
        after_counts = {
            table: reopened.execute(
                f"SELECT COUNT(*) FROM {table} WHERE user_id=?",
                ("creator",),
            ).fetchone()[0]
            for table in before_counts
        }
        after_emotions = tuple(reopened.execute(
            "SELECT joy, fear, curiosity, frustration, sadness, energy "
            "FROM emotional_state WHERE user_id=?",
            ("creator",),
        ).fetchone())
        assert after_counts == before_counts
        assert after_emotions == before_emotions
        assert reopened.execute(
            "SELECT COUNT(*) FROM personal_vocabulary "
            "WHERE user_id=? AND word='interrompuword'",
            ("creator",),
        ).fetchone()[0] == 0
        assert reopened.execute(
            "SELECT COUNT(*) FROM journal "
            "WHERE user_id=? AND kind='gemini_live_interrupted'",
            ("creator",),
        ).fetchone()[0] == 1
        assert reopened.execute(
            "SELECT COUNT(*) FROM conversations "
            "WHERE user_id=? AND content LIKE '%interrompuword%'",
            ("creator",),
        ).fetchone()[0] == 1


class TurnGatedFakeClientWebSocket(FakeClientWebSocket):
    """Deliver the next user turn only after the previous turn is completed."""

    def __init__(self, payloads):
        super().__init__(payloads)
        self._turn_complete = asyncio.Event()
        self._first_payload_delivered = False

    async def send_json(self, payload):
        await super().send_json(payload)
        if payload.get("type") == "turn_complete":
            self._turn_complete.set()

    async def receive_json(self):
        if self._first_payload_delivered:
            await asyncio.wait_for(self._turn_complete.wait(), timeout=5)
        payload = await super().receive_json()
        self._first_payload_delivered = True
        return payload


class TwoTurnFakeGeminiLiveSocket(FakeGeminiLiveSocket):
    """Provider double that returns two turns in one uninterrupted Live session."""

    def __init__(self):
        super().__init__()
        self._turn_queue = asyncio.Queue()
        self._input_count = 0
        self.refresh_seen_before_second_input = False

    async def send(self, raw: str) -> None:
        payload = json.loads(raw)
        self.sent.append(payload)
        if isinstance(payload.get("clientContent"), dict):
            # The initial history is sent before the first input. The later
            # clientContent message is the in-session shared-brain delta.
            if self._input_count == 1:
                self.refresh_seen_before_second_input = True
        if isinstance(payload.get("realtimeInput"), dict):
            self._input_count += 1
            if self._input_count == 2:
                assert self.refresh_seen_before_second_input, (
                    "second user input reached Gemini before shared-brain refresh"
                )
            if self._input_count == 1:
                user_text, assistant_text = "zorbital", "oui"
            elif self._input_count == 2:
                user_text, assistant_text = "zorbital", "zorbital"
            else:
                raise AssertionError("unexpected third input in two-turn test")
            content = {
                "inputTranscription": {"text": user_text},
                "outputTranscription": {"text": assistant_text},
                "modelTurn": {"parts": [{"text": assistant_text}]},
                "turnComplete": True,
            }
            await self._turn_queue.put(json.dumps({"serverContent": content}))
            if self._input_count == 2:
                await self._turn_queue.put(None)

    async def __anext__(self) -> str:
        item = await asyncio.wait_for(self._turn_queue.get(), timeout=5)
        if item is None:
            raise StopAsyncIteration
        return item


def test_live_refreshes_shared_brain_between_turns_without_reconnecting(
    monkeypatch, tmp_path
):
    """A word learned on turn one is sent to the same provider session before turn two."""
    import server

    database_path = tmp_path / "live-in-session-refresh.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = TwoTurnFakeGeminiLiveSocket()

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)

    fake_client = TurnGatedFakeClientWebSocket([
        {"action": "audio_chunk", "pcm_data": "AQI="},
        {"action": "audio_chunk", "pcm_data": "BAU="},
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    assert fake_client.accepted
    assert not fake_client.closed
    assert provider._input_count == 2
    assert provider.refresh_seen_before_second_input
    assert any(
        item.get("type") == "turn_complete" for item in fake_client.sent
    )
    refresh_messages = [
        payload for payload in provider.sent
        if isinstance(payload.get("clientContent"), dict)
        and payload.get("clientContent", {}).get("turns")
    ]
    # Initial context plus at least one incremental brain update in-session.
    assert len(refresh_messages) >= 2
    incremental_text = json.dumps(refresh_messages[1], ensure_ascii=False)
    assert "zorbital" in incremental_text

    with server.db_connection() as db:
        words = {
            row["word"] for row in db.execute(
                "SELECT word FROM personal_vocabulary WHERE user_id=?",
                ("creator",),
            ).fetchall()
        }
    assert "zorbital" in words


def test_live_camera_frame_reaches_provider_and_receipt_enters_shared_brain(
    monkeypatch, tmp_path
):
    """A Live frame is relayed and its technical receipt is shared without claiming understanding."""
    import server

    database_path = tmp_path / "live-camera-forwarding.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Que vois-tu ?", assistant_text="Je peux décrire ce que la caméra me transmet."
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)

    image_data = "aGVsbG8tdmlzaW9uLWZyYW1l"
    fake_client = FakeClientWebSocket([
        {
            "action": "video_frame",
            "data": image_data,
            "mime_type": "image/jpeg",
        }
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    assert fake_client.accepted
    relayed_frames = [
        payload["realtimeInput"]["video"]
        for payload in provider.sent
        if isinstance(payload.get("realtimeInput"), dict)
        and isinstance(payload["realtimeInput"].get("video"), dict)
    ]
    assert relayed_frames == [{
        "data": image_data,
        "mimeType": "image/jpeg",
    }]
    assert any(item.get("type") == "turn_complete" for item in fake_client.sent)

    with server.db_connection() as db:
        rows = db.execute(
            """SELECT observation_id, content, source, confidence, metadata_json
               FROM sensory_observations
               WHERE user_id=? AND source='live_camera_frame_received_by_server'""",
            ("creator",),
        ).fetchall()
        assert len(rows) == 1
        receipt = dict(rows[0])
        metadata = json.loads(receipt["metadata_json"])
        assert receipt["confidence"] == 0.0
        assert "ne confirme ni sa transmission au modèle" in receipt["content"]
        assert "ne décrit pas le contenu de l'image" in receipt["content"]
        assert metadata["mime_type"] == "image/jpeg"
        assert metadata["image_bytes_persisted"] is False
        assert metadata["semantic_analysis_performed"] is False
        assert metadata["session_id"]
        assert metadata["frame_sequence"] == 1

        visual_rows = db.execute(
            """SELECT content, source, confidence, metadata_json
               FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_visual_analysis'""",
            ("creator",),
        ).fetchall()
        assert len(visual_rows) == 1
        visual = dict(visual_rows[0])
        visual_metadata = json.loads(visual["metadata_json"])
        assert visual["content"] == "Je peux décrire ce que la caméra me transmet."
        assert visual["confidence"] == 0.0
        assert visual_metadata["model"] == server.GEMINI_LIVE_MODEL
        assert visual_metadata["session_id"]
        assert visual_metadata["frame_sequence"] == 1
        assert visual_metadata["question"] == "Que vois-tu ?"
        assert visual_metadata["semantic_analysis_performed"] is True
        assert visual_metadata["semantic_understanding_confirmed"] is False
        assert visual_metadata["human_review_required"] is True
        assert visual_metadata["image_bytes_persisted"] is False
        assert visual_metadata["is_learned_fact"] is False

    # The post-turn shared-brain refresh contains the persisted receipt, not
    # image bytes or a fabricated visual description.
    refresh_payloads = [
        payload for payload in provider.sent
        if isinstance(payload.get("clientContent"), dict)
        and payload.get("clientContent", {}).get("turns")
    ]
    assert len(refresh_payloads) >= 2
    refreshed_context = json.dumps(refresh_payloads[-1], ensure_ascii=False)
    assert "OBSERVATIONS SENSORIELLES" in refreshed_context
    assert "live_camera_frame_received_by_server" in refreshed_context
    assert "gemini_live_visual_analysis" in refreshed_context
    assert "Je peux décrire ce que la caméra me transmet." in refreshed_context
    assert image_data not in refreshed_context
    assert "semantic_analysis_performed" in refreshed_context
    assert "human_review_required" in refreshed_context


def test_live_camera_frame_is_not_saved_as_analysis_for_nonvisual_question(
    monkeypatch, tmp_path
):
    """A camera frame alone does not turn an ordinary Live reply into vision knowledge."""
    import server

    database_path = tmp_path / "live-camera-nonvisual-question.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Bonjour Chappie.",
        assistant_text="Bonjour, je suis là.",
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    fake_client = FakeClientWebSocket([
        {
            "action": "video_frame",
            "data": "aGVsbG8tdmlzaW9uLWZyYW1l",
            "mime_type": "image/jpeg",
        }
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    with server.db_connection() as db:
        rows = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_visual_analysis'""",
            ("creator",),
        ).fetchone()
        assert rows[0] == 0
        receipts = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='live_camera_frame_received_by_server'""",
            ("creator",),
        ).fetchone()
        assert receipts[0] == 1



def test_interrupted_live_visual_turn_does_not_persist_model_description(
    monkeypatch, tmp_path
):
    """A partial visual answer must not become a confirmed sensory observation."""
    import server

    database_path = tmp_path / "live-visual-interrupted.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Que vois-tu ?",
        assistant_text="Je vois peut-être un oiseau",
        turn_complete=False,
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    fake_client = FakeClientWebSocket([{
        "action": "video_frame",
        "data": "aGVsbG8tdmlzaW9uLWZyYW1l",
        "mime_type": "image/jpeg",
    }])
    ticket = server.live_ws_tickets.issue("creator")
    messages = asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    assert not any(item.get("type") == "turn_complete" for item in fake_client.sent)
    with server.db_connection() as db:
        confirmed_visuals = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_visual_analysis'""",
            ("creator",),
        ).fetchone()[0]
        camera_receipts = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='live_camera_frame_received_by_server'""",
            ("creator",),
        ).fetchone()[0]
        assert confirmed_visuals == 0
        assert camera_receipts == 1
        assert db.execute(
            """SELECT COUNT(*) FROM personal_vocabulary
               WHERE user_id=?""",
            ("creator",),
        ).fetchone()[0] == 0
        assert db.execute(
            """SELECT COUNT(*) FROM conversations
               WHERE user_id=? AND role='user' AND content='Que vois-tu ?'""",
            ("creator",),
        ).fetchone()[0] == 1
        assert db.execute(
            """SELECT COUNT(*) FROM conversations
               WHERE user_id=? AND role='assistant'
                 AND content='Je vois peut-être un oiseau'""",
            ("creator",),
        ).fetchone()[0] == 0
        assert db.execute(
            """SELECT COUNT(*) FROM autobiographical_events
               WHERE user_id=? AND actor='assistant'
                 AND content='Je vois peut-être un oiseau'""",
            ("creator",),
        ).fetchone()[0] == 0



def test_interrupted_live_turn_persistence_is_idempotent_after_state_clear(
    monkeypatch, tmp_path
):
    """A repeated cleanup call must not write the same buffered partial turn twice."""
    import server

    database_path = tmp_path / "interrupted-idempotency.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    server.init_db()

    state = {
        "user": "transcription partielle",
        "assistant": "réponse inachevée",
        "audio": [{"data": "ignored"}],
        "audio_chars": 7,
    }

    assert server.persist_interrupted_live_turn("creator", state) is True
    assert server.persist_interrupted_live_turn("creator", state) is False
    assert state == {
        "user": "",
        "assistant": "",
        "audio": [],
        "audio_chars": 0,
    }

    with server.db_connection() as db:
        rows = db.execute(
            "SELECT role, content FROM conversations "
            "WHERE user_id=? ORDER BY id",
            ("creator",),
        ).fetchall()
        assert [(row["role"], row["content"]) for row in rows] == [
            ("user", "transcription partielle")
        ]
        assert db.execute(
            "SELECT COUNT(*) FROM journal "
            "WHERE user_id=? AND kind='gemini_live_interrupted'",
            ("creator",),
        ).fetchone()[0] == 1


def test_interrupted_live_turn_keeps_buffer_for_retry_when_storage_fails(
    monkeypatch
):
    """A failed durable write must not erase the only in-memory transcript copy."""
    import server

    state = {
        "user": "à conserver",
        "assistant": "ne pas conserver",
        "audio": [{"data": "buffer"}],
        "audio_chars": 6,
    }

    def fail_save(*args, **kwargs):
        raise RuntimeError("simulated storage failure")

    monkeypatch.setattr(server, "save_conversation_turn", fail_save)
    with pytest.raises(RuntimeError, match="simulated storage failure"):
        server.persist_interrupted_live_turn("creator", state)

    assert state == {
        "user": "à conserver",
        "assistant": "ne pas conserver",
        "audio": [{"data": "buffer"}],
        "audio_chars": 6,
    }


def test_empty_interrupted_live_turn_discards_assistant_and_audio_only():
    """An assistant-only partial response is never promoted to conversation memory."""
    import server

    state = {
        "user": "   ",
        "assistant": "réponse tronquée",
        "audio": [{"data": "buffer"}],
        "audio_chars": 6,
    }

    assert server.persist_interrupted_live_turn("creator", state) is False
    assert state == {
        "user": "",
        "assistant": "",
        "audio": [],
        "audio_chars": 0,
    }


class SensoryMemoryToolFakeGeminiSocket:
    """Fake Live provider that asks the server to retrieve an old visual observation."""
    def __init__(self, query: str):
        self.query = query
        self.sent: list[dict] = []
        self._audio_ready = asyncio.Event()
        self._tool_response_ready = asyncio.Event()
        self._step = 0

    async def send(self, raw: str) -> None:
        payload = json.loads(raw)
        self.sent.append(payload)
        if isinstance(payload.get("realtimeInput"), dict):
            self._audio_ready.set()
        if isinstance(payload.get("toolResponse"), dict):
            self._tool_response_ready.set()

    async def recv(self) -> str:
        return json.dumps({"setupComplete": {}})

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        if self._step == 0:
            await asyncio.wait_for(self._audio_ready.wait(), timeout=5)
            self._step = 1
            return json.dumps({
                "toolCall": {
                    "functionCalls": [{
                        "id": "sensory-search-1",
                        "name": "search_sensory_observations",
                        "args": {"query": self.query},
                    }]
                }
            })
        if self._step == 1:
            await asyncio.wait_for(self._tool_response_ready.wait(), timeout=5)
            self._step = 2
            return json.dumps({
                "serverContent": {
                    "inputTranscription": {"text": "Te souviens-tu de ce que tu as vu ?"},
                    "outputTranscription": {"text": "bonjour"},
                    "modelTurn": {"parts": [{"text": "bonjour"}]},
                    "turnComplete": True,
                }
            })
        raise StopAsyncIteration


def test_live_audio_can_search_older_shared_sensory_observations_via_read_only_tool(
    monkeypatch, tmp_path
):
    """Live tool calls retrieve old visual observations without interrupting model output."""
    import server

    database_path = tmp_path / "live-sensory-tool.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    query = "cristal nebulaire"
    unique_memory = "souvenir du cristal nebulaire bleu"
    with server.db_connection() as db:
        for index in range(12):
            observation = server.record_observation(
                db, "creator", "vision",
                unique_memory if index == 0 else f"observation visuelle ordinaire numero {index}",
                "test_visual_memory", confidence=0.7,
                metadata={"test_fixture": True},
            )
            db.execute(
                "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
                (f"2025-01-{index + 1:02d}T00:00:00+00:00", observation["observation_id"]),
            )
        # A Live model description is searchable, but remains explicitly unverified.
        from learning.live_visual_observation import build_live_visual_analysis_observation
        unverified_visual = build_live_visual_analysis_observation(
            "Le cristal nebulaire bleu semble posé sur une table.",
            "gemini-live-test",
            "Que vois-tu ?",
            "live-sensory-search-session",
            3,
        )
        assert unverified_visual is not None
        server.record_observation(
            db, "creator", unverified_visual["modality"],
            unverified_visual["content"], unverified_visual["source"],
            confidence=unverified_visual["confidence"],
            metadata=unverified_visual["metadata"],
        )
        server.record_observation(
            db, "another-user", "vision",
            "souvenir du cristal nebulaire secret autre utilisateur",
            "test_visual_memory", confidence=0.9,
        )
        db.commit()
        initial = server.get_shared_brain_snapshot(db, "creator", limit=8)
        assert unique_memory not in json.dumps(initial, ensure_ascii=False)

    provider = SensoryMemoryToolFakeGeminiSocket(query)

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    fake_client = FakeClientWebSocket([
        {"action": "audio_chunk", "pcm_data": "AQI="},
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    setup = next(payload["setup"] for payload in provider.sent if "setup" in payload)
    declared_tools = setup.get("tools", [])
    declarations = [
        declaration
        for group in declared_tools
        for declaration in group.get("functionDeclarations", [])
    ]
    assert any(item.get("name") == "search_sensory_observations" for item in declarations)

    tool_responses = [
        payload["toolResponse"]["functionResponses"][0]["response"]
        for payload in provider.sent
        if isinstance(payload.get("toolResponse"), dict)
    ]
    assert len(tool_responses) == 1
    result = tool_responses[0]
    assert result["read_only"] is True
    assert result["user_scoped"] is True
    assert result["observations_are_not_confirmed_facts"] is True
    assert len(result["observations"]) <= 10
    encoded = json.dumps(result, ensure_ascii=False)
    assert unique_memory in encoded
    assert "secret autre utilisateur" not in encoded
    visual_results = [
        item for item in result["observations"]
        if item.get("source") == "gemini_live_visual_analysis"
    ]
    assert len(visual_results) == 1
    visual_metadata = visual_results[0].get("metadata", {})
    assert visual_metadata.get("session_id") == "live-sensory-search-session"
    assert visual_metadata.get("frame_sequence") == 3
    assert visual_metadata.get("semantic_understanding_confirmed") is False
    assert visual_metadata.get("human_review_required") is True
    assert visual_metadata.get("is_learned_fact") is False
    assert result["model_generated_descriptions_require_review"] is True
    assert any(item.get("type") == "turn_complete" for item in fake_client.sent)


def test_shared_brain_reloads_persisted_sensory_memory_in_a_fresh_process(
    monkeypatch, tmp_path
):
    """A new OS process must rebuild the same user-scoped brain from durable SQLite."""
    import server

    database_path = tmp_path / "fresh-process-shared-brain.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()

    expected_memory = "souvenir durable processus neuf cristal bleu"
    with server.db_connection() as db:
        server.record_observation(
            db,
            "creator",
            "vision",
            expected_memory,
            "process_restart_acceptance_test",
            confidence=0.0,
            metadata={"test_fixture": True},
        )
        server.record_observation(
            db,
            "another-user",
            "vision",
            "secret isolé autre utilisateur",
            "process_restart_acceptance_test",
            confidence=0.0,
            metadata={"test_fixture": True},
        )
        # A model-generated Live visual analysis must survive process restart
        # with its provenance and review gate intact; it is never a learned fact.
        from learning.live_visual_observation import build_live_visual_analysis_observation
        visual_analysis = build_live_visual_analysis_observation(
            "Une forme bleue est visible.",
            "gemini-live-test",
            "Que vois-tu ?",
            "live-session-restart-1",
            7,
        )
        assert visual_analysis is not None
        server.record_observation(
            db,
            "creator",
            visual_analysis["modality"],
            visual_analysis["content"],
            visual_analysis["source"],
            confidence=visual_analysis["confidence"],
            metadata=visual_analysis["metadata"],
        )
        other_visual_analysis = build_live_visual_analysis_observation(
            "Analyse visuelle privée.",
            "gemini-live-test",
            "Que vois-tu ?",
            "private-live-session",
            8,
        )
        assert other_visual_analysis is not None
        server.record_observation(
            db,
            "another-user",
            other_visual_analysis["modality"],
            other_visual_analysis["content"],
            other_visual_analysis["source"],
            confidence=other_visual_analysis["confidence"],
            metadata=other_visual_analysis["metadata"],
        )
        # Vocabulary is a second persisted cognitive domain, not just sensory history.
        from learning.language import record_heard_word
        record_heard_word(
            db, "creator", "zorbital", evidence="restart acceptance fixture"
        )
        record_heard_word(
            db, "another-user", "secretword", evidence="isolated restart fixture"
        )
        # Explicit preferences and simulated affective snapshots are separate
        # persisted domains; neither may leak across user scopes.
        from cognition.development import (
            record_affective_snapshot,
            record_preference,
        )
        record_preference(
            db, "creator", "communication", "réponses concises",
            "Déclaration explicite dans la fixture de reprise",
            basis="explicit_statement",
        )
        record_preference(
            db, "another-user", "private", "préférence secrète",
            "Fixture isolée", basis="explicit_statement",
        )
        record_affective_snapshot(
            db, "creator", {"curiosity": 72, "joy": 35},
            source="restart_test", event_label="fixture affective",
        )
        record_affective_snapshot(
            db, "another-user", {"fear": 91},
            source="restart_test", event_label="affect privé",
        )
        # Decision journal is a third cognitive domain that must survive restart.
        from cognition.development import record_decision
        record_decision(
            db,
            "creator",
            "Quel objet examiner ensuite ?",
            ["cristal", "boussole"],
            chosen_option="cristal",
            reasons="Fixture de reprise inter-processus",
            evidence=["restart acceptance fixture"],
            confidence=0.8,
        )
        record_decision(
            db,
            "another-user",
            "Choix privé",
            ["secret", "public"],
            chosen_option="secret",
        )
        # Causal observations and hypotheses are distinct persisted domains.
        # They remain hypotheses after restart; persistence must not promote them.
        from learning.causal_learning import (
            propose_hypothesis,
            record_observation as record_causal_observation,
        )
        causal_observation = record_causal_observation(
            db,
            "creator",
            "La surface est humide",
            "Le papier se déforme",
            context="Expérience contrôlée en simulation",
            source_type="observed",
            evidence="restart causal fixture",
            confidence=0.65,
        )
        propose_hypothesis(
            db,
            "creator",
            causal_observation["id"],
            "L'humidité peut déformer le papier",
            "Le papier devrait se courber davantage",
            confidence=0.4,
        )
        other_observation = record_causal_observation(
            db,
            "another-user",
            "Événement privé",
            "Résultat privé",
            evidence="isolated causal fixture",
        )
        propose_hypothesis(
            db,
            "another-user",
            other_observation["id"],
            "Hypothèse privée",
            "Effet privé",
        )
        db.commit()

    # Autobiographical episodes are indexed from persisted conversation sources.
    server.save_conversation_turn(
        "creator",
        "J'ai observé un cristal bleu dans le jardin.",
        "Tu as observé un cristal bleu dans le jardin.",
        source="conversation",
    )
    # The deployed application is intentionally single-owner: a second
    # identity must be rejected before any autobiographical source is written.
    with pytest.raises(server.HTTPException) as rejected_private_turn:
        server.save_conversation_turn(
            "another-user",
            "Souvenir strictement privé.",
            "Réponse privée.",
            source="conversation",
        )
    assert rejected_private_turn.value.status_code == 403

    backend_dir = Path(__file__).resolve().parents[1]
    child_env = os.environ.copy()
    child_env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    child_env["CHAPPIE_SQLITE_PATH"] = str(database_path)
    child_env["CHAPPIE_DATA_DIR"] = str(tmp_path)
    child_env.pop("TURSO_DATABASE_URL", None)
    child_env.pop("TURSO_AUTH_TOKEN", None)
    child_env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(backend_dir), child_env.get("PYTHONPATH", "")]
    )
    child_script = (
        "import json; import server; "
        "server.init_db(); "
        "db_context = server.db_connection(); "
        "db = db_context.__enter__(); "
        "snapshot = server.get_shared_brain_snapshot(db, 'creator'); "
        "print('SNAPSHOT_JSON=' + json.dumps(snapshot, ensure_ascii=False)); "
        "db_context.__exit__(None, None, None)"
    )
    result = subprocess.run(
        [sys.executable, "-c", child_script],
        cwd=backend_dir,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )

    snapshot_line = next(
        (
            line[len("SNAPSHOT_JSON="):]
            for line in result.stdout.splitlines()
            if line.startswith("SNAPSHOT_JSON=")
        ),
        None,
    )
    assert snapshot_line is not None, result.stdout + result.stderr
    child_snapshot = json.loads(snapshot_line)
    sensory_text = json.dumps(
        child_snapshot.get("sensory_observations", []),
        ensure_ascii=False,
    )
    assert expected_memory in sensory_text
    assert "secret isolé autre utilisateur" not in sensory_text
    live_visual_rows = [
        row for row in child_snapshot.get("sensory_observations", [])
        if row.get("source") == "gemini_live_visual_analysis"
    ]
    assert len(live_visual_rows) == 1
    persisted_visual = live_visual_rows[0]
    assert persisted_visual.get("content") == "Une forme bleue est visible."
    visual_metadata = persisted_visual.get("metadata", {})
    assert visual_metadata.get("session_id") == "live-session-restart-1"
    assert visual_metadata.get("frame_sequence") == 7
    assert visual_metadata.get("semantic_understanding_confirmed") is False
    assert visual_metadata.get("human_review_required") is True
    assert visual_metadata.get("is_learned_fact") is False
    assert "Analyse visuelle privée." not in sensory_text
    vocabulary_words = {
        row["word"] for row in child_snapshot.get("vocabulary", [])
    }
    assert "zorbital" in vocabulary_words
    assert "secretword" not in vocabulary_words
    decisions = child_snapshot.get("decision_journal", [])
    assert any(
        row.get("question") == "Quel objet examiner ensuite ?"
        and row.get("chosen_option") == "cristal"
        for row in decisions
    )
    assert all(row.get("question") != "Choix privé" for row in decisions)
    preferences = child_snapshot.get("preference_evidence", [])
    assert any(
        row.get("preference") == "réponses concises"
        and row.get("basis") == "explicit_statement"
        for row in preferences
    )
    assert all(row.get("preference") != "préférence secrète" for row in preferences)
    affective_history = child_snapshot.get("affective_history", [])
    assert any(
        row.get("event_label") == "fixture affective"
        and row.get("state", {}).get("curiosity") == 72.0
        for row in affective_history
    )
    assert all(row.get("event_label") != "affect privé" for row in affective_history)
    causal_observations = child_snapshot.get("causal_observations", [])
    causal_hypotheses = child_snapshot.get("causal_hypotheses", [])
    assert any(
        row.get("event") == "La surface est humide"
        and row.get("outcome") == "Le papier se déforme"
        for row in causal_observations
    )
    assert any(
        row.get("statement") == "L'humidité peut déformer le papier"
        and row.get("status") == "proposed"
        for row in causal_hypotheses
    )
    assert all(
        row.get("event") != "Événement privé"
        for row in causal_observations
    )
    assert all(
        row.get("statement") != "Hypothèse privée"
        for row in causal_hypotheses
    )
    autobiographical_events = child_snapshot.get("autobiographical_events", [])
    assert any(
        row.get("content") == "J'ai observé un cristal bleu dans le jardin."
        and row.get("actor") == "user"
        for row in autobiographical_events
    )
    assert all(
        row.get("content") != "Souvenir strictement privé."
        for row in autobiographical_events
    )


def test_live_camera_stale_frame_is_not_persisted_as_semantic_analysis(
    monkeypatch, tmp_path
):
    """A received but stale frame remains a receipt, never a visual analysis."""
    import server

    database_path = tmp_path / "live-camera-stale-frame.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Que vois-tu ?",
        assistant_text="Je distingue une forme dans l'image.",
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    actual_freshness_check = server.live_visual_frame_is_fresh
    monkeypatch.setattr(
        server,
        "live_visual_frame_is_fresh",
        lambda now, last_frame_at: actual_freshness_check(
            last_frame_at + 16.0, last_frame_at
        ),
    )

    fake_client = FakeClientWebSocket([{
        "action": "video_frame",
        "data": "aGVsbG8tdmlzaW9uLWZyYW1l",
        "mime_type": "image/jpeg",
    }])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    assert any(item.get("type") == "turn_complete" for item in fake_client.sent)
    with server.db_connection() as db:
        receipt_count = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='live_camera_frame_received_by_server'""",
            ("creator",),
        ).fetchone()[0]
        analysis_count = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_visual_analysis'""",
            ("creator",),
        ).fetchone()[0]

    assert receipt_count == 1
    assert analysis_count == 0


def test_live_visual_analysis_persistence_failure_fails_closed(
    monkeypatch, tmp_path
):
    """A failed visual-analysis write must not release an uncommitted Live reply."""
    import server

    database_path = tmp_path / "live-visual-persistence-failure.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Que vois-tu ?",
        assistant_text="Je distingue une forme dans l'image.",
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    original_record_observation = server.record_observation

    def fail_visual_analysis(db, user_id, modality, content, source, **kwargs):
        if source == "gemini_live_visual_analysis":
            raise RuntimeError("simulated visual-analysis persistence failure")
        return original_record_observation(
            db, user_id, modality, content, source, **kwargs
        )

    monkeypatch.setattr(server, "record_observation", fail_visual_analysis)
    fake_client = FakeClientWebSocket([{
        "action": "video_frame",
        "data": "aGVsbG8tdmlzaW9uLWZyYW1l",
        "mime_type": "image/jpeg",
    }])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    assert any(item.get("type") == "error" for item in fake_client.sent)
    assert not any(item.get("type") == "turn_complete" for item in fake_client.sent)
    assert not any(
        item.get("type") == "text"
        and item.get("text") == "Je distingue une forme dans l'image."
        for item in fake_client.sent
    )
    with server.db_connection() as db:
        receipt_count = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='live_camera_frame_received_by_server'""",
            ("creator",),
        ).fetchone()[0]
        analysis_count = db.execute(
            """SELECT COUNT(*) FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_visual_analysis'""",
            ("creator",),
        ).fetchone()[0]

    assert receipt_count == 1
    assert analysis_count == 0


def test_live_endpoint_rebuilds_shared_brain_context_after_process_restart(tmp_path):
    """The real Live WebSocket sends durable Chat learning to a new provider session after restart."""
    database = tmp_path / "live-context-restart.sqlite3"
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
        "Mot confirmé avant le redémarrage du processus.",
    )
    db.commit()
'''
    backend_dir = str(Path(__file__).resolve().parents[1])
    env = os.environ.copy()
    env["PYTHONPATH"] = backend_dir + os.pathsep + env.get("PYTHONPATH", "")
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
            "inputTranscription": {"text": "zorbital"},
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
history = []
for payload in provider.sent:
    content = payload.get("clientContent")
    if isinstance(content, dict):
        for turn in content.get("turns", []):
            for part in turn.get("parts", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    history.append(part["text"])
context = "\n".join(history)
assert "zorbital" in context, context
assert "ESPACE COGNITIF COMMUN" in context, context
print(json.dumps({
    "live_websocket": "executed",
    "restarted_process": True,
    "persisted_word_reached_provider": "zorbital" in context,
    "shared_brain_context": "ESPACE COGNITIF COMMUN" in context,
}))
'''
    second = subprocess.run(
        [sys.executable, "-c", reader, str(database)],
        cwd=backend_dir, env=env, capture_output=True, text=True,
        check=False, timeout=30,
    )
    assert second.returncode == 0, second.stdout + second.stderr
    assert '"persisted_word_reached_provider": true' in second.stdout
    assert '"shared_brain_context": true' in second.stdout



def test_autobiographical_recall_rejects_events_when_source_message_changes():
    """An indexed episode is not recalled after its durable source is altered."""
    from memory.autobiographical import (
        autobiographical_statistics,
        init_autobiographical_tables,
        list_autobiographical_events,
        search_autobiographical_events,
        sync_autobiographical_events,
    )

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(
        """
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        INSERT INTO conversations (id, user_id, role, content, created_at)
        VALUES (1, 'creator', 'user', 'J’ai vu un cristal bleu.', '2026-11-30T10:00:00+00:00')
        """
    )
    init_autobiographical_tables(db)
    result = sync_autobiographical_events(db, "creator")
    assert result["inserted"] == 1
    assert len(list_autobiographical_events(db, "creator")) == 1
    assert len(search_autobiographical_events(db, "creator", "cristal bleu")) == 1

    # Simulate a source correction/deletion mismatch without touching the
    # autobiographical index. Stale copies must never be presented as memory.
    db.execute(
        "UPDATE conversations SET content=? WHERE id=1",
        ("Le souvenir source a été corrigé.",),
    )
    db.commit()

    assert list_autobiographical_events(db, "creator") == []
    assert search_autobiographical_events(db, "creator", "cristal bleu") == []
    assert autobiographical_statistics(db, "creator")["total_events"] == 0
    db.close()



def test_live_confirmed_audio_transcript_persists_its_session_provenance(
    monkeypatch, tmp_path
):
    """The actual Live route stamps confirmed audio with its current session ID."""
    import server

    database_path = tmp_path / "live-audio-session-provenance.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.delenv("CHAPPIE_COGNITIVE_CYCLE_STORAGE", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="J'entends une clochette.",
        assistant_text="J'ai entendu une clochette.",
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    fake_client = FakeClientWebSocket([
        {"action": "audio_chunk", "pcm_data": "AQI="}
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(fake_client, ticket=ticket))

    with server.db_connection() as db:
        row = db.execute(
            """SELECT metadata_json FROM sensory_observations
               WHERE user_id=? AND source='gemini_live_transcription'
               ORDER BY created_at DESC LIMIT 1""",
            ("creator",),
        ).fetchone()

    assert row is not None
    metadata = json.loads(row["metadata_json"])
    assert metadata["language"] == "fr"
    assert isinstance(metadata["session_id"], str)
    assert metadata["session_id"].strip()
    assert len(metadata["session_id"]) <= 128


@pytest.mark.parametrize(
    ("confidence", "guard_expected"),
    [(0.2, True), (0.9, False), (None, False)],
)
def test_chat_applies_memory_confidence_guard_before_generation(
    monkeypatch, tmp_path, confidence, guard_expected
):
    """Low-confidence memories shape the actual Chat prompt; missing confidence does not."""
    import server

    database_path = tmp_path / "chat-memory-confidence-guard.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    monkeypatch.setattr(
        server,
        "retrieve_memories",
        lambda user_id, query="", limit=10: [
            {"content": "Souvenir synthétique de test", "confidence": confidence}
        ],
    )
    captured_contents = []

    async def fake_chat_provider(contents, user_id, query=""):
        captured_contents.extend(contents)
        return {"parts": [{"text": "bonjour"}]}

    monkeypatch.setattr(server, "call_gemini", fake_chat_provider)

    result = asyncio.run(server.run_brain("creator", "bonjour"))
    assert result["reply"] == "bonjour"

    prompt_text = "\\n".join(
        part["text"]
        for message in captured_contents
        if isinstance(message, dict)
        for part in message.get("parts", [])
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    )
    guard_present = "GARDE MÉTACOGNITIVE — FIABILITÉ DES SOUVENIRS" in prompt_text
    assert guard_present is guard_expected
    if guard_expected:
        assert "confiance mesurée insuffisante" in prompt_text
        assert "demande une précision" in prompt_text


@pytest.mark.parametrize(
    ("confidence", "doubt_expected"),
    [(0.2, True), (0.9, False), (None, False)],
)
def test_shared_memory_search_exposes_reliability_to_live_tool_calls(
    monkeypatch, confidence, doubt_expected
):
    """Gemini Live receives the same confidence policy when it searches memories."""
    import server

    monkeypatch.setattr(
        server,
        "retrieve_memories",
        lambda user_id, query="", limit=10: [
            {"content": "Souvenir synthétique", "confidence": confidence}
        ],
    )
    result = server.execute_tool(
        "search_memories", {"query": "souvenir"}, "creator"
    )

    assert result["user_scoped"] is True
    assert result["read_only"] is True
    assert result["memory_reliability"]["requires_doubt"] is doubt_expected
    if confidence is None:
        assert result["memory_reliability"]["confidence_available"] is False
    else:
        assert result["memory_reliability"]["confidence_available"] is True
    if doubt_expected:
        assert "Confiance mesurée insuffisante" in result["memory_reliability"]["guidance"]


@pytest.mark.parametrize(
    ("confidences", "doubt_expected"),
    [
        ([0.2, 0.99, 0.98, 0.97, 0.96, 0.95], True),
        ([0.64, 0.99, 0.99], True),
        ([0.65, 0.99], False),
        ([0.8, 0.95, 1.0], False),
        ([0.2, None, "invalid"], True),
    ],
)
def test_one_weak_memory_cannot_be_masked_by_high_confidence_results(
    confidences, doubt_expected
):
    """The least reliable retrieved memory controls the conservative guard."""
    from cognition.reasoning import evaluate_memory_relevance_doubt

    memories = [{"content": f"Souvenir {index}", "confidence": value}
                for index, value in enumerate(confidences)]
    result = evaluate_memory_relevance_doubt(memories)

    assert result is not None
    assert result["requires_doubt"] is doubt_expected
    if doubt_expected:
        assert result["minimum_confidence"] == min(
            value for value in confidences
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        )
        valid = [
            value for value in confidences
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        ]
        assert result["confidence"] == round(sum(valid) / len(valid), 4)


def test_memory_relevance_doubt_ignores_only_unmeasured_confidence():
    """Invalid or absent confidence stays unknown rather than being defaulted."""
    from cognition.reasoning import evaluate_memory_relevance_doubt

    assert evaluate_memory_relevance_doubt([
        {"content": "Sans mesure"},
        {"content": "Mesure invalide", "confidence": "0.1"},
        {"content": "Valeur booléenne", "confidence": True},
    ]) is None


def test_live_remote_adapter_reuses_sessions_and_releases_only_validated_audio(
    monkeypatch, tmp_path, caplog
):
    """Run two real endpoint turns on the production adapter with local data."""
    import logging
    import server
    from storage.libsql_adapter import LibSQLConnectionAdapter

    path = tmp_path / "live-turns.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION",
                "CHAPPIE_COGNITIVE_CYCLE_STORAGE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "fake")
    server.init_db()
    opened = []

    def open_local_adapter(settings):
        assert settings.backend == "turso"
        db = sqlite3.connect(path)
        db.execute("PRAGMA foreign_keys=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        opened.append(db)
        return LibSQLConnectionAdapter(db)

    class AudioProvider(TwoTurnFakeGeminiLiveSocket):
        async def __anext__(self):
            result = json.loads(await super().__anext__())
            result["serverContent"]["modelTurn"]["parts"].append(
                {"inlineData": {"data": "AQI=", "mimeType": "audio/pcm;rate=24000"}}
            )
            return json.dumps(result)

    provider = AudioProvider()

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    monkeypatch.setattr(server, "open_storage_connection", open_local_adapter)
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "turso")
    monkeypatch.setattr(server, "schedule_conversation_finalization", lambda user_id: True)
    client = TurnGatedFakeClientWebSocket([
        {"action": "audio_chunk", "pcm_data": "AQI="},
        {"action": "audio_chunk", "pcm_data": "BAU="},
    ])
    with caplog.at_level(logging.INFO, logger="chappie"):
        asyncio.run(server.websocket_endpoint(client, ticket=server.live_ws_tickets.issue("creator")))
    assert provider.refresh_seen_before_second_input
    assert [p["reason"] for p in client.sent if p["type"] == "speech_blocked"] == ["vocabulary"]
    assert sum(p["type"] == "audio_stream" for p in client.sent) == 1
    assert sum(p["type"] == "turn_complete" for p in client.sent) == 2
    assert "decision=vocabulary" in caplog.text and "decision=allowed" in caplog.text
    assert "turn_complete_to_ready_seconds=" in caplog.text
    assert not any("zorbital" in r.message for r in caplog.records if "LIVE SPEECH" in r.message)
    assert 0 < len(opened) <= 9
    with sqlite3.connect(path) as check:
        assert check.execute(
            "SELECT role, content FROM conversations WHERE user_id='creator' ORDER BY id"
        ).fetchall() == [("user", "zorbital"), ("user", "zorbital"), ("assistant", "zorbital")]
        assert check.execute(
            "SELECT COUNT(*) FROM conversation_finalization_outbox WHERE status='pending'"
        ).fetchone()[0] == 2


def test_live_audio_end_once_and_policy_close_protects_partial_turn(monkeypatch, tmp_path, caplog):
    import server
    from websockets.exceptions import ConnectionClosedError
    from websockets.frames import Close

    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "policy.sqlite")
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "fake")
    server.init_db()

    class Provider(FakeGeminiLiveSocket):
        async def __anext__(self):
            if self._yielded:
                raise ConnectionClosedError(Close(1008, "private-provider-detail"), None)
            await asyncio.wait_for(self._ready.wait(), timeout=2)
            self._yielded = True
            return json.dumps({"serverContent": {
                "inputTranscription": {"text": "bonjour"},
                "outputTranscription": {"text": "unfinished"},
            }})

    provider = Provider()

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
    client = FakeClientWebSocket([
        {"action": "audio_stream_end"},
        {"action": "audio_chunk", "pcm_data": "AQI="},
        {"action": "audio_stream_end", "data": "ignored"},
        {"action": "audio_stream_end"},
    ])
    asyncio.run(server.websocket_endpoint(client, ticket=server.live_ws_tickets.issue("creator")))
    realtime = [item["realtimeInput"] for item in provider.sent if "realtimeInput" in item]
    assert len(realtime) == 2
    assert "audio" in realtime[0] and realtime[1] == {"audioStreamEnd": True}
    assert (client.close_code, client.close_reason) == (1008, "gemini_policy")
    assert "private-provider-detail" not in caplog.text + str(client.sent)
    assert not any(p["type"] == "audio_stream" for p in client.sent)
    with server.db_connection() as db:
        rows = db.execute("SELECT role, content FROM conversations WHERE user_id='creator'").fetchall()
        assert [tuple(row) for row in rows] == [("user", "bonjour")]


def test_live_parallel_identity_matches_serial_and_waits_for_backfill(monkeypatch, tmp_path):
    import threading
    import server
    from storage.libsql_adapter import LibSQLConnectionAdapter

    path = tmp_path / "profile.sqlite"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()
    server.ensure_user_state_initialized("creator")
    with server.db_connection() as db:
        db.execute("""INSERT INTO conversations(user_id,role,content,created_at)
                      VALUES ('creator','user','zorbital','2026-01-01')""")
        db.commit()

    # Compare identical cognitive inputs, including the wall-clock context.
    monkeypatch.setattr(server, "local_now", lambda: "2026-01-01T12:00:00+01:00")
    opened_by = set()

    def local_adapter(settings):
        opened_by.add(threading.get_ident())
        return LibSQLConnectionAdapter(sqlite3.connect(path))

    with monkeypatch.context() as remote:
        remote.setattr(server, "open_storage_connection", local_adapter)
        remote.setenv("CHAPPIE_STORAGE_BACKEND", "turso")
        original = server.retrieve_acquired_knowledge

        def check_backfill(db, user_id, **kwargs):
            assert db.execute("SELECT COUNT(*) FROM autobiographical_events").fetchone()[0] == 1
            return original(db, user_id, **kwargs)

        remote.setattr(server, "retrieve_acquired_knowledge", check_backfill)
        with server.live_database_phase():
            parallel = server.get_identity_context("creator", include_shared_snapshot=True)
        assert len(opened_by) >= 2
    serial = server.get_identity_context("creator", include_shared_snapshot=True)
    assert parallel == serial
    assert "zorbital" in parallel[0]




def test_live_brain_refresh_failure_closes_session_instead_of_reusing_stale_context(
    monkeypatch, tmp_path
):
    """A failed post-turn snapshot refresh must close Live rather than reuse stale state."""
    import server

    database_path = tmp_path / "live-brain-refresh-failure.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "test-only-provider-key")
    server.init_db()

    provider = FakeGeminiLiveSocket(
        user_text="Je viens d'apprendre le mot zorbital.",
        assistant_text="Je retiens zorbital.",
    )

    @asynccontextmanager
    async def fake_connection(websocket):
        yield provider

    monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)

    original_snapshot = server.get_shared_brain_snapshot
    failed_refreshes = 0

    def fail_post_turn_refresh(db, user_id, **kwargs):
        nonlocal failed_refreshes
        if kwargs.get("query") == "Je viens d\'apprendre le mot zorbital.":
            failed_refreshes += 1
            raise RuntimeError("simulated post-turn shared-brain read failure")
        return original_snapshot(db, user_id, **kwargs)

    monkeypatch.setattr(server, "get_shared_brain_snapshot", fail_post_turn_refresh)

    client = FakeClientWebSocket([
        {"action": "audio_chunk", "pcm_data": "AQI="}
    ])
    ticket = server.live_ws_tickets.issue("creator")
    asyncio.run(server.websocket_endpoint(client, ticket=ticket))

    assert failed_refreshes == 1
    assert client.closed is True
    assert client.close_code == 1011
    assert any(
        item.get("type") == "error"
        and "cerveau partagé n'a pas pu être actualisé" in item.get("message", "").lower()
        for item in client.sent
    )


def test_live_repeated_turns_interrupt_reconnect_and_measure_only_released_audio(
    monkeypatch, tmp_path, caplog
):
    """Two independent WebSocket sessions share only the committed SQLite store."""
    import server

    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_COGNITIVE_CYCLE_STORAGE", "1")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "reconnect.sqlite")
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    monkeypatch.setattr(server, "GEMINI_API_KEY", "fake")
    server.init_db()
    caplog.set_level("INFO", logger="chappie")
    turns = 12
    pcm = "AAAAAAAAAAAAAA=="

    class Client(FakeClientWebSocket):
        def __init__(self):
            super().__init__([])
            self.frames = asyncio.Queue()

        async def send_json(self, payload):
            await super().send_json(payload)
            if payload["type"] in ("connected", "turn_complete"):
                self.frames.put_nowait({"action": "audio_chunk", "pcm_data": "AQI="})
                self.frames.put_nowait({"action": "audio_stream_end"})

        async def receive_json(self):
            return await self.frames.get()

    class Provider(FakeGeminiLiveSocket):
        def __init__(self, disconnect):
            super().__init__()
            self.disconnect = disconnect
            self.responses = asyncio.Queue()
            self.n = 0

        async def send(self, raw):
            await super().send(raw)
            if not self.sent[-1].get("realtimeInput", {}).get("audioStreamEnd"):
                return
            self.n += 1
            if self.n > turns:
                if self.disconnect:
                    self.responses.put_nowait({"inputTranscription": {"text": "inachevé"}})
                self.responses.put_nowait(None)
                return
            if self.n == 3:
                self.responses.put_nowait({
                    "modelTurn": {"parts": [{"inlineData": {"data": "AQEBAQEBAQE=",
                                                            "mimeType": "audio/pcm"}}]}
                })
                self.responses.put_nowait({"interrupted": True})
            self.responses.put_nowait({
                "inputTranscription": {"text": "zorbital"},
                "outputTranscription": {"text": "inconnu" if self.n == 5 else "zorbital"},
                "modelTurn": {"parts": [{"inlineData": {"data": pcm,
                                                        "mimeType": "audio/pcm;rate=24000"}}]},
                "turnComplete": True,
            })

        async def __anext__(self):
            content = await self.responses.get()
            if content is None:
                raise StopAsyncIteration
            return json.dumps({"serverContent": content})

    async def session(disconnect):
        provider = Provider(disconnect)

        @asynccontextmanager
        async def fake_connection(websocket):
            yield provider

        monkeypatch.setattr(server, "supervised_gemini_connection", fake_connection)
        client = Client()
        ticket = server.live_ws_tickets.issue("creator")
        await asyncio.wait_for(server.websocket_endpoint(client, ticket=ticket), timeout=30)
        await asyncio.gather(*server._conversation_finalization_tasks)
        types = [item["type"] for item in client.sent]
        assert types.count("turn_complete") == turns
        assert types.count("interrupt") == 1
        assert types.count("speech_blocked") == 1
        assert [p["audio"] for p in client.sent if p["type"] == "audio_stream"] == [pcm] * (turns - 1)
        if not disconnect:
            assert "zorbital" in provider.initial_history_text

    asyncio.run(session(True))
    asyncio.run(session(False))
    traces = [m for m in caplog.messages if m.startswith("[LIVE AUDIO PHASES]")]
    from scripts.summarize_live_timing import summarize
    summary = summarize(caplog.messages)
    assert summary["released"]["end_to_first_ws_send_ms"]["n"] == 2 * (turns - 1)
    assert summary["blocked"] == 2 and summary["invalid"] == 0
    assert len(traces) == 2 * turns
    assert sum("end_to_first_ws_send_ms=unavailable gate=False" in m for m in traces) == 2
    assert all("unavailable" not in m for m in traces if "gate=True" in m)
    assert all("zorbital" not in m and "inachevé" not in m for m in traces)
    assert server._live_elapsed_ms(0.5, 0.25) == "-250.0"
    with server.db_connection() as db:
        for query in (
            "SELECT COUNT(*) FROM cognitive_cycle_runs WHERE status='completed'",
            "SELECT COUNT(*) FROM journal WHERE kind='gemini_live'",
            "SELECT COUNT(*) FROM sensory_observations WHERE source='gemini_live_transcription'",
            "SELECT COUNT(*) FROM conversations WHERE role='user' AND content='zorbital'",
        ):
            assert db.execute(query).fetchone()[0] == 2 * turns, query
        assert db.execute("SELECT COUNT(*) FROM conversations WHERE content='inachevé'").fetchone()[0] == 1
        assert db.execute(
            "SELECT COUNT(*) FROM conversation_finalization_outbox WHERE status='pending'"
        ).fetchone()[0] == 0
