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
