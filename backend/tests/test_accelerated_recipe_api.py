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
