"""One real shared algorithm, synthetic PCM, no microphone or provider required."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import math
import struct
import sys
from urllib.parse import quote

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import database, decide_live, history
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from learning.tones import SOURCE, recognize_tone


def tone(hz):
    return struct.pack("<8000h", *(int(8000*math.sin(math.tau*hz*i/16000)) for i in range(8000)))


def open_workspace(ws):
    if not ws.exists():
        initialize_workspace(ws)
    env = build_environment(ws, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    client = TestClient(create_recipe_app(env, None))
    client.headers.update({"Authorization":"Bearer " + env["CHAPPIE_API_TOKEN"],
                           "Content-Type":"application/octet-stream"})
    return client


def test_supervised_tone_parity_concurrency_persistence_and_abstention(tmp_path):
    ws = tmp_path / "recipe"
    teach, listen = "/recipe/tones/teach", "/recipe/tones/recognize"
    consent = {"X-Recipe-Consent":"yes"}
    named = {**consent, "X-Recipe-Tone":quote("oréla")}
    sample = tone(750)
    with open_workspace(ws) as client:
        assert client.post(teach,content=sample).status_code == 403
        assert client.post(teach,headers={**named,"Authorization":"Bearer bad"},content=sample).status_code == 401
        assert client.post(teach,headers=named,content=bytes(8000)).status_code == 422
        assert client.post(teach,headers=named,content=bytes(32002)).status_code == 413
        assert client.post(teach,headers=consent,content=sample).status_code == 422
        assert client.post(listen,headers=consent,content=sample).json()["candidate"] is None
        with ThreadPoolExecutor(3) as executor:
            rows = list(executor.map(lambda _: client.post(teach,headers=named,content=sample).json(), range(3)))
        assert sum(r["learned"] for r in rows) == 1
        assert len({r["observation_id"] for r in rows}) == 1
        assert client.post(teach,headers={**named,"X-Recipe-Tone":"different"},content=sample).status_code == 409
        assert not history(ws)

    with open_workspace(ws) as reopened:
        for hz, expected in ((754,"oréla"),(825,None)):
            remote = reopened.post(listen,headers=consent,content=tone(hz)).json()
            with database(ws) as db:
                assert remote == recognize_tone(db,"creator",tone(hz),16000)
                assert remote["candidate"] == expected
                assert recognize_tone(db,"other",tone(hz),16000)["candidate"] is None
                row = db.execute("SELECT metadata_json FROM sensory_observations WHERE source=?", (SOURCE,)).fetchone()
                assert len(row[0]) < 400 and '"raw_audio_persisted": false' in row[0]
    assert "oréla" in decide_live(ws,"sound","Quels sons as-tu appris ?",False,None,False)["reply"]
    with open_workspace(tmp_path / "other") as other:
        assert other.post(listen,headers=consent,content=sample).json()["candidate"] is None


def test_broadband_after_restart(tmp_path):
    from tests.test_accelerated_archive import client_at,chat
    from tests.test_sound_events import transient
    work=tmp_path/"events"
    initialize_workspace(work)
    headers={"X-Recipe-Sound":"event","X-Recipe-Consent":"yes","Content-Type":"application/octet-stream"}
    with client_at(work) as api:
        taught=api.post("/recipe/tones/teach",headers={**headers,"X-Recipe-Tone":"vireli"},content=transient())
        assert taught.json()["learned"]
    with client_at(work) as api:
        found=api.post("/recipe/tones/recognize",headers=headers,content=transient(.78,320))
        assert found.json()["candidate"]=="vireli"
        assert "vireli" in chat(api,"Quels sons as-tu appris ?")
