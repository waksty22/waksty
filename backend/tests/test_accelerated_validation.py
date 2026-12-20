"""Private, append-only human observations are not evidence of cognitive learning."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from uuid import uuid4

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, history
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from accelerated_protocols import PROTOCOLS


URL = "/recipe/validation"


def opened(workspace, version="a" * 40):
    if not workspace.exists():
        initialize_workspace(workspace)
    env = build_environment(workspace, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    client = TestClient(create_recipe_app(env, None, version=version))
    assert client.get(URL).status_code == 401
    client.headers["authorization"] = "Bearer " + env["CHAPPIE_API_TOKEN"]
    return client


def test_registry_and_isolated_observations(tmp_path):
    ws = tmp_path / "test"
    with opened(ws) as client:
        info = client.get(URL).json()
        assert len(info["objectives"]) == len(PROTOCOLS) == 50
        assert {o["id"] for o in info["objectives"]} == set(PROTOCOLS)
        assert not any(o["transferable"] for o in info["objectives"])
        assert not info["attempts"]
        data = dict(attempt=str(uuid4()), session=info["session"], objective="I1",
                    outcome="observed", device="Windows", elapsed_ms=211)
        for change in ({"turn":str(uuid4())}, {"objective":"G4"}, {"objective":"D7"},
                       {"outcome":"raw transcript"}, {"version":"b"*40}, {"elapsed_ms":-1}):
            assert client.post(URL, json={**data, **change}).status_code == 422
        before = context(ws)
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(lambda _: client.post(URL, json=data).json(), range(3)))
        assert rows[0] == rows[1] == rows[2]
        assert rows[0]["version"] == "a"*40
        assert client.post(URL, json={**data, "outcome":"missing"}).status_code == 409
        assert not history(ws) and context(ws) == before
    with opened(ws, "b"*40) as new:
        assert new.get(URL).json()["attempts"] == rows[:1]
        assert new.post(URL, json=data).status_code == 409
    with opened(tmp_path/"other", "untrusted") as other:
        assert not other.get(URL).json()["attempts"]
        assert other.get(URL).json()["version"] is None


def test_reference_does_not_export_message(tmp_path):
    with opened(tmp_path/"ref") as client:
        key = str(uuid4())
        answer = client.post("/recipe/chat",json={"message":"test-non-exportable","request_id":key})
        assert answer.status_code == 200 and "chat;dur=" in answer.headers["Server-Timing"]
        info = client.get(URL).json()
        data = dict(attempt=str(uuid4()), session=info["session"], objective="C2",
                    outcome="wrong", device="Android", turn=key)
        assert client.post(URL, json=data).json()["turn"] == key
        assert "test-non-exportable" not in client.get(URL).text


def test_external_protocol_requires_its_own_sha_and_no_recipe_evidence(tmp_path):
    with opened(tmp_path/"external") as client:
        info = client.get(URL).json()
        data = dict(attempt=str(uuid4()), session=info["session"], objective="I6",
                    outcome="wrong", device="Windows", external_version="c"*40)
        assert client.post(URL, json={**data, "objective":"I1"}).status_code == 422
        assert client.post(URL, json={**data, "turn":str(uuid4())}).status_code == 422
        assert client.post(URL, json=data).json()["version"] == "c"*40
        assert not any(o["transferable"] for o in client.get(URL).json()["objectives"])
