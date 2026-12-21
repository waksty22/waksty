"""Loopback only. No human, camera, Gemini, external storage or actual speech."""

import sqlite3
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as Record

import numpy as np
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import accelerated_brain as brain
import accelerated_identity as identity
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import perceive, recall_visual, spoken_object_label

from learning.shape_memory import _compatible_surface

from .test_accelerated_multiview import sample
from .test_accelerated_shared_perception import shoe


def utterance(ws, phrase, frames, *, finished=True, tool=False, cancel=False):
    """The provider omits its call or tries to speak ahead of the decision."""

    class Session:
        async def send_realtime_input(self, **packet):
            assert set(packet) <= {"activity_start", "activity_end", "audio"}

        async def send_tool_response(self, *, function_responses):
            self.script = function_responses.response["texte"]

        async def receive(self):
            call = Record(id="t", name="reponse_de_chappie", args={"vision": False})
            yield Record(
                data=bytes(240),
                tool_call=Record(function_calls=[call]) if tool else None,
                server_content=Record(
                    interrupted=False,
                    turn_complete=False,
                    input_transcription=Record(text=phrase, finished=finished),
                    output_transcription=None,
                ),
            )
            yield Record(
                data=None,
                tool_call=None,
                server_content=Record(
                    interrupted=False,
                    turn_complete=True,
                    input_transcription=None,
                    output_transcription=Record(
                        text=getattr(self, "script", "invention")
                    ),
                ),
            )

    @asynccontextmanager
    async def connect(memory):
        yield Session()

    connect.brain_directed = True
    env = build_environment(ws, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    with (
        TestClient(create_recipe_app(env, None, stream=connect)) as client,
        client.websocket_connect(
            "/recipe/live/session",
            headers={"origin": "http://localhost", "host": "localhost"},
        ) as wire,
    ):
        wire.send_json(
            {
                "token": env["CHAPPIE_API_TOKEN"],
                "consent": True,
                "continuous_eyes": True,
                "immediate": True,
            }
        )
        assert wire.receive_json()["type"] == "ready"
        wire.send_text("start-views")
        wire.send_bytes(bytes(6400))
        for frame in frames:
            wire.send_text("local-view")
            wire.send_bytes(frame)
        if cancel:
            wire.send_text("eyes-off")
        wire.send_text("end")
        result = wire.receive_json()  # No binary audio is allowed through.
        assert result["type"] == "complete" and not result["spoken"]
        return result


@pytest.mark.parametrize("tool", [False, True])
def test_one_spoken_lesson_reopens_with_three_views(tmp_path, tool):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frames = [bytes([96, 96]) + sample(angle=a) for a in (0, 40, 90)]
    result = utterance(ws, "Ça, c’est un vélirou.", frames, tool=tool)
    assert result["audio_reason"] == (
        "provider_spoke_before_script" if tool else "missing_tool_recovered"
    )
    assert result["learned"] and result["visual_learned"]
    assert result["vision"]["views_learned"] == 3
    assert "vélirou" in result["local_reply"]
    assert result["metrics"]["perception_ms"] > 0
    with sqlite3.connect(ws / "recipe.sqlite3") as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM sensory_observations WHERE source='supervised_silhouette_v1'"
            ).fetchone()[0]
            == 3
        )
        assert db.execute("SELECT COUNT(*) FROM recipe_turns").fetchone()[0] == 1
    for i, frame in enumerate(frames):
        asked = brain.decide_live(
            ws, str(i), "Que vois-tu ?", False, frame, True, written_visual=True
        )
        assert "vélirou" in asked["reply"]
    assert not any("invention" in entry["content"] for entry in brain.history(ws))


def test_unsealed_utterance_cancellation_and_conflict(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frames = [shoe((195, 22, 38)), shoe((27, 21, 173))]
    phrase = "C’est une talvène."
    for end in (False, None):
        result = utterance(ws, phrase, frames, finished=end)
        assert not result["saved"] and not result["local_reply"]
    assert not brain.history(ws)
    result = utterance(ws, phrase, frames)
    assert result["vision"]["reason"] == "inconsistent_views"
    assert not result["learned"] and "rien appris" in result["local_reply"]
    stopped = utterance(ws, phrase, frames, cancel=True)
    assert not stopped["visual_learned"]
    for raw in frames:
        assert not recall_visual(ws, *perceive(raw[2:], 96, 96))["candidate"]


def test_atomic_rollback_and_uncertain_speech(tmp_path, monkeypatch):
    for text in (
        "C’est une.",
        "C’est un talon. Non, pas ça.",
        "C’est un tison…",
        "C’est un givre ?",
    ):
        assert not spoken_object_label(text)
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    original = brain.teach_visual_in_transaction
    writes = []

    def interrupted(*args, **kwargs):
        writes.append(1)
        if len(writes) == 2:
            raise OSError("interrupted")
        return original(*args, **kwargs)

    monkeypatch.setattr(brain, "teach_visual_in_transaction", interrupted)
    frame = bytes([96, 96]) + sample()
    with pytest.raises(OSError):
        brain.decide_live(
            ws,
            "turn",
            "Ça s’appelle tibrou.",
            False,
            frame,
            True,
            perspectives=lambda: [perceive(sample(90), 96, 96)],
        )
    assert not brain.history(ws)
    assert not recall_visual(ws, *perceive(frame[2:], 96, 96))["candidate"]


def test_different_markings_same_outline_and_histogram():
    def marked(start, angle=0):
        img = np.full((96, 96, 4), 255, dtype=np.uint8)
        img[16:80, 16:80, :3] = 45
        img[36:60, start : start + 20, :3] = 187
        return perceive(np.rot90(img, angle).tobytes(), 96, 96)[1]

    centre, side = marked(38), marked(18)
    assert _compatible_surface(centre[:16], side[:16])
    assert not _compatible_surface(centre, side)
    assert _compatible_surface(side, marked(18, 1))
    for size in (4, 11, 16):
        assert _compatible_surface(side[:size], side)


def test_two_objects_on_a_gradient_do_not_become_one_lesson(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    y, x = np.mgrid[0:96, 0:96]
    image = np.full((96, 96, 4), 255, np.uint8)
    image[:, :, :3] = (120 + 0.8 * x + 0.45 * y)[:, :, None]
    image[31:69, 14:36, :3] = 30
    image[20:53, 54:79, :3] = 50
    frame = bytes([96, 96]) + image.tobytes()
    assert not brain.decide_live(ws, "t", "C’est un pflon.", False, frame, True)[
        "visual_learned"
    ]
    receipt = brain.decide_live(ws, "r", "Que vois-tu ?", False, frame, True)
    env = build_environment(ws, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    with TestClient(create_recipe_app(env, None)) as client:
        response = client.post(
            "/recipe/camera/recall?width=96&height=96&scene=true",
            content=frame[2:],
            headers={
                "Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"],
                "Content-Type": "application/octet-stream",
            },
        )
        assert [r["candidate"] for r in response.json()["regions"]] == [None, None]
    assert (
        receipt["vision"]["status"] == "multiple"
        and receipt["reply"].count("inconnue") == 2
    )


@pytest.mark.parametrize("mode", ["face", "voice"])
def test_profile_expires_even_during_processing(mode, monkeypatch):
    store = identity.Profiles()
    now = [0]
    monkeypatch.setattr(identity, "monotonic", lambda: now[0])
    key = (mode, b"id")
    store.reserve(key)
    monkeypatch.setattr(identity, "_" + mode, lambda raw: np.ones(8))
    assert store.apply(key, mode, "enroll", b"") == "enrolled"
    sample = store.entries[key]

    def expire(raw):
        now[0] = 601
        return np.ones(8)

    monkeypatch.setattr(identity, "_" + mode, expire)
    assert store.apply(key, mode, "verify", b"") == "unknown"
    assert not sample.any() and key not in store.entries
    monkeypatch.setattr(
        identity, "_" + mode, lambda raw: pytest.fail("revoked profile processed")
    )
    assert store.apply(key, mode, "verify", b"") == "unknown"


def test_rephrased_first_names_and_no_implicit_rename(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    assert brain.converse(
        ws, "n", "Bonjour, mon prénom, c’est Séline.", immediate=True
    )["personal_learning"]
    assert brain.decide_live(
        ws, "s", "Ton surnom, c’est Véli.", False, None, False, immediate=True
    )["personal_learning"]
    assert not brain.converse(ws, "c", "Appelle-moi Stéla.", immediate=True)[
        "personal_learning"
    ]
    assert "Séline" in brain.converse(ws, "q", "Qui suis-je ?")["reply"]
    assert "Véli" in brain.converse(ws, "x", "Tu te souviens de ton surnom ?")["reply"]


def test_recent_explicit_teaching_grounding_expires_after_one_turn(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frame = shoe((125, 22, 38))
    assert not brain.converse(ws, "x", "Cet objet est rose.")["personal_learning"]
    assert brain.decide_live(ws, "t", "C’est une monelle.", False, frame, True)[
        "visual_learned"
    ]
    assert brain.converse(ws, "p", "Cet objet est rose.")["personal_learning"]
    assert not brain.converse(ws, "ambiguous", "Cet objet sert à lire.")[
        "personal_learning"
    ]
    assert (
        "rose"
        in brain.decide_live(
            ws, "q", "De quelle couleur est la monelle ?", False, None, False
        )["reply"]
    )
    assert brain.converse(ws, "u", "La monelle permet de lire.")["personal_learning"]
    assert "lire" in brain.converse(ws, "a", "À quoi sert la monelle ?")["reply"]
    resemblance = brain.decide_live(ws, "r", "Que vois-tu ?", True, frame, True)
    assert "monelle" in resemblance["reply"]
    assert not brain.converse(ws, "c", "Cet objet est bleu.")["personal_learning"]


def test_projected_episodes_keep_ranking_provenance_and_transaction(tmp_path):
    from cognition.shared_brain import get_shared_brain_snapshot, get_shared_episodes

    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    brain.converse(
        ws, "source", "Le médaillon de Tirvèle est bleu.", teach_message=True
    )
    for i in range(14):
        brain.converse(ws, f"recent{i}", f"Une autre conversation {i}")
    with brain.database(ws) as db:
        db.execute("BEGIN")
        for query in ("", "Tirvele", "médaillon bleu"):
            expected = get_shared_brain_snapshot(db, "creator", 3, query)[
                "autobiographical_events"
            ]
            assert len(expected) == 3
            seen = []
            db.set_trace_callback(seen.append)
            actual = get_shared_episodes(db, "creator", limit=3, query=query)
            db.set_trace_callback(None)
            assert actual == expected and db.in_transaction
            assert not any(
                "sensory_observations" in sql or "personal_vocabulary" in sql
                for sql in seen
            )
        assert any("médaillon" in row["content"] for row in actual)
        # The assistant quotes the taught phrase verbatim. Reassign the
        # complete pair and verify that neither actor leaks into retrieval.
        db.execute("UPDATE conversations SET user_id='other' WHERE id IN (1,2)")
        assert not any(
            "médaillon" in row["content"]
            for row in get_shared_episodes(db, "creator", limit=3, query="médaillon")
        )
        db.rollback()
        assert get_shared_episodes(db, "other") == []
        assert not db.in_transaction


def test_fine_details_can_veto_but_are_not_inferred_at_low_resolution(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)

    def badge(width, pattern):
        image = np.full((width, width, 4), 250, np.uint8)
        image[:, :, 3] = 255
        edge = width // 6
        image[edge:-edge, edge:-edge, :3] = 114
        if pattern:
            for x in range(width // 3, 2 * width // 3, 10):
                image[width // 3 : 2 * width // 3, x : x + 2, :3] = 30
        return bytes([width, width]) + image.tobytes()

    original = badge(120, True)
    plain = badge(120, False)
    assert brain.decide_live(ws, "src", "C’est une daline.", False, original, True)[
        "visual_learned"
    ]
    assert (
        "daline"
        in brain.decide_live(ws, "q", "Que vois-tu ?", True, original, True)["reply"]
    )
    assert not recall_visual(ws, *perceive(plain[2:], 120, 120))["candidate"]
    distant = badge(48, False)
    assert perceive(distant[2:], 48, 48)[1][-1] == 255
