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
