"""Portable SQLite acceptance with three isolated application lifespans.

No database path or provider credentials accepted from the caller. The
rollback copy is opened separately and never overwrites even the test source.
"""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


def _check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


async def _boot(stage):
    import socket
    import dotenv
    import httpx

    def reject_network(*args, **kwargs):
        raise RuntimeError("Network disabled during local acceptance")

    socket.socket.connect = socket.socket.connect_ex = socket.getaddrinfo = reject_network
    dotenv.load_dotenv = lambda *args, **kwargs: False
    import server

    _check(server.DB_PATH == Path.cwd() / "exercise.sqlite", "wrong SQLite location")
    _check(server.StorageSettings.from_env().backend == "sqlite", "wrong backend")
    async with server.app.router.lifespan_context(server.app):
        transport = httpx.ASGITransport(app=server.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local.test", trust_env=False) as client:
            for endpoint in ("/", "/health", "/ready"):
                _check((await client.get(endpoint)).status_code == 200, endpoint)
            url = "/api/autobiography/timeline"
            _check((await client.get(url)).status_code == 401, "anonymous access")
            client.headers["Authorization"] = "Bearer synthetic-local-test"
            if stage == "seed":
                server.save_conversation_turn("creator", "Balise orange", "Exemple initial", defer_finalization=True)
            result = await client.get(url)
            _check(result.status_code == 200, "timeline unavailable")
            _check(sorted(item["content"] for item in result.json()["events"]) ==
                   ["Balise orange", "Exemple initial"], "unexpected history")
            if stage == "restart":
                server.save_conversation_turn("creator", "Balise violette", "Après copie")
                _check(len((await client.get(url)).json()["events"]) == 4, "second turn lost")


def _run(stage, directory):
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(CHAPPIE_STORAGE_BACKEND="sqlite", CHAPPIE_OWNER_ID="creator",
               CHAPPIE_DATA_DIR=str(directory), CHAPPIE_SQLITE_PATH=str(directory / "exercise.sqlite"),
               CHAPPIE_TIMEZONE="UTC", CHAPPIE_API_TOKEN="synthetic-local-test", PYTHON_DOTENV_DISABLED="1")
    code = ("import sys, asyncio; sys.path.insert(0,sys.argv[1]); "
            "from scripts.verify_local_portability import _boot; asyncio.run(_boot(sys.argv[2]))")
    process = subprocess.run([sys.executable, "-I", "-c", code, str(Path(__file__).resolve().parents[1]), stage],
                             cwd=directory, env=env, capture_output=True, timeout=60, text=True, errors="replace")
    if process.returncode:
        # Keep startup diagnostics, environment and local paths out of the report.
        last = process.stderr.strip().splitlines()[-1:] or ["process exited"]
        raise RuntimeError(f"{stage} failed ({last[0].split(':')[0]})")


def verify():
    with tempfile.TemporaryDirectory(prefix="chappie-acceptance-") as temp:
        active = Path(temp).resolve()
        restored = active / "rollback"
        restored.mkdir()
        _run("seed", active)
        store = active / "exercise.sqlite"
        with closing(sqlite3.connect(store)) as source, closing(sqlite3.connect(restored / store.name)) as other:
            source.backup(other)
            _check(other.execute("PRAGMA integrity_check").fetchone() == ("ok",), "bad backup")
            _check(not other.execute("PRAGMA foreign_key_check").fetchall(), "broken links")
        _run("restart", active)
        _run("rollback", restored)
        with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            _check(db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 4, "source changed")
    return {"backend": "sqlite", "processes": 3, "original_messages": 4,
            "restored_messages": 2, "human_acceptance_verified": False}


if __name__ == "__main__":
    print(json.dumps(verify()))
