"""Start the packaged launcher twice and exercise its loopback auth and journal."""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from uuid import uuid4

import httpx

with tempfile.TemporaryDirectory() as root:
    with zipfile.ZipFile(sys.argv[1]) as archive:
        archive.extractall(root)
    folder = next(Path(root).iterdir())
    os.chdir(folder)
    assert not any(
        file.suffix in {".db", ".sqlite3", ".pem", ".pyc"}
        or file.name in {".env", "ma-recette"}
        for file in folder.rglob("*")
    )
    subprocess.run(
        [sys.executable, "demarrer.py", "--help"], check=True, stdout=subprocess.DEVNULL
    )
    ws = Path(root) / "private"
    sha = sys.argv[2]
    subprocess.run(
        [sys.executable, "backend/scripts/accelerated_recipe_workspace.py", str(ws)],
        check=True,
    )
    for step in (1, 2):
        token = secrets.token_urlsafe(34)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        child = subprocess.Popen(
            [
                sys.executable,
                "backend/scripts/run_accelerated_browser_recipe.py",
                str(ws),
                "--port",
                str(port),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            child.stdin.write((token + "\n").encode())
            child.stdin.close()
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False
            ) as client:
                for _ in range(150):
                    try:
                        if client.get("/recipe").status_code == 200:
                            break
                    except httpx.ConnectError:
                        assert child.poll() is None
                        time.sleep(0.1)
                assert client.get("/recipe/validation").status_code == 401
                client.headers["authorization"] = "Bearer " + token
                info = client.get("/recipe/validation").json()
                assert info["version"] == sha and len(info["objectives"]) == 50
                assert sorted(
                    probe["number"]
                    for item in info["objectives"]
                    for probe in item["scenarios"]
                ) == list(range(1, 37))

                def say(text):
                    key = str(uuid4())
                    data = (
                        client.post(
                            "/recipe/chat",
                            json={
                                "message": text,
                                "request_id": key,
                                "immediate": True,
                            },
                        )
                        .raise_for_status()
                        .json()
                    )
                    return key, data

                if step == 1:
                    key, lesson = say("Je m’appelle Léor.")
                    assert lesson["personal_learning"]
                    attempt = str(uuid4())
                    client.post(
                        "/recipe/validation",
                        json={
                            "attempt": attempt,
                            "session": info["session"],
                            "turn": key,
                            "objective": "C2",
                            "device": "Autre",
                            "outcome": "missing",
                        },
                    ).raise_for_status()
                    assert not info["attempts"]
                    print(
                        "Launch 1: authenticated, 50 protocols, synthetic lesson and structured failure saved."
                    )
                else:
                    assert (
                        len(info["attempts"]) == 1
                        and info["attempts"][0]["attempt"] == attempt
                    )
                    assert "Léor" in say("Peux-tu me rappeler mon prénom ?")[1]["reply"]
                    assert len(client.get("/recipe/history").json()["messages"]) == 4
                    print(
                        "Launch 2: new process, same SHA, previous lesson, journal and four messages verified."
                    )
        finally:
            child.terminate()
            child.wait(timeout=10)
