"""Loopback HTTP and WebSocket proof with an isolated, offline model double."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import asynccontextmanager, closing, contextmanager

import httpx
import pytest
import websockets

# A synthetic 1x1 PNG. Only the receipt and unverified analysis may persist.
FRAME = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
         "+A8AAQUBAScY42YAAAAASUVORK5CYII=")
QUESTION = "Que vois-tu devant toi velociraptor ?"


def serve(fd):
    import uvicorn
    from test_chat_live_shared_learning_e2e import FakeGeminiLiveSocket

    def reject_outbound(*args, **kwargs):
        raise AssertionError("External connections disabled")

    socket.socket.connect = reject_outbound
    import server

    async def chat(contents, user_id, query=""):
        return {"parts": [{"text": "zorbital"}]}

    class Voice(FakeGeminiLiveSocket):
        async def send(self, raw):
            message = json.loads(raw)
            if "video" in message.get("realtimeInput", {}):
                self.sent.append(message)
                return  # A frame alone cannot complete a speech turn.
            await super().send(raw)

        async def __anext__(self):
            result = json.loads(await super().__anext__())
            inputs = [p["realtimeInput"] for p in self.sent if "realtimeInput" in p]
            if os.environ["EXPECT_FRAME"] == "1":
                assert any(item.get("video", {}).get("data") == FRAME for item in inputs)
            else:
                assert not any("video" in item for item in inputs)
            assert any(item.get("audio", {}).get("data") == "AQI=" for item in inputs)
            assert "zorbital" in self.initial_history_text
            result["serverContent"]["modelTurn"]["parts"].append({
                "inlineData": {"data": "AQI=", "mimeType": "audio/pcm;rate=24000"},
            })
            return json.dumps(result)

    @asynccontextmanager
    async def provider(_ws):
        yield Voice(QUESTION, "zorbital")

    server.call_gemini = chat
    server.supervised_gemini_connection = provider
    uvicorn.run(server.app, fd=fd, access_log=False, log_level="error")


@contextmanager
def isolated_server(path, camera):
    token = secrets.token_urlsafe(36)
    env = {
        "EXPECT_FRAME": "1" if camera else "0",
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "CHAPPIE_API_TOKEN": token,
        "CHAPPIE_STORAGE_BACKEND": "sqlite",
        "CHAPPIE_COGNITIVE_CYCLE_STORAGE": "1",
        "CHAPPIE_OWNER_ID": "creator",
        "CHAPPIE_DATA_DIR": str(path.parent),
        "CHAPPIE_SQLITE_PATH": str(path),
        "CHAPPIE_ALLOW_TURSO_MIGRATION": "0",
        "PYTHON_DOTENV_DISABLED": "1",
        "GEMINI_API_KEY": "synthetic",
    }
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, __file__, str(sock.fileno())],
            env=env, pass_fds=(sock.fileno(),), cwd=path.parent,
        )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers={"Authorization": "Bearer " + token},
            timeout=15, trust_env=False,
        ) as client:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                assert process.poll() is None, "Server exited at startup"
                try:
                    if client.get("/ready").is_success:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Isolated server did not start")
            yield client, port
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


async def live_turn(port, ticket, camera):
    options = {"proxy": None} if int(websockets.__version__.split(".")[0]) >= 15 else {}
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws?ticket={ticket}", **options) as ws:
        audio = 0
        while True:
            event = json.loads(await ws.recv())
            if event["type"] == "connected":
                if camera:
                    await ws.send(json.dumps(dict(action="video_frame", mime_type="image/png", data=FRAME)))
                await ws.send(json.dumps(dict(action="audio_chunk", pcm_data="AQI=")))
            if event["type"] == "audio_stream":
                audio += 1
            if event["type"] == "turn_complete":
                assert audio == 1
                return


def complete_turn(path, client, port, camera, expected_cycles):
    ticket = client.post("/api/live/ticket").raise_for_status().json()["ticket"]
    asyncio.run(asyncio.wait_for(live_turn(port, ticket, camera), timeout=20))
    for _ in range(100):
        with closing(sqlite3.connect(path)) as db:
            if db.execute("SELECT COUNT(*) FROM cognitive_cycle_runs WHERE status='completed'").fetchone()[0] == expected_cycles:
                break
        time.sleep(0.1)
    else:
        pytest.fail("Missing durable cognitive cycle")


@pytest.mark.skipif(os.name != "posix", reason="POSIX socket descriptor inheritance")
def test_cognitive_cycle_multimodal_service_survives_restart(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from cognition.cycle import CYCLE_STAGES

    path = tmp_path / "multimodal.sqlite"
    with isolated_server(path, camera=True) as (client, port):
        reply = client.post("/api/chat", json={"message": "zorbital"}).raise_for_status().json()
        assert reply["reply"] == "zorbital"
        complete_turn(path, client, port, True, 2)

    with isolated_server(path, camera=False) as (client, port):
        snapshot = client.get("/api/cognition/shared-brain").raise_for_status().json()["brain"]
        assert {"zorbital", "velociraptor"} <= {r["word"] for r in snapshot["vocabulary"]}
        # Repeat the same question after restart without a camera. The earlier
        # analysis must remain in memory but never be attributed to this turn.
        complete_turn(path, client, port, False, 3)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            events = db.execute(
                "SELECT stage, evidence_json FROM cognitive_cycle_events ORDER BY run_id,id"
            ).fetchall()
            assert [stage for stage, _ in events] == list(CYCLE_STAGES) * 3
            evidence = [json.loads(data) for stage, data in events if stage == "perception"]
            live, = [e for e in evidence if e.get("visual_analysis_persisted")]
            assert live == evidence[1]
            assert evidence[2]["visual_analysis_persisted"] is False
            assert evidence[2]["visual_session_id"] is None
            assert evidence[2]["visual_frame_sequence"] is None
            assert live["visual_frame_sequence"] == 1
            assert live["transcript_chars"] == len(QUESTION)
            observations = db.execute(
                "SELECT source,metadata_json FROM sensory_observations WHERE modality='vision'"
            ).fetchall()
            assert len(observations) == 2
            metadata = {source: json.loads(data) for source, data in observations}
            assert not metadata["live_camera_frame_received_by_server"]["semantic_analysis_performed"]
            analysis = metadata["gemini_live_visual_analysis"]
            assert analysis["human_review_required"] and not analysis["is_learned_fact"]
            for item in metadata.values():
                assert item["session_id"] == live["visual_session_id"]
                assert item["frame_sequence"] == live["visual_frame_sequence"]
                assert not item["image_bytes_persisted"]
            assert not any(FRAME in line for line in db.iterdump())


if __name__ == "__main__":
    serve(int(sys.argv[1]))
