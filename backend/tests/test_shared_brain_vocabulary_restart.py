"""Prove that progressive vocabulary survives a real process restart."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_shared_brain_reloads_vocabulary_state_in_a_fresh_process(
    monkeypatch, tmp_path
):
    """A fresh server process reloads learned words without upgrading their state."""
    import server
    from learning.language import record_heard_word

    database_path = tmp_path / "fresh-process-vocabulary.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database_path))
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database_path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()

    with server.db_connection() as db:
        record_heard_word(
            db, "creator", "florivane",
            evidence="Mot explicitement entendu dans un test local",
        )
        record_heard_word(
            db, "another-user", "secretword",
            evidence="Donnée isolée d'un autre utilisateur",
        )
        db.commit()

    backend_dir = Path(__file__).resolve().parents[1]
    child_env = os.environ.copy()
    child_env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    child_env["CHAPPIE_SQLITE_PATH"] = str(database_path)
    child_env["CHAPPIE_DATA_DIR"] = str(tmp_path)
    child_env.pop("TURSO_DATABASE_URL", None)
    child_env.pop("TURSO_AUTH_TOKEN", None)
    child_env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(backend_dir), child_env.get("PYTHONPATH", "")]
    )
    child_script = (
        "import json; import server; "
        "server.init_db(); "
        "with_context = server.db_connection(); "
        "db = with_context.__enter__(); "
        "snapshot = server.get_shared_brain_snapshot(db, 'creator'); "
        "print('SNAPSHOT_JSON=' + json.dumps(snapshot, ensure_ascii=False)); "
        "with_context.__exit__(None, None, None)"
    )
    result = subprocess.run(
        [sys.executable, "-c", child_script],
        cwd=backend_dir,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )

    snapshot_line = next(
        (
            line[len("SNAPSHOT_JSON="):]
            for line in result.stdout.splitlines()
            if line.startswith("SNAPSHOT_JSON=")
        ),
        None,
    )
    assert snapshot_line is not None, result.stdout + result.stderr
    snapshot = json.loads(snapshot_line)
    vocabulary = snapshot.get("vocabulary", [])
    creator_word = next(
        (row for row in vocabulary if row.get("word") == "florivane"),
        None,
    )
    assert creator_word is not None
    assert creator_word["state"] == "heard"
    assert creator_word["exposure_count"] == 1
    assert all(row.get("word") != "secretword" for row in vocabulary)
