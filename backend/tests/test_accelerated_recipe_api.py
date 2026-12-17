import sys
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_recipe_environment import build_environment
from accelerated_recipe_api import create_recipe_app

def test_recipe_http(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    def assistant(message, context):
        return str(context["personal_definitions"])
    client = TestClient(create_recipe_app(env, assistant))
    headers = {"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]}
    payload = {"message":"zibou désigne un objet bleu.", "lesson":{"word":"zibou","meaning":"un objet bleu","confirmed":True}}
    assert client.post("/recipe/chat", json=payload).status_code == 401
    payload["lesson"]["confirmed"] = False
    assert client.post("/recipe/chat", json=payload, headers=headers).status_code == 422
    payload["lesson"]["confirmed"] = True
    result = client.post("/recipe/chat", json=payload, headers=headers)
    assert result.status_code == 200
    assert result.json()["personal_learning"]
    result = client.post("/recipe/chat", json={"message":"Que signifie zibou ?"}, headers=headers)
    assert result.status_code == 200
    assert "un objet bleu" in result.json()["reply"]
    assert not result.json()["personal_learning"]


def test_recipe_browser_shell_contains_no_token_and_uses_same_origin(tmp_path):
    workspace = tmp_path / "recipe"
    initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    client = TestClient(create_recipe_app(env, lambda message, context: "ok"))
    page = client.get("/recipe")
    script = client.get("/recipe/ui.js")
    assert page.status_code == script.status_code == 200
    assert env["CHAPPIE_API_TOKEN"] not in page.text + script.text
    assert page.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert 'src="/recipe/ui.js"' in page.text
    assert 'fetch("/recipe/chat"' in script.text
    assert "localStorage" not in script.text and "sessionStorage" not in script.text


def test_recipe_api_reopens_and_keeps_workspaces_independent(tmp_path):
    def config(name):
        workspace = tmp_path / name
        initialize_workspace(workspace)
        env = build_environment(workspace, {})
        env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
        return env

    def request(env, lesson=None):
        def assistant(message, context):
            return next((entry["meaning"] for entry in context["personal_definitions"]
                         if entry["word"] == message), "inconnu")

        with TestClient(create_recipe_app(env, assistant)) as client:
            payload = {"message": "zibou"}
            if lesson:
                payload["message"] = f"{lesson['word']} désigne {lesson['meaning']}"
                payload["lesson"] = lesson
            response = client.post("/recipe/chat", json=payload,
                                   headers={"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]})
            assert response.status_code == 200
            return response.json()["reply"]

    primary, independent = config("primary"), config("independent")
    assert request(primary) == request(independent) == "inconnu"
    lesson = {"word": "zibou", "meaning": "objet bleu", "confirmed": True}
    assert request(primary, lesson) == "inconnu"  # The teaching sentence is not an exact recall query.
    assert request(primary) == "objet bleu"
    assert request(independent) == "inconnu"


def test_camera_receipt_is_bounded_and_does_not_learn_or_call_provider(tmp_path):
    workspace = tmp_path / "recipe"
    database = initialize_workspace(workspace)
    before = database.read_bytes()
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"

    def provider_should_not_run(message, context):
        raise AssertionError("camera diagnostics must not call the provider")

    with TestClient(create_recipe_app(env, provider_should_not_run)) as client:
        auth = {"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]}
        headers = {**auth, "Content-Type": "application/octet-stream"}
        endpoint = "/recipe/camera/check?width=2&height=1"
        assert client.post(endpoint, content=b"0" * 8).status_code == 401
        assert client.post(endpoint, headers=auth, content=b"0" * 8).status_code == 415
        assert client.post(endpoint, headers=headers, content=b"0" * 7).status_code == 422
        assert client.post(endpoint, headers=headers, content=b"0" * 9).status_code == 413
        assert client.post("/recipe/camera/check?width=321&height=1",
                           headers=headers, content=b"").status_code == 422
        receipt = client.post(endpoint, headers=headers, content=b"0" * 8)
        assert receipt.status_code == 200
        assert receipt.json() == {"received": True, "width": 2, "height": 1,
                                  "bytes_received": 8, "analyzed": False, "learned": False}
    assert database.read_bytes() == before
    assert {path.name for path in workspace.iterdir()} == {"recipe.json", "recipe.sqlite3"}


def test_visual_recipes_roundtrip_and_abstention(tmp_path):
    shape = ["11000000"] * 3 + ["11111111"] * 2 + ["11000011"] * 3
    different = ["11111111"] * 2 + ["11000011"] * 6

    def pixels(mask, offset=4, scale=2):
        data = bytearray([255] * (32 * 32 * 4))
        for y, row in enumerate(mask):
            for x, bit in enumerate(row):
                if bit == "1":
                    for dy in range(scale):
                        for dx in range(scale):
                            i = ((offset + y*scale + dy) * 32 + offset + x*scale + dx) * 4
                            data[i:i+4] = bytes([0, 0, 0, 255])
        return bytes(data)

    def app(name):
        workspace = tmp_path / name
        database = initialize_workspace(workspace)
        env = build_environment(workspace, {})
        env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
        return env, database

    from run_accelerated_browser_recipe import offline_assistant

    def no_provider(message, context):
        if message != "Tu connais la chaise ?":
            raise AssertionError("visual recipe must not call a provider")
        return offline_assistant(message, context)

    primary, db = app("primary")
    independent, other_db = app("independent")
    independent_before = other_db.read_bytes()
    endpoint = "/recipe/camera/"
    args = "?width=32&height=32"
    headers = {"Authorization": "Bearer " + primary["CHAPPIE_API_TOKEN"],
               "Content-Type": "application/octet-stream", "X-Recipe-Object": "chaise"}
    before = db.read_bytes()
    with TestClient(create_recipe_app(primary, no_provider)) as c:
        assert c.post(endpoint+"teach"+args, headers=headers, content=pixels(shape)).status_code == 422
        assert c.post(endpoint+"recall"+args, headers=headers, content=pixels(shape)).json()["candidate"] is None
        blank = c.post(endpoint+"teach"+args+"&confirmed=true", headers=headers,
                       content=bytes([255])*4096)
        assert blank.status_code == 422
        assert blank.json()["detail"]["silhouette_reason"] == "low_contrast"
        two_shapes = ["11000011"] * 8
        ambiguous = c.post(endpoint+"recall"+args, headers=headers, content=pixels(two_shapes))
        assert ambiguous.status_code == 422
        assert ambiguous.json()["detail"]["silhouette_reason"] == "multiple_shapes"
        assert db.read_bytes() == before
        taught = c.post(endpoint+"teach"+args+"&confirmed=true", headers=headers, content=pixels(shape))
        assert taught.status_code == 200, taught.text
        assert taught.json()["word"] == "chaise"
    before = db.read_bytes()
    with TestClient(create_recipe_app(primary, no_provider)) as c:
        match = c.post(endpoint+"recall"+args, headers=headers, content=pixels(shape, 6, 3)).json()
        assert match["candidate"] == "chaise" and match["requires_confirmation"]
        assert match["observation_id"] == taught.json()["observation_id"]
        chat = c.post("/recipe/chat", headers={"Authorization": headers["Authorization"]},
                      json={"message": "Tu connais la chaise ?"})
        assert chat.status_code == 200 and "appelée « chaise »" in chat.json()["reply"]
        assert not chat.json()["personal_learning"]
        assert c.post(endpoint+"recall"+args, headers=headers,
                      content=pixels(different)).json()["candidate"] is None
        assert db.read_bytes() == before
        conflict_headers = {**headers, "X-Recipe-Object": "fauteuil"}
        assert c.post(endpoint+"teach"+args+"&confirmed=true", headers=conflict_headers,
                      content=pixels(shape)).status_code == 200
        conflict = c.post(endpoint+"recall"+args, headers=headers, content=pixels(shape)).json()
        assert conflict["conflict"] and conflict["candidate"] is None
    with TestClient(create_recipe_app(independent, no_provider)) as c:
        other = {**headers, "Authorization": "Bearer " + independent["CHAPPIE_API_TOKEN"]}
        assert c.post(endpoint+"recall"+args, headers=other, content=pixels(shape)).json()["candidate"] is None
        assert other_db.read_bytes() == independent_before


def test_live_never_calls_unless_enabled_confirmed_and_within_limit(tmp_path):
    import io
    import wave
    workspace = tmp_path / "live"
    database = initialize_workspace(workspace)
    before = database.read_bytes()
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    auth = {"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]}
    mime = {**auth, "Content-Type": "application/octet-stream"}
    confirmed = {**mime, "X-Recipe-Live": "confirmed"}
    audio = bytes(3200)
    calls = []

    async def fake_turn(pcm, context):
        calls.append((pcm, context["profile"]))
        return bytes(4800)

    chat_payload = {"message": "bonjour"}
    with TestClient(create_recipe_app(env, lambda text, context: "écrit")) as c:
        assert c.get("/recipe/live/status", headers=auth).json() == {"enabled": False, "remaining": 0}
        assert c.post("/recipe/live/turn", headers=confirmed, content=audio).status_code == 503
        assert c.post("/recipe/chat", headers=auth, json=chat_payload).json()["reply"] == "écrit"

    with TestClient(create_recipe_app(env, lambda text, context: "écrit", live_turn=fake_turn)) as c:
        assert c.post("/recipe/live/turn", content=audio).status_code == 401
        assert c.post("/recipe/live/turn", headers=mime, content=audio).status_code == 403
        assert c.post("/recipe/live/turn", headers=confirmed, content=bytes(192001)).status_code == 413
        assert c.post("/recipe/live/turn", headers=confirmed, content=b"").status_code == 422
        assert calls == []
        assert c.get("/recipe/live/worklet.js").status_code == 200
        response = c.post("/recipe/live/turn", headers=confirmed, content=audio)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        with wave.open(io.BytesIO(response.content), "rb") as wav:
            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (24000, 1, 2)
        assert calls == [(audio, "ultra_intelligent_recipe")]
        assert c.post("/recipe/live/turn", headers=confirmed, content=audio).status_code == 429
        assert len(calls) == 1
        assert c.post("/recipe/chat", headers=auth, json=chat_payload).json()["reply"] == "écrit"
    assert database.read_bytes() == before


def test_live_provider_error_does_not_break_text_or_echo_secrets(tmp_path):
    workspace = tmp_path / "offline"
    initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    auth = {"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]}

    async def failing(pcm, context):
        raise RuntimeError("private-provider-details")

    with TestClient(create_recipe_app(env, lambda text, context: "écrit", live_turn=failing)) as c:
        headers = {**auth, "X-Recipe-Live": "confirmed", "Content-Type": "application/octet-stream"}
        response = c.post("/recipe/live/turn", headers=headers, content=bytes(3200))
        assert response.status_code == 502 and "private-provider-details" not in response.text
        assert c.post("/recipe/live/turn", headers=headers, content=bytes(3200)).status_code == 429
        assert c.post("/recipe/chat", headers=auth, json={"message": "bonjour"}).json()["reply"] == "écrit"


def test_sdk_exchange_sends_pcm_and_ends_the_turn_without_network():
    import asyncio
    from types import SimpleNamespace
    from accelerated_live_turn import collect_live_pcm
    sent = []

    class Session:
        async def send_realtime_input(self, **args):
            sent.append(args)

        async def receive(self):
            yield SimpleNamespace(data=b"ab", server_content=None)
            yield SimpleNamespace(data=b"cd", server_content=SimpleNamespace(
                interrupted=False, turn_complete=True))

    types = SimpleNamespace(Blob=lambda **kwargs: kwargs)
    assert asyncio.run(collect_live_pcm(Session(), types, b"xyz")) == b"abcd"
    assert sent == [{"audio": {"data": b"xyz", "mime_type": "audio/pcm;rate=16000"}},
                    {"audio_stream_end": True}]


def test_hosted_recipe_defaults_offline_and_refuses_production_environment(tmp_path):
    import pytest
    from run_accelerated_hosted_recipe import create_hosted_recipe
    env = {"CHAPPIE_RECIPE_HOSTED": "isolated-ephemeral",
           "CHAPPIE_RECIPE_ACCESS_TOKEN": "independent-recipe-only-" + "x" * 24}
    for configuration in ({}, {**env, "TURSO_AUTH_TOKEN": "forbidden"},
                          {**env, "GEMINI_API_KEY": "forbidden"},
                          {**env, "CHAPPIE_RECIPE_ENABLE_LIVE": "one-turn"}):
        with pytest.raises(ValueError):
            create_hosted_recipe(configuration, tmp_path)
    assert not list(tmp_path.iterdir())
    headers = {"Authorization": "Bearer " + env["CHAPPIE_RECIPE_ACCESS_TOKEN"]}
    with TestClient(create_hosted_recipe(env, tmp_path)) as app:
        assert app.get("/healthz").status_code == 204
        assert app.get("/recipe").status_code == 200
        assert app.get("/recipe/live/status").status_code == 401
        assert app.get("/recipe/live/status", headers=headers).json() == {"enabled": False, "remaining": 0}
        assert app.post("/recipe/chat", headers=headers, json={"message": "zibou"}).status_code == 200
    assert len(list(tmp_path.glob("chappie-hosted-recipe-*/recipe/recipe.sqlite3"))) == 1


def test_natural_identity_requires_confirmation_and_keeps_names_separate(tmp_path):
    from uuid import uuid4

    def setup(folder):
        workspace = tmp_path / folder
        initialize_workspace(workspace)
        config = build_environment(workspace, {})
        config["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
        return config

    def post(client, cfg, text, **fields):
        response = client.post(
            "/recipe/chat",
            json={"message": text, "request_id": str(uuid4()), **fields},
            headers={"Authorization": "Bearer " + cfg["CHAPPIE_API_TOKEN"]},
        )
        assert response.status_code == 200, response.text
        return response.json()

    def offline(cfg):
        return TestClient(create_recipe_app(cfg, lambda *args: "Réponse simulée"))

    cfg = setup("names")
    with offline(cfg) as client:
        assert "nom de départ" in post(client, cfg, "Comment tu t’appelles ?")["reply"]
        assert "pas encore ton prénom" in post(client, cfg, "Et moi ?")["reply"]
        offer = post(client, cfg, "Tu es Néri")
        assert "je confirme" in offer["reply"] and not offer["personal_learning"]
        assert "nom de départ" in post(client, cfg, "Quel est ton surnom ?")["reply"]
        assert not post(client, cfg, "Je confirme")["personal_learning"]

        post(client, cfg, "Je vais t’appeler Néri")
        assert post(client, cfg, "Je confirme")["personal_learning"]
        post(client, cfg, "Je m’appelle Solan")
        assert post(client, cfg, "Oui, je confirme")["personal_learning"]
        assert "Néri" in post(client, cfg, "Comment t’appelles-tu ?")["reply"]
        assert "Solan" in post(client, cfg, "Et moi ?")["reply"]

        assert not post(client, cfg, "Je ne m’appelle pas Maël")["personal_learning"]
        assert not post(client, cfg, "Je confirme")["personal_learning"]
        assert not post(client, cfg, "Je m’appelle Maël ?")["personal_learning"]
        assert not post(client, cfg, "Je confirme")["personal_learning"]
        post(client, cfg, "Je m’appelle Maël")
        assert not post(client, cfg, "Non")["personal_learning"]
        assert "Solan" in post(client, cfg, "Quel est mon prénom ?")["reply"]
        assert not post(client, cfg, "Je m’appelle Maël", local_speech=True)["personal_learning"]
        assert not post(client, cfg, "Je confirme")["personal_learning"]

        post(client, cfg, "Mon prénom est Maël")
        assert post(client, cfg, "Je confirme")["personal_learning"]

    with offline(cfg) as reopened:
        assert "Maël" in post(reopened, cfg, "Quel est mon prénom ?")["reply"]
        assert "Néri" in post(reopened, cfg, "Quel est ton surnom ?")["reply"]

    other = setup("other-names")
    with offline(other) as independent:
        assert "pas encore ton prénom" in post(independent, other, "Et moi ?")["reply"]
        assert "pas encore donné de surnom" in post(independent, other, "Quel est ton surnom ?")["reply"]
