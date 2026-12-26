"""Non-personal procedural stimuli, no bypass of the face or audio extractor."""

import pytest
import sys
from pathlib import Path
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_workspace import initialize_workspace
from accelerated_recipe_environment import build_environment

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")


def draw(dx=0, style=0):
    a = np.full((240, 240), 220, np.uint8)

    def oval(x, y, w, h, t):
        cv2.ellipse(a, (x + dx, y), (w, h), 0, 0, 360, t, -1)

    oval(120, 116, 76, 99, 66)
    oval(120, 126, 69, 88, 175)
    for x in [91, 149]:
        oval(x, 94 + style, 18, 4, 50)
        oval(x, 107 + style, 16, 8, 232)
        oval(x, 107 + style, 7, 8, 25)
        oval(x - 2, 105 + style, 2, 2, 235)
    oval(120, 134, 9, 13, 142)
    oval(120, 148, 10, 3, 99)
    cv2.ellipse(a, (120 + dx, 159), (29, 17), 0, 10, 170, 60, 4)
    return cv2.GaussianBlur(a, (5, 5), 1).tobytes()


def voiced(f0, order, gain=1):
    """Harmonic vowel source with different resonances and articulation order."""
    t = np.arange(8000) / 16000
    vowels = [(450, 2150), (750, 1200), (315, 950), (600, 1550)]
    samples = []
    for index in order:
        centers = (*vowels[index], 2800)
        signal = sum(
            (0.05 / k + sum(np.exp(-(((k * f0 - f) / 120) ** 2)) for f in centers))
            * np.sin(2 * np.pi * k * f0 * t)
            for k in range(1, 36)
        )
        samples.append(signal * np.hanning(len(t)))
    return (gain * 2500 * np.concatenate(samples)).astype("<i2").tobytes()


@pytest.mark.parametrize("mode", ["face", "voice"])
def test_explicit_trial(tmp_path, mode):
    ws = tmp_path / "test"
    initialize_workspace(ws)
    env = build_environment(ws, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    client = TestClient(create_recipe_app(env, None, identity=True))
    path = "/recipe/identity/" + mode + "/"
    headers = {
        "Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"],
        "Content-Type": "application/octet-stream",
        "X-Supervisor": "yes",
        "X-Participant": "yes",
    }
    assert (
        client.post(
            path + "reserve", headers={**headers, "X-Participant": "no"}
        ).status_code
        == 403
    )
    headers["X-Profile"] = client.post(path + "reserve", headers=headers).json()[
        "profile"
    ]

    def attempt(action, sample):
        return client.post(path + action, headers=headers, content=sample).json()[
            "result"
        ]

    original, comparable, other = (
        (draw(), draw(2), draw(2, 14))
        if mode == "face"
        else (
            voiced(125, [0, 1, 2, 3]),
            voiced(126, [3, 1, 0, 2], 0.7),
            voiced(225, [2, 3, 1, 0]),
        )
    )
    assert attempt("enroll", original) == "enrolled"
    assert attempt("verify", comparable) == "similar"
    assert attempt("verify", other) == "unknown"
    if mode == "face":
        assert attempt("verify", draw(2, 4)) == "uncertain"
    headers["X-Supervisor"] = "no"
    assert (
        client.post(path + "verify", headers=headers, content=comparable).status_code
        == 403
    )
    assert attempt("revoke", b"") == "revoked"
    headers["X-Supervisor"] = "yes"
    assert attempt("verify", original) == "unknown"
    assert (
        client.post(path + "enroll", headers=headers, content=original).status_code
        == 422
    )


@pytest.mark.parametrize("mode",["face","voice"])
def test_encrypted_single_slot_restart_and_revocation(tmp_path,mode):
    from base64 import b64encode
    from tests.test_accelerated_archive import client_at, PASSWORD, EXPORT
    from accelerated_archive import restore_fresh
    work=tmp_path/"local"
    initialize_workspace(work)
    original,similar,other=(draw(),draw(2),draw(2,14)) if mode=="face" else (voiced(125,[0,1,2,3]),voiced(126,[3,1,0,2],0.7),voiced(225,[2,3,1,0]))
    path="/recipe/volunteers/"+mode+"/1/"
    consent={"x-supervisor":"yes","x-participant":"yes","x-retention":"yes"}
    def reserve():
        return {**consent,"x-ticket":api.post(path+"reserve",headers=consent).json()["ticket"]}
    def send(action,sample=original,headers=None,phrase=PASSWORD):
        return api.post(path+action,headers=headers or reserve(),json={"phrase":phrase,"alias":"Nivola","sample":b64encode(sample).decode()})
    with client_at(work,True) as api:
        assert api.post(path+"reserve",headers=consent).status_code==404
    with client_at(work) as api:
        for missing in consent:
            assert api.post(path+"reserve",headers={**consent,missing:"no"}).status_code==403
        assert send("verify").json()["result"]=="unknown"
        assert send("enroll").json()["result"]=="enrolled"
        assert send("enroll").status_code==409
        assert send("append",other).status_code==409
        assert send("append",similar).json()["result"]=="added"
        assert b"Nivola" not in (work/"volunteers.sqlite3").read_bytes()
        archive=tmp_path/"copy.ceui"
        archive.write_bytes(api.post(EXPORT,headers={"x-recipe-export":"encrypted"},content=PASSWORD).content)
    with client_at(work) as api:
        assert send("verify",similar).json()=={"result":"similar","alias":"Nivola"}
        assert send("verify",other).json()=={"result":"unknown","alias":None}
        assert send("verify",phrase=PASSWORD+"!").status_code==422
        delayed=reserve()
        assert api.post(path+"revoke").json()["result"]=="revoked"
        assert send("enroll",headers=delayed).status_code==409
    restore_fresh(archive,PASSWORD,tmp_path/"copy")
    for directory in (work,tmp_path/"copy"):
        with client_at(directory) as api:
            assert send("verify").json()["result"]=="unknown"


def test_atomic_face_lesson(tmp_path):
    from base64 import b64encode
    from tests.test_accelerated_archive import client_at, PASSWORD
    work=tmp_path/"lesson"
    initialize_workspace(work)
    path="/recipe/volunteers/face/2/"
    consent={"x-supervisor":"yes","x-participant":"yes","x-retention":"yes"}
    with client_at(work) as api:
        def send(action, samples, batch=False):
            ticket=api.post(path+"reserve",headers=consent).json()["ticket"]
            data={"phrase":PASSWORD,"alias":"Tival","sample":b64encode(samples[0]).decode()}
            if len(samples)>1:
                data["extra"]=[b64encode(raw).decode() for raw in samples[1:]]
            return api.post(path+action,headers={**consent,"x-ticket":ticket,"x-three-views":"yes" if batch else "no"},json=data)
        lesson=[draw(),draw(2),draw(-2)]
        assert send("enroll",lesson).status_code in (403,413)
        assert send("enroll",lesson[:2]+[draw(2,14)],True).status_code==409
        assert send("verify",[draw()]).json()["result"]=="unknown"
        assert send("enroll",lesson,True).json()["result"]=="enrolled"
        assert send("append",[draw(1)]).status_code==409
        assert send("verify",[draw(-1)]).json()["alias"]=="Tival"
        assert send("verify",[draw(2,14)]).json()["alias"] is None
        assert api.post(path+"revoke").is_success
        assert send("verify",[draw()]).json()["result"]=="unknown"


def test_phrase_noise_and_ambiguity():
    from learning.volunteer_features import descriptor,resemblance
    ref=descriptor("voice",voiced(125,[0,1,2,3]))
    for f,expected in [(126,"similar"),(158,"uncertain"),(225,"unknown")]:
        signal=np.frombuffer(voiced(f,[2,0,3,1],.6),"<i2")
        noise=np.random.default_rng(953).normal(0,200,len(signal))
        value=descriptor("voice",(signal+noise).astype("<i2").tobytes())
        assert resemblance("voice",[ref],value)==expected


def test_previous_vault_voice_format_still_compares_without_reenrollment(tmp_path):
    import base64
    import json
    from accelerated_vault import ledger, revision, seal, apply
    from learning.volunteer_features import descriptor
    from tests.test_accelerated_archive import PASSWORD

    ws=tmp_path/"legacy"
    initialize_workspace(ws)
    slot="voice:2"
    version=revision(ws,slot)
    original=voiced(126,[3,0,1,2])
    old={"views":[descriptor("voice",original,version=1).tolist()],"alias":"Lifora"}
    envelope=seal(json.dumps(old).encode(),PASSWORD,b"CEUI-VOLUNTEER-1:voice:2")
    with ledger(ws) as db:
        db.execute("UPDATE volunteers SET envelope=? WHERE slot=?",(envelope,slot))
    data={"phrase":PASSWORD,"sample":base64.b64encode(voiced(125,[1,3,0,2])).decode()}
    assert apply(ws,slot,version,"verify",data)=={"result":"similar","alias":"Lifora"}
    revision(ws,slot,erase=True)
    assert apply(ws,slot,version+1,"verify",data)=={"result":"unknown"}


def test_pair_requires_both_references_each_consent_and_no_revocation(tmp_path, monkeypatch):
    from base64 import b64encode
    from tests.test_accelerated_archive import client_at, PASSWORD
    import accelerated_vault as vault

    ws = tmp_path / "pair"
    initialize_workspace(ws)
    consent = {"X-Participant":"yes", "X-Supervisor":"yes", "X-Retention":"yes",
               "X-Joint-Consent":"yes"}
    path = "/recipe/volunteers/"
    samples = {"face":b64encode(draw()).decode(),
               "voice":b64encode(voiced(125,[0,1,2,3])).decode()}
    joint = dict(phrase=PASSWORD, **samples)
    with client_at(ws) as client:
        def send(mode, payload, action="enroll", number="1"):
            url = path + mode + "/" + number + "/"
            ticket = client.post(url+"reserve",headers=consent).json()["ticket"]
            return client.post(url+action,headers={**consent,"X-Ticket":ticket},json=payload)

        for key in consent:
            assert client.post(path+"pair/1/reserve",headers={**consent,key:"no"}).status_code==403
        assert client.post(path+"pair/1/enroll",headers=consent).status_code == 403
        assert send("pair",joint,"verify").json()["alias"] is None
        for mode, sample in samples.items():
            assert send(mode,dict(phrase=PASSWORD,alias="Syvale",sample=sample)).is_success
        assert send("pair",joint,"verify","2").json()["alias"] is None
        assert send("pair",joint,"verify").json() == {"result":"similar","alias":"Syvale"}
        assert send("pair",dict(joint,face=b64encode(draw(2,14)).decode()),"verify").json()["alias"] is None
        assert send("pair",dict(joint,voice=b64encode(voiced(225,[0,1,2,3])).decode()),"verify").json()["alias"] is None
        assert send("pair",dict(joint,phrase=PASSWORD+"!"),"verify").status_code == 422
        assert client.post(path+"voice/1/revoke").is_success
        assert send("pair",joint,"verify").json()["alias"] is None
        assert send("voice",dict(phrase=PASSWORD,alias="Ravilo",sample=samples["voice"])).is_success
        assert send("pair",joint,"verify").json()["alias"] is None
        assert client.post(path+"voice/1/revoke").is_success
        assert send("voice",dict(phrase=PASSWORD,alias="Syvale",sample=samples["voice"])).is_success
        original = vault.apply

        def revoke_after_face(workspace, slot, version, action, data):
            result = original(workspace,slot,version,action,data)
            if slot == "face:1":
                vault.revision(workspace,slot,True)
            return result

        monkeypatch.setattr(vault,"apply",revoke_after_face)
        assert send("pair",joint,"verify").status_code == 409
        assert not client.get("/recipe/history").json()["messages"]
        assert b"Syvale" not in (ws/"recipe.sqlite3").read_bytes()
