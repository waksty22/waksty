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


def test_forgetting_is_scoped_confirmed_and_idempotent(tmp_path):
    from tests.test_accelerated_archive import client_at, chat
    from tests.test_sound_events import transient
    from learning.sound_events import sound_event
    from learning.sensory import record_observation

    work=tmp_path/"forget"
    initialize_workspace(work)
    with database(work) as db:
        foreign=sound_event(db,"other",transient(),16000,label="noval",approved=True,evidence="test")
        speech=record_observation(db,"creator","audio","test","gemini_live_transcription")
    with client_at(work) as client:
        headers={"X-Recipe-Sound":"event","X-Recipe-Consent":"yes","Content-Type":"application/octet-stream"}
        receipt=client.post("/recipe/tones/teach",headers={**headers,"X-Recipe-Tone":"noval"},content=transient()).json()
        saved=client.get("/recipe/sounds").json()
        assert len(saved)==1 and saved[0]["id"]==receipt["observation_id"]
        url="/recipe/sounds/forget"
        assert client.post(url).status_code==422
        def forget(item):
            return client.post(url,headers={"X-Recipe-Forget":item["observation_id"]}).json()["removed"]
        assert not forget(foreign) and not forget(speech)
        assert forget(receipt) and not forget(receipt)
        assert "noval" not in chat(client,"Quels sons as-tu appris ?")
    with client_at(work) as client:
        assert client.get("/recipe/sounds").json()==[]
        assert client.post("/recipe/tones/recognize",headers=headers,content=transient()).json()["candidate"] is None
    with database(work) as db:
        assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0]==2
