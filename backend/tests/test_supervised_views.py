"""Common perception through normal API and accelerated acquisition with disjoint stores."""

import base64
import sqlite3

import pytest

from learning.language import init_language_tables
from learning.sensory import init_sensory_tables
from learning.shape_memory import recognize_shape, teach_view
from learning.visual_perception import perceive
from tests.test_shape_memory import teach_object
from tests.test_sound_events import transient
from world.world_model import init_world_tables

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")


def image(bg=196, colour=(160, 85, 54), hole=39):
    a = np.full((64, 64, 4), bg, np.uint8)
    a[9:52, 14:35, :3] = colour
    a[35:52, 33:51, :3] = colour
    a[17:25, 18:30, :3] = hole
    a[:, :, 3] = 255
    return a.tobytes()


def test_shared_view_and_event(tmp_path, monkeypatch):
    from fastapi import HTTPException

    import server

    path = tmp_path / "normal.sqlite"
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    sample = dict(width=64, height=64, rgba_base64=base64.b64encode(image()).decode())
    lesson = server.ObjectViewLesson(
        **sample, word="novika", evidence="synthetic presentation"
    )
    with (
        sqlite3.connect(tmp_path / "fast.sqlite") as other,
        server.db_connection() as db,
    ):
        other.row_factory = sqlite3.Row
        for connection in [db, other]:
            for init in [init_language_tables, init_sensory_tables, init_world_tables]:
                init(connection)
            connection.commit()
        with pytest.raises(HTTPException) as exc:
            server.api_teach_view(lesson, auth="creator")
        assert exc.value.status_code == 403
        lesson.supervisor_approved = True
        mask, surface = perceive(image(), 64, 64)
        teach_view(
            other,
            "creator",
            "novika",
            mask,
            surface,
            "synthetic",
            approved=True,
            accelerated=True,
        )
        with pytest.raises(HTTPException) as exc:
            server.api_teach_view(lesson, auth="creator")
        assert exc.value.status_code == 422
        assert not db.execute("SELECT 1 FROM personal_vocabulary").fetchall()
        teach_object(db, "novika")
        db.commit()
        receipt = server.api_teach_view(lesson, auth="creator")
        for rgba, expected in [(image(19), "novika"), (image(19, (60, 86, 190)), None)]:
            view = server.ObjectView(
                width=64,
                height=64,
                rgba_base64=base64.b64encode(rgba).decode(),
                supervisor_approved=True,
            )
            result = server.api_recognize_view(view, auth="creator")
            current, appearance = perceive(rgba, 64, 64)
            assert (
                result["candidate"]
                == recognize_shape(other, "creator", current, surface=appearance)[
                    "candidate"
                ]
                == expected
            )
            if expected:
                assert receipt["observation_id"] == result["observation_id"]
                assert current[20][21] == "1"
        assert perceive(image(19, hole=19), 64, 64)[0][0][0] == "0"
        assert perceive(image(19, hole=19), 64, 64)[0][20][21] == "0"
        tone = server.SoundEventLesson(
            sample_rate=16000,
            pcm16_base64=base64.b64encode(transient()).decode(),
            label="monevi",
            evidence="synthetic",
        )
        with pytest.raises(HTTPException) as exc:
            server.api_teach_sound(tone, auth="creator")
        assert exc.value.status_code == 403
        tone.supervisor_approved = True
        assert server.api_teach_sound(tone, auth="creator")["learned"]
        sound = server.SoundEventSample(
            sample_rate=16000,
            pcm16_base64=base64.b64encode(transient(0.5)).decode(),
            supervisor_approved=True,
        )
        assert (
            server.api_recognize_sound(sound, auth="creator")["candidate"] == "monevi"
        )
        assert not other.execute(
            "SELECT 1 FROM sensory_observations WHERE content='monevi'"
        ).fetchall()


def test_novel_contrasting_patch_can_veto_an_otherwise_identical_view():
    from learning.shape_memory import _compatible_surface

    # Same body and carving. A smaller area takes an unrelated hue, without
    # changing the outline. Check both teaching orders, including a rotated view.
    original = np.frombuffer(image(colour=(183, 132, 34)), np.uint8).reshape(
        (64, 64, 4)
    )
    changed = original.copy()
    changed[32:42, 17:28, :3] = (26, 43, 123)
    mask, ref = perceive(original.tobytes(), 64, 64)
    same_outline, other = perceive(changed.tobytes(), 64, 64)
    assert mask == same_outline
    assert not _compatible_surface(other, ref)
    assert not _compatible_surface(ref, other)
    turned = np.rot90(original).copy()
    turned[:, :, :3] = (turned[:, :, :3] * 0.75).astype(np.uint8)
    assert _compatible_surface(perceive(turned.tobytes(), 64, 64)[1], ref)


@pytest.mark.parametrize("method,route,body", [
    ("POST", "/api/perception/object-views/teach", {"width": 64, "height": 64, "rgba_base64": "AA==", "word": "novika", "evidence": "test", "supervisor_approved": True}),
    ("POST", "/api/perception/object-views/recognize", {"width": 64, "height": 64, "rgba_base64": "AA==", "supervisor_approved": True}),
    ("GET", "/api/perception/object-views/position?first=a&second=b&direction=left", None),
    ("POST", "/api/perception/sound-events/teach", {"sample_rate": 16000, "pcm16_base64": "AA==", "label": "novika", "evidence": "test", "supervisor_approved": True}),
    ("POST", "/api/perception/sound-events/recognize", {"sample_rate": 16000, "pcm16_base64": "AA==", "supervisor_approved": True}),
])
def test_perception_http_rejects_missing_or_invalid_token(monkeypatch, method, route, body):
    from fastapi.testclient import TestClient
    import server

    monkeypatch.setattr(server, "CHAPPIE_API_TOKEN", "synthetic-test-token")
    client = TestClient(server.app)
    for headers in ({}, {"Authorization": "Bearer wrong-token"}):
        kwargs = {"headers": headers}
        if body is not None:
            kwargs["json"] = body
        response = client.request(method, route, **kwargs)
        assert response.status_code == 401, response.text
    monkeypatch.setattr(server, "CHAPPIE_API_TOKEN", "")
    response = client.request(method, route, **({"json": body} if body is not None else {}))
    assert response.status_code == 503, response.text


def test_multiview_and_sound_are_isolated_by_owner(tmp_path, monkeypatch):
    import server

    monkeypatch.setattr(server, "DB_PATH", tmp_path / "isolated.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    with server.db_connection() as db:
        for init in (init_language_tables, init_sensory_tables, init_world_tables):
            init(db)
        teach_object(db, "novika")
        db.commit()
    sample = dict(width=64, height=64, rgba_base64=base64.b64encode(image()).decode(),
                  supervisor_approved=True)
    server.api_teach_view(server.ObjectViewLesson(**sample, word="novika", evidence="synthetic"), auth="creator")
    audio = dict(sample_rate=16000, pcm16_base64=base64.b64encode(transient()).decode(),
                 supervisor_approved=True)
    server.api_teach_sound(server.SoundEventLesson(**audio, label="monevi", evidence="synthetic"), auth="creator")
    view = server.ObjectView(**sample)
    sound = server.SoundEventSample(**audio)
    assert server.api_recognize_view(view, auth="creator")["candidate"] == "novika"
    assert server.api_recognize_sound(sound, auth="creator")["candidate"] == "monevi"
    with server.db_connection() as db:
        mask, surface = perceive(image(), 64, 64)
        assert recognize_shape(db, "other", mask, surface=surface)["candidate"] is None
        from learning.sound_events import sound_event
        assert sound_event(db, "other", transient(), 16000, approved=True)["candidate"] is None


def test_high_resolution_keeps_the_historical_grid(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "resolution.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    with server.db_connection() as db:
        for init in (init_language_tables, init_sensory_tables, init_world_tables):
            init(db)
        teach_object(db, "novika")
        db.commit()
    def sample(factor):
        raw = np.frombuffer(image(), np.uint8).reshape(64, 64, 4)
        pixels = raw.repeat(factor, 0).repeat(factor, 1).tobytes()
        return dict(width=64*factor, height=64*factor, supervisor_approved=True,
                    rgba_base64=base64.b64encode(pixels).decode())
    lesson = server.ObjectViewLesson(**sample(2), word="novika", evidence="synthetic")
    server.api_teach_view(lesson, auth="creator")
    assert server.api_recognize_view(server.ObjectView(**sample(3)), auth="creator")["candidate"] == "novika"
