"""Depuis le dossier extrait de la recette, avec les dépendances de test (httpx 0.28.1).
Le transport et les transcriptions sont simulés. Le cerveau et SQLite sont réels.
"""

from contextlib import asynccontextmanager
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace as Record
from uuid import uuid4

from fastapi.testclient import TestClient

backend = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(backend), str(backend / "scripts")]
from accelerated_brain import database
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace

metrics = []
identifiers = set()


class Offline:
    async def send_realtime_input(self, **frame):
        assert {"activity_start", "activity_end", "audio"}.intersection(frame)

    async def send_tool_response(self, *, function_responses):
        self.reply = function_responses.response["texte"]

    async def receive(self):
        index = len(metrics)
        phrase = (
            "Je m’appelle Salène."
            if not index
            else (
                "Que signifie meralo ?"
                if index % 2
                else "Peux-tu me rappeler mon prénom ?"
            )
        )
        call = Record(id="t", name="reponse_de_chappie", args={"vision": False})
        yield Record(
            data=None,
            tool_call=Record(function_calls=[call]),
            server_content=Record(
                interrupted=False,
                turn_complete=False,
                input_transcription=Record(text=phrase, finished=True),
                output_transcription=None,
            ),
        )
        assert ("Salène" if index % 2 == 0 else "un instrument fictif") in self.reply
        yield Record(
            data=b"\x00\x05\x00\xfb"*600,
            tool_call=None,
            server_content=Record(
                interrupted=False,
                turn_complete=True,
                input_transcription=None,
                output_transcription=Record(text=self.reply),
            ),
        )


@asynccontextmanager
async def connect(memory):
    yield Offline()


connect.brain_directed = True


def test_offline_voice_components():
    metrics.clear()
    identifiers.clear()
    with tempfile.TemporaryDirectory() as root:
        ws = Path(root) / "recipe"
        initialize_workspace(ws)
        env = build_environment(ws, {})
        env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
        with TestClient(
            create_recipe_app(env, None, stream=connect, live_turn_limit=None)
        ) as client:
            client.headers["authorization"] = "Bearer " + env["CHAPPIE_API_TOKEN"]
            text = "meralo désigne un instrument fictif"
            assert client.post(
                "/recipe/chat",
                json={"message": text, "request_id": str(uuid4()), "immediate": True},
            ).json()["personal_learning"]
            for batch in range(2):
                with client.websocket_connect(
                    "/recipe/live/session",
                    headers={"host": "localhost", "origin": "http://localhost"},
                ) as wire:
                    wire.send_json(
                        {
                            "token": env["CHAPPIE_API_TOKEN"],
                            "consent": True,
                            "immediate": True,
                        }
                    )
                    for n in range(2):
                        assert wire.receive_json()["type"] == "ready"
                        wire.send_text("start")
                        wire.send_bytes(bytes(6400))
                        start = time.perf_counter()
                        wire.send_text("end")
                        assert len(wire.receive_bytes()) == 2400
                        elapsed = 1000 * (time.perf_counter() - start)
                        receipt = wire.receive_json()
                        assert receipt["saved"] and receipt["spoken"]
                        assert receipt["turn_id"] not in identifiers
                        identifiers.add(receipt["turn_id"])
                        metrics.append(dict(receipt["metrics"], simulated_ms=elapsed))
                    if batch != 1:
                        assert wire.receive_json()["type"] == "ready"
                        wire.send_text("start")
                        wire.send_bytes(bytes(3200))
                        # Disconnect during capture, then open a fresh socket.
            assert (
                "Salène"
                in client.post(
                    "/recipe/chat",
                    json={"message": "Qui suis-je ?", "request_id": str(uuid4())},
                ).json()["reply"]
            )
        with database(ws) as db:
            assert db.execute("SELECT COUNT(*) FROM recipe_turns").fetchone()[0] == 6
            assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 12
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    assert len(identifiers) == 4
    for report in metrics:
        for component in (
            "capture_bridge",
            "transcription",
            "context_read",
            "decision_read",
            "decision_write",
            "decision_transaction",
            "decision_non_sql",
            "provider_pcm",
            "first_pcm",
            "preview",
            "storage",
        ):
            assert report[component + "_ms"] >= 0
        assert report["decision_read_ms"] > 0 and report["decision_write_ms"] > 0
        assert report["first_pcm_ms"] >= report["provider_pcm_ms"]


def test_recall_counter_changes_only_on_final_commit(tmp_path):
    from accelerated_brain import converse, decide_live
    ws = tmp_path / "counter"
    initialize_workspace(ws)
    converse(ws, "source", "Le médaillon folira est brun", teach_message=True)
    for preview, expected in [(True, 0), (False, 1), (False, 1)]:
        answer = decide_live(ws, "repeat", "Tu te souviens du médaillon folira ?",
                             False, None, False, live_preview=preview)
        assert "brun" in answer["reply"]
        with database(ws) as db:
            assert db.execute("SELECT access_count FROM memories_v19").fetchone()[0] == expected
            assert db.execute("SELECT count(*) FROM affective_history").fetchone()[0] == 1 + expected
