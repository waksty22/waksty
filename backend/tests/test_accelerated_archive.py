"""Private archive and offline restore on independent, synthetic databases."""

import sys
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_archive import restore_fresh
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace

PASSWORD = "synthetic phrase 123456"
EXPORT = "/recipe/memory/export"


def client_at(work, hosted=False):
    env = build_environment(work, {})
    env["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    return TestClient(
        create_recipe_app(env, None, identity=True, version="a" * 40, hosted=hosted),
        headers={"Authorization": "Bearer " + env["CHAPPIE_API_TOKEN"]},
    )


def chat(client, text):
    response = client.post(
        "/recipe/chat",
        json={"message": text, "request_id": str(uuid4()), "immediate": True},
    )
    assert response.status_code == 200, response.text
    return response.json()["reply"]


def test_export_and_reopen(tmp_path):
    old = tmp_path / "old"
    initialize_workspace(old)
    restored = tmp_path / "restored"
    file = tmp_path / "archive.ceui"
    with client_at(old, True) as client:
        assert (
            client.post(EXPORT, headers={"Authorization": "Bearer invalid"}).status_code
            == 401
        )
        assert client.post(EXPORT).status_code == 403
        client.headers["x-recipe-export"] = "encrypted"
        assert client.post(EXPORT, content="short").status_code == 422
        assert client.post(EXPORT,content=client.headers["authorization"][7:]).status_code==422
        assert client.post(EXPORT, content="a" * 513).status_code == 413
        chat(client, "Je m’appelle Sylvane.")
        session = client.get("/recipe/validation").json()["session"]
        observation = {
            "session": session,
            "attempt": str(uuid4()),
            "objective": "I1",
            "device": "Autre",
            "outcome": "interface",
        }
        response = client.post("/recipe/validation", json=observation)
        assert response.is_success, response.text
        response = client.post(EXPORT, content=PASSWORD)
        assert response.status_code == 200, response.text
        assert "no-store" in response.headers["cache-control"]
        assert b"Sylvane" not in response.content
        file.write_bytes(response.content)
        chat(client, "Je m’appelle Fregona.")
    with pytest.raises(FileExistsError):
        restore_fresh(file, PASSWORD, old)
    with pytest.raises(ValueError):
        restore_fresh(file, PASSWORD + "x", restored)
    assert not restored.exists()
    restore_fresh(file, PASSWORD, restored)
    file.write_bytes(response.content[:-1] + bytes([response.content[-1] ^ 1]))
    with pytest.raises(ValueError):
        restore_fresh(file, PASSWORD, tmp_path / "bad")
    with client_at(restored) as client:
        assert "Sylvane" in chat(client, "Quel est mon prénom ?")
        assert observation["attempt"] in client.get("/recipe/validation").text
        assert "Fregona" not in client.get("/recipe/history").text


def test_no_volunteer_table_in_snapshot(tmp_path):
    from accelerated_archive import export_memory
    from accelerated_brain import database

    workspace=tmp_path/"private"
    initialize_workspace(workspace)
    with database(workspace) as db:
        db.execute("CREATE TABLE volunteers(slot TEXT PRIMARY KEY, envelope BLOB)")
    with pytest.raises(ValueError):
        export_memory(workspace,PASSWORD)


def test_other_owner_outside_conversation_rejected(tmp_path):
    from accelerated_archive import export_memory
    from accelerated_brain import database
    from learning.language import record_heard_word

    workspace = tmp_path / "synthetic"
    initialize_workspace(workspace)
    with database(workspace) as db:
        record_heard_word(db, "second", "parivo")
        db.commit()
    with pytest.raises(ValueError, match="Unexpected workspace"):
        export_memory(workspace, PASSWORD)


def test_portable_restore_without_hardlinks(tmp_path, monkeypatch):
    from accelerated_archive import export_memory
    from accelerated_brain import converse
    import os

    workspace = tmp_path / "lesson"
    initialize_workspace(workspace)
    assert converse(workspace, "n", "Rivone désigne un objet nacré.", immediate=True)["personal_learning"]
    path = tmp_path / "save.ceui"
    path.write_bytes(export_memory(workspace, PASSWORD))

    def unsupported(*args):
        raise OSError("Hard links unavailable")

    monkeypatch.setattr(os, "link", unsupported)
    target = tmp_path / "usb"
    restore_fresh(path, PASSWORD, target)
    assert "nacré" in converse(target, "r", "Que signifie rivone ?")["reply"]
    with pytest.raises(FileExistsError):
        restore_fresh(path, PASSWORD, target)
