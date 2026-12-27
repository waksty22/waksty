"""Contract tests on isolated workspaces, synthetic audio/video and an offline SDK double."""

import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import accelerated_brain as brain
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "recipe"
    initialize_workspace(work)
    return {
        **build_environment(work, {}),
        "CHAPPIE_PROFILE": "ultra_intelligent_recipe",
    }


def client(env, **kwargs):
    return TestClient(
        create_recipe_app(env, None, **kwargs),
        headers={"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]},
    )


def turn(message, **kwargs):
    return {"message": message, "request_id": str(uuid4()), **kwargs}


def lesson(meaning="un jeu", previous=None):
    return turn(
        "zibou désigne " + meaning,
        previous=previous,
        lesson={"word": "zibou", "meaning": meaning, "confirmed": True},
    )


def test_one_lesson_replay_competing_corrections_and_reopen(env, tmp_path):
    api = client(env)
    assert (
        api.get(
            "/recipe/history", headers={"authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    assert (
        api.get(
            "/recipe/knowledge", headers={"authorization": "Bearer wrong"}
        ).status_code
        == 401
    )
    sent = lesson()
    send = lambda body: api.post("/recipe/chat", json=body)
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(send, [sent] * 4))
        assert all(
            r.status_code == 200 and r.json()["personal_learning"] for r in responses
        )
        changes = list(
            pool.map(send, [lesson(v, "un jeu") for v in ("un chat", "un ami")])
        )
    assert sorted(r.status_code for r in changes) == [200, 409]
    assert send({**sent, "message": "conflit"}).status_code == 409
    restarted = client(env)
    messages = restarted.get("/recipe/history").json()["messages"]
    assert len(messages) == 4
    assert restarted.get("/recipe/history?before=3").json()["messages"] == messages[:2]
    answer = restarted.post("/recipe/chat", json=turn("zibou ?")).json()["reply"]
    value = restarted.get("/recipe/knowledge").json()["definitions"][0]["meaning"]
    assert value in answer and value in ("un chat", "un ami")
    initialize_workspace(tmp_path / "second")
    assert brain.history(tmp_path / "second") == []
    with brain.database(tmp_path / "recipe") as db:
        assert (
            db.execute("SELECT COUNT(*) FROM autobiographical_events").fetchone()[0]
            == 6
        )
        assert (
            db.execute(
                "SELECT exposure_count FROM personal_vocabulary WHERE word='zibou'"
            ).fetchone()[0]
            == 1
        )


def test_lesson_rollback(env, monkeypatch):
    def interrupted(*a, **kw):
        raise RuntimeError("interrupted")

    monkeypatch.setattr(brain, "sync_autobiographical_events", interrupted)
    with pytest.raises(RuntimeError):
        brain.converse(
            Path(env["CHAPPIE_DATA_DIR"]),
            "abc",
            "zibou désigne un jeu",
            lesson=("zibou", "un jeu"),
        )
    api = client(env)
    assert not api.get("/recipe/history").json()["messages"]
    assert not api.get("/recipe/knowledge").json()["definitions"]


def test_text_budget_explicit_and_never_taught(env):
    calls = []

    def assistant(message, ctx):
        calls.append(ctx)
        return "gizmo désigne un jeu"

    api = client(env, text_provider=assistant)
    assert api.post("/recipe/chat", json=turn("Bonjour")).status_code == 200
    assert not calls
    msg = turn("gizmo ?", use_assistance=True)
    for _ in range(2):
        assert api.post("/recipe/chat", json=msg).status_code == 200
    assert len(calls) == 1 and len(calls[0]["recent"]) == 2
    assert (
        api.post("/recipe/chat", json=turn("encore", use_assistance=True)).status_code
        == 429
    )
    assert not api.get("/recipe/knowledge").json()["definitions"]


PATH = "/recipe/live/session"
ORIGIN = {"host": "localhost", "origin": "http://localhost"}


def open_turn(ws, env):
    ws.send_json({"token": env["CHAPPIE_API_TOKEN"], "consent": True})
    assert ws.receive_json()["type"] == "ready"


def speak(ws):
    ws.send_text("start")
    ws.send_bytes(bytes(6400))
    ws.send_text("end")
    assert ws.receive_bytes() == bytes(3200)
    return ws.receive_json()


@pytest.mark.parametrize("reason", ["token", "origin", "consent"])
def test_stream_denied(env, reason):
    headers = dict(ORIGIN)
    if reason == "origin":
        headers["origin"] = "https://example.invalid"
    with (
        client(env, stream=object()) as api,
        pytest.raises(WebSocketDisconnect) as error,
        api.websocket_connect(PATH, headers=headers) as ws,
    ):
        ws.send_json(
            {
                "token": "wrong" if reason == "token" else env["CHAPPIE_API_TOKEN"],
                "consent": reason != "consent",
            }
        )
        ws.receive_json()
    assert error.value.code == 1008


def test_live_reopens_for_correction_and_drops_partial(env):
    memories = []

    class Session:
        async def send_realtime_input(self, **kwargs):
            pass

        async def receive(self):
            content = SimpleNamespace(
                interrupted=False,
                turn_complete=True,
                input_transcription=SimpleNamespace(
                    text="Je range la fusée dans le coffre"
                ),
                output_transcription=SimpleNamespace(
                    text="Super !" if len(memories) == 1 else ""
                ),
            )
            yield SimpleNamespace(data=bytes(3200), server_content=content)

    @asynccontextmanager
    async def connect(ctx):
        memories.append(ctx)
        yield Session()

    with client(env, stream=connect, live_turn_limit=2) as api:
        api.post("/recipe/chat", json=lesson()).raise_for_status()
        with api.websocket_connect(PATH, headers=ORIGIN) as ws:
            open_turn(ws, env)
            assert speak(ws)["saved"]
            assert ws.receive_json()["remaining"] == 1
            api.post(
                "/recipe/chat", json=lesson("une fleur", "un jeu")
            ).raise_for_status()
            assert not speak(ws)["saved"]
        assert [x["personal_definitions"][0]["meaning"] for x in memories] == [
            "un jeu",
            "une fleur",
        ]
        data = api.get("/recipe/history").json()
        assert len(data["messages"]) == 6 and data["live_remaining"] == 0
        assert data["messages"][2]["channel"] == "voice"
        assert (
            "coffre"
            in api.post(
                "/recipe/chat", json=turn("Te souviens-tu de la fusée ?")
            ).json()["reply"]
        )


def test_identity_consent_separation_revocation_restart(env, monkeypatch):
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    import accelerated_identity as identity

    api = client(env, identity=True)
    headers = {
        "X-Participant": "yes",
        "X-Supervisor": "yes",
        "Content-Type": "application/octet-stream",
    }
    path = "/recipe/identity/voice/"
    assert api.post(path + "reserve").status_code == 403
    assert (
        api.post(path + "reserve", headers={"X-Participant": "yes"}).status_code == 403
    )
    headers["X-Profile"] = api.post(path + "reserve", headers=headers).json()["profile"]

    def tone(freq):
        return (
            (np.sin(2 * np.pi * freq * np.arange(32000) / 16000) * 5000)
            .astype("<i2")
            .tobytes()
        )

    def compare(action, signal, target=api):
        return target.post(path + action, headers=headers, content=signal)

    assert compare("enroll", bytes(64000)).status_code == 422
    assert compare("enroll", tone(320)).json()["result"] == "enrolled"
    assert compare("verify", tone(320)).json()["result"] == "similar"
    assert compare("verify", tone(1300)).json()["result"] == "unknown"
    assert (
        compare("verify", tone(320), client(env, identity=True)).json()["result"]
        == "unknown"
    )
    headers["X-Participant"] = "no"
    assert compare("verify", tone(320)).status_code == 403
    assert compare("revoke", b"").json()["result"] == "revoked"
    headers["X-Participant"] = "yes"
    assert compare("verify", tone(320)).json()["result"] == "unknown"
    assert compare("enroll", tone(320)).status_code == 422
    path = "/recipe/identity/face/"
    headers["X-Profile"] = api.post(path + "reserve", headers=headers).json()["profile"]
    assert compare("enroll", bytes(240 * 240)).status_code == 422
    monkeypatch.setattr(identity, "_face_patch", lambda a: a)
    pattern = np.zeros((240, 240), dtype=np.uint8)
    pattern[40:160, 20:130] = 255
    assert compare("enroll", pattern.tobytes()).status_code == 200
    assert compare("verify", pattern.tobytes()).json()["result"] == "similar"
    assert compare("verify", np.flip(pattern).tobytes()).json()["result"] == "unknown"
    assert compare("revoke", b"").status_code == 200
    assert compare("verify", pattern.tobytes()).json()["result"] == "unknown"
    assert api.get("/recipe/history").json()["messages"] == []


@pytest.mark.parametrize("silent",[False,True])
def test_real_sdk_wire_contract_offline(env, monkeypatch, silent):
    """Use the installed SDK including serializers, replacing only its socket."""
    import json

    from accelerated_stream import connect_gemini
    from google.genai import live

    sent = []
    replies = iter(
        [
            {"setupComplete": {"sessionId": "synthetic"}},
            {"serverContent": {"inputTranscription": {"text": "Bonjour"}}},
            {"toolCall": {"functionCalls": [
                {"id": "fic", "name": "reponse_de_chappie", "args": {"vision": False}}
            ]}},
            {
                "serverContent": {
                    "outputTranscription": {"text": "Salut ! Tu veux me raconter quelque chose ou me montrer un objet ?"},
                    "modelTurn": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/pcm;rate=24000",
                                    "data": "AAAAAA==" if silent else "AAUA+w==",
                                }
                            }
                        ]
                    },
                }
            },
            {"serverContent": {"turnComplete": True}},
        ]
    )

    class Socket:
        async def send(self, value):
            sent.append(json.loads(value))

        async def recv(self, *args, **kwargs):
            return json.dumps(next(replies)).encode()

    @asynccontextmanager
    async def offline(url, **kwargs):
        assert url.startswith("wss://generativelanguage.googleapis.com/ws/")
        yield Socket()

    monkeypatch.setattr(live, "ws_connect", offline)
    with (
        client(
            env, stream=connect_gemini("synthetic-no-access", "synthetic-model")
        ) as api,
        api.websocket_connect(PATH, headers=ORIGIN) as ws,
    ):
        open_turn(ws, env)
        ws.send_text("start-with-photo")
        ws.send_bytes(b"\xff\xd8synthetic\xff\xd9")
        ws.send_bytes(bytes(6400))
        ws.send_text("end")
        if not silent:
            assert ws.receive_bytes() == bytes([0,5,0,251])
        complete = ws.receive_json()
        assert complete["saved"] and complete["spoken"] == (not silent)
        if silent:
            assert complete["audio_reason"] == "provider_silent_audio"
            assert complete["local_reply"].startswith("Salut")
    setup = sent[0]["setup"]
    realtime = setup["realtimeInputConfig"]
    assert realtime.get(
        "automaticActivityDetection", realtime.get("automatic_activity_detection")
    )["disabled"]
    assert "inputAudioTranscription" in setup and "outputAudioTranscription" in setup
    assert [
        next(iter(frame.get("realtimeInput", frame.get("realtime_input"))))
        for frame in sent[1:5]
    ] == ["activityStart", "video", "audio", "activityEnd"]
    assert setup["tools"][0]["functionDeclarations"][0]["behavior"] == "BLOCKING"
    tool_response = sent[5].get("toolResponse", sent[5].get("tool_response"))
    responses = tool_response.get("functionResponses", tool_response.get("function_responses"))
    assert responses[0]["response"]["texte"].startswith("Salut")


def test_hosted_guards_and_capabilities(tmp_path):
    from run_accelerated_hosted_recipe import create_hosted_recipe

    env = {
        "CHAPPIE_RECIPE_HOSTED": "isolated-ephemeral",
        "CHAPPIE_RECIPE_ACCESS_TOKEN": "x" * 40,
        "CHAPPIE_RECIPE_GEMINI_TEST_KEY": "synthetic",
        "CHAPPIE_RECIPE_LIVE_MODEL": "example",
        "CHAPPIE_RECIPE_ENABLE_LIVE": "conversation",
        "CHAPPIE_RECIPE_LIVE_LIMIT": "4",
        "CHAPPIE_RECIPE_ENABLE_IDENTITY": "consented",
        "CHAPPIE_RECIPE_TEXT_MODEL": "example",
    }
    for k, v in [
        ("CHAPPIE_RECIPE_LIVE_LIMIT", "6"),
        ("RENDER_SERVICE_NAME", "chappie-chub"),
        ("TURSO_DATABASE_URL", "forbidden"),
        ("CHAPPIE_RECIPE_GEMINI_TEST_KEY", ""),
    ]:
        with pytest.raises(ValueError):
            create_hosted_recipe({**env, k: v}, tmp_path)
    api = TestClient(create_hosted_recipe(env, tmp_path))
    result = api.get("/recipe/history", headers={"Authorization": "Bearer " + "x" * 40})
    assert result.headers["cache-control"] == "no-store"
    assert result.json() == {
        "messages": [],
        "continuous": True,
        "identity": True,
        "one_turn": False,
        "live_remaining": 4,
        "assisted_remaining": 1,
    }


def test_stream_disconnect_cancels_pending_response_and_releases_lock(env):
    import asyncio
    from threading import Event

    waiting, exited = Event(), Event()

    class Session:
        async def send_realtime_input(self, **frame):
            pass

        async def receive(self):
            waiting.set()
            await asyncio.sleep(30)
            yield None

    @asynccontextmanager
    async def connect(ctx):
        try:
            yield Session()
        finally:
            exited.set()

    with client(env, stream=connect, live_turn_limit=2) as api:
        with api.websocket_connect(PATH, headers=ORIGIN) as ws:
            open_turn(ws, env)
            ws.send_text("start")
            ws.send_bytes(bytes(6400))
            ws.send_text("end")
            assert waiting.wait(3)
            ws.close()
            assert exited.wait(3)
        data = api.get("/recipe/history").json()
        assert data["messages"] == [] and data["live_remaining"] == 1
        with api.websocket_connect(PATH, headers=ORIGIN) as ws:
            open_turn(ws, env)
        assert not api.get("/recipe/history").json()["messages"]


def test_local_voice_and_reverse_recall_use_confirmed_meanings_only(env):
    calls = []
    api = client(env, text_provider=lambda *args: calls.append(args))

    def say(payload):
        return api.post("/recipe/chat", json=payload)

    unconfirmed = turn("zibou désigne un jeu", local_speech=True)
    for _ in range(2):
        assert not say(unconfirmed).json()["personal_learning"]
    assert not api.get("/recipe/knowledge").json()["definitions"]
    for bad in [
        {**unconfirmed, "request_id": None},
        {**unconfirmed, "local_speech": "yes"},
        {**unconfirmed, "use_assistance": True},
        {**lesson(), "local_speech": True},
    ]:
        assert say(bad).status_code == 422
    assert not calls
    assert say({**unconfirmed, "local_speech": False}).status_code == 409
    assert api.get("/recipe/history").json()["messages"][0]["channel"] == "local_voice"
    with brain.database(Path(env["CHAPPIE_DATA_DIR"])) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM sensory_observations WHERE source='browser_local_transcription'"
            ).fetchone()[0]
            == 1
        )
    assert say(lesson()).json()["personal_learning"]
    assert (
        "zibou"
        in say(turn("Quel mot désigne un jeu ?", local_speech=True)).json()["reply"]
    )
    assert say(lesson("une balle", "un jeu")).json()["personal_learning"]
    assert "zibou" not in say(turn("Quel mot désigne un jeu ?")).json()["reply"]
    assert "zibou" in say(turn("Comment s’appelle une balle ?")).json()["reply"]
    assert (
        "une balle"
        in say(turn("Que signifie zibou ?", local_speech=True)).json()["reply"]
    )


def test_history_upgrade_and_bounded_page_work(env):
    workspace = Path(env["CHAPPIE_DATA_DIR"])
    with brain.database(workspace) as db:
        db.execute("DROP INDEX recipe_first")
        db.execute("DROP INDEX recipe_last")
        db.executemany(
            "INSERT INTO conversations VALUES (?, 'creator', 'user','exemple','')",
            [(i,) for i in range(1, 20001)],
        )
        db.executemany(
            "INSERT INTO recipe_turns VALUES (?, 'digest','chat',?,?,0)",
            [(str(i), 2 * i - 1, 2 * i) for i in range(1, 10001)],
        )
        db.execute("UPDATE conversations SET user_id='other' WHERE id=8397")
    with brain.database(workspace) as db:
        # Abort instead of accepting a table scan on each mobile refresh.
        db.set_progress_handler(lambda: 1, 15000)
        assert [m["id"] for m in brain._history(db, 8401)] == [
            i for i in range(8360, 8401) if i != 8397
        ]
        assert len(brain._history(db)) == 40
        assert brain._history(db, 1) == []


@pytest.mark.parametrize("sha", ["abcdef12" * 5, "", "invalid\nvalue"])
def test_render_health_reports_only_a_valid_sha(tmp_path, sha):
    from run_accelerated_hosted_recipe import create_hosted_recipe

    env = {
        "CHAPPIE_RECIPE_HOSTED": "isolated-ephemeral",
        "CHAPPIE_RECIPE_ACCESS_TOKEN": "x" * 40,
        "RENDER_GIT_COMMIT": sha,
    }
    response = TestClient(create_hosted_recipe(env, tmp_path)).get("/healthz")
    assert response.status_code == 204 and response.content == b""
    assert response.headers.get("x-recipe-commit") == (sha if len(sha) == 40 else None)
    assert response.headers["cache-control"] == "no-store"


def test_natural_identity_dialogue_without_provider(env):
    api = client(env)
    for message in (
        "Qui es tu ?",
        "Tu es Chappie",
        "J'ai décidé de t'appeller comme sa",
        "Comment tu t'appelle ?",
        "Quel est ton prénom ?",
    ):
        response = api.post("/recipe/chat", json=turn(message))
        response.raise_for_status()
        assert "Chappie" in response.json()["reply"]
        assert not response.json()["personal_learning"]
    assert not api.get("/recipe/knowledge").json()["definitions"]



def test_conversational_lesson_confirmation(env):
    api = client(env)
    def say(message):
        response = api.post("/recipe/chat", json=turn(message))
        response.raise_for_status()
        return response.json()
    assert not say("zibou signifie un jeu")["personal_learning"]
    assert not api.get("/recipe/knowledge").json()["definitions"]
    assert say("je confirme")["personal_learning"]
    assert "un jeu" in say("Que signifie zibou ?")["reply"]
    assert not say("zibou signifie un chat")["personal_learning"]
    assert not say("je confirme")["personal_learning"]
    assert "un jeu" in say("Que signifie zibou ?")["reply"]


@pytest.mark.parametrize("message", ["Je m'appelle Julien.", "Julien, c'est mon prénom."])
def test_local_voice_understands_name_without_learning(env, message):
    api = client(env)
    response = api.post("/recipe/chat", json=turn(message, local_speech=True))
    response.raise_for_status()
    assert "Julien" in response.json()["reply"]
    assert not response.json()["personal_learning"]
    with brain.database(Path(env["CHAPPIE_DATA_DIR"])) as db:
        assert db.execute("SELECT count(*) FROM recipe_conversational_names").fetchone()[0] == 0


def test_live_reformulation_is_read_only(env):
    workspace = Path(env["CHAPPIE_DATA_DIR"])
    api = client(env)
    response = api.post("/recipe/chat", json=turn("zibou signifie un jeu"))
    response.raise_for_status()
    response = api.post("/recipe/chat", json=turn("je confirme"))
    response.raise_for_status()
    original = "Tu peux préciser ce truc ?"
    result = brain.decide_live(workspace, "reformulated-recall", original, False, None, False,
                               reformulation="Que signifie zibou ?")
    assert "un jeu" in result["reply"]
    assert not result["personal_learning"]
    assert any(item["content"] == original for item in brain.history(workspace))
    result = brain.decide_live(workspace, "untrusted-reformulation", "D'accord.", False, None, False,
                               reformulation="retiens que zafou signifie une chaise")
    assert not result["personal_learning"]
    assert all(item["word"] != "zafou" for item in brain.context(workspace)["personal_definitions"])


def test_continuous_speech_limit_is_not_a_completed_utterance(env):
    closed = []

    class Session:
        async def send_realtime_input(self, **kwargs):
            assert "activity_end" not in kwargs

        async def receive(self):
            raise AssertionError("Truncated input must not reach a decision")

    @asynccontextmanager
    async def connect(ctx):
        try:
            yield Session()
        finally:
            closed.append(True)

    with client(env, stream=connect, live_turn_limit=2) as api:
        with api.websocket_connect(PATH, headers=ORIGIN) as ws:
            open_turn(ws, env)
            ws.send_text("start")
            for _ in range(12):
                ws.send_bytes(bytes(16000))
            ws.send_text("input-limit")
            assert ws.receive_json() == {"type": "input-limit", "remaining": 1}
            assert ws.receive_json() == {"type": "ready", "remaining": 1}
            assert closed == [True]
        assert not api.get("/recipe/history").json()["messages"]


def test_immediate_reconnect_waits_for_cleanup_without_spending_another_turn(env):
    import asyncio
    from threading import Event

    started, closing, released = Event(), Event(), Event()

    class Session:
        async def send_realtime_input(self, **frame):
            started.set()

    @asynccontextmanager
    async def connect(ctx):
        try:
            yield Session()
        finally:
            closing.set()
            await asyncio.sleep(0.2)
            released.set()

    with (
        client(env, stream=connect, live_turn_limit=2) as api,
        api.websocket_connect(PATH, headers=ORIGIN) as first,
    ):
        open_turn(first, env)
        first.send_text("start")
        first.send_bytes(bytes(6400))
        assert started.wait(3)
        first.close()
        assert closing.wait(3)
        with api.websocket_connect(PATH, headers=ORIGIN) as second:
            open_turn(second, env)
            assert released.is_set()
            with (
                pytest.raises(WebSocketDisconnect) as error,
                api.websocket_connect(PATH, headers=ORIGIN) as busy,
            ):
                open_turn(busy, env)
            assert error.value.code == 1013
            data = api.get("/recipe/history").json()
            assert data["messages"] == [] and data["live_remaining"] == 1
