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


def test_shared_affect_and_supervised_initiative(tmp_path):
    from accelerated_brain import database, decide_live
    from cognition.development import suggested_initiative
    ws = tmp_path / "cognition"
    url = "/recipe/disposition"
    with opened(ws) as client:
        assert client.get(url).json()["history"] == []
        observation = dict(event="Rotation du disque", outcome="Le trait se déplace", confirmed=False)
        assert client.post("/recipe/observation", json=observation).status_code == 422
        observation["confirmed"] = True
        for _ in range(2):
            assert not client.post("/recipe/observation",json=observation).json()["proposal"]["question"]
        data = {"message":"Je ne suis pas heureux", "request_id":str(uuid4())}
        for _ in range(2):
            assert client.post("/recipe/chat", json=data).status_code == 200
        decide_live(ws,"pending","danger",False,None,False,live_preview=True)
        history = client.get(url).json()["history"]
        assert len(history)==1 and history[0]["state"]["joy"]==40
        decide_live(ws,"voice","Pourquoi une erreur ?",False,None,False)
        assert not client.get(url).json()["proposal"]["question"]
        assert client.post("/recipe/chat",json={"message":"Bravo et merci !", "request_id":str(uuid4())}).status_code==200
    with opened(ws) as client, database(ws) as db:
        result = client.get(url).json()
        current, previous, first = result["history"]
        assert current["state"]["joy"] > previous["state"]["joy"]
        assert previous["state"]["curiosity"] > first["state"]["curiosity"]
        assert result["proposal"] == suggested_initiative(db,"creator")
        assert result["proposal"]["requires_supervisor_approval"]
        assert result["proposal"]["question"]["topic"] == observation["event"]
        assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0]==1
        assert db.execute("SELECT COUNT(*) FROM causal_experiments").fetchone()[0]==0
    with opened(tmp_path/"second") as other:
        assert not other.get(url).json()["proposal"]["question"]


def test_campaign_replay_does_not_close_objectives(tmp_path):
    ws = tmp_path / "guided"
    with opened(ws) as client:
        report = client.get(URL).json()
        probes = {s["number"]:o["id"] for o in report["objectives"] for s in o["scenarios"]}
        assert sorted(probes) == list(range(1,37))
        data = dict(attempt=str(uuid4()), session=report["session"], objective=probes[8],
                    outcome="permissions", device="Android", scenario=8)
        assert client.post(URL, json={**data,"scenario":20}).status_code==422
        assert client.post(URL, json=data).json()["scenario"] == 8
        assert client.post(URL, json={**data,"scenario":9}).status_code==409
    with opened(ws) as client:
        reopened = client.get(URL).json()
        assert reopened["objectives"] == report["objectives"]
        assert [row["scenario"] for row in reopened["attempts"]] == [8]


def test_only_structured_timings_follow_a_turn(tmp_path):
    with opened(tmp_path/"latency") as client:
        key = str(uuid4())
        client.post("/recipe/chat",json={"message":"fictif","request_id":key}).raise_for_status()
        report = client.get(URL).json()
        data = dict(attempt=str(uuid4()), session=report["session"], objective="D1",scenario=20,
                    outcome="slow",device="Android",turn=key,timings={"decision_read_ms":1.25})
        for item in ({"raw":5},{"speech_ms":-1},{"server_ms":"sensitive"}):
            assert client.post(URL,json={**data,"timings":item}).status_code==422
        assert client.post(URL,json={**data,"turn":None}).status_code==422
        assert client.post(URL,json=data).status_code==200
        assert client.post(URL,json={**data,"timings":None}).status_code==409
        assert client.get(URL).json()["attempts"][0]["timings"] == data["timings"]


def test_each_guided_trial_has_actions_limits_and_no_default_verdict(tmp_path):
    with opened(tmp_path/"ready") as client:
        report = client.get(URL).json()
        assert report["attempts"] == []
        steps = [s for item in report["objectives"] for s in item["scenarios"]]
        assert sorted(s["number"] for s in steps) == list(range(1,37))
        for step in steps:
            assert all(step[key].strip() for key in ("exercise", "setup", "device",
                       "expected", "instructions", "failure", "evidence"))
            assert 0 < step["minutes"] <= 30
            assert "outcome" not in step


def test_campaign_replay_note_and_mapping_are_separate_from_cognition(tmp_path):
    ws = tmp_path / "dashboard"
    with opened(ws) as client:
        report = client.get(URL).json()
        probes = {s["number"]:s for o in report["objectives"] for s in o["scenarios"]}
        assert set(range(1,37)) == probes.keys()
        assert {k for p in probes.values() for k in p["goals"]} == {f"CE{i:02}" for i in range(1,26)}
        data = dict(attempt=str(uuid4()), session=report["session"], objective="F3",
                    outcome="wrong", device="Windows", scenario=31, note="Cause et effet inversés")
        for invalid in ("   ", "a"*241, "Bearer essai", "prenom@exemple.fr",
                        client.headers["authorization"].split()[1], "clé\nprivée"):
            assert client.post(URL, json={**data, "note":invalid}).status_code == 422
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda _: client.post(URL, json=data).json(), range(2)))
        assert result[0] == result[1] and result[0]["note"] == data["note"]
        assert client.post(URL,json={**data,"note":"Autre observation"}).status_code == 409
        assert not history(ws) and data["note"] not in str(context(ws))
    with opened(ws) as reopened:
        assert reopened.get(URL).json()["attempts"] == result[:1]
    with opened(tmp_path/"separate") as other:
        assert not other.get(URL).json()["attempts"]


def test_hosted_cannot_claim_restored_archive(tmp_path):
    from tests.test_accelerated_archive import client_at
    ws = tmp_path/"hosted"
    initialize_workspace(ws)
    with client_at(ws, True) as client:
        data = dict(attempt=str(uuid4()), session=client.get(URL).json()["session"],
                    objective="B1", outcome="observed", device="Windows", scenario=32)
        assert client.post(URL,json=data).status_code == 422
        assert client.post(URL,json={**data,"outcome":"missing"}).is_success
