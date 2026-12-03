"""Regression tests for durable and concurrent emotional-state updates."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import threading

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import server


def _isolate_database(monkeypatch, database: Path) -> None:
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_SQLITE_PATH", str(database))
    monkeypatch.setenv("CHAPPIE_DATA_DIR", str(database.parent))
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CHAPPIE_ALLOW_TURSO_MIGRATION", raising=False)
    monkeypatch.setattr(server, "DB_PATH", database)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()


def test_concurrent_chat_and_live_emotion_updates_are_not_lost(tmp_path, monkeypatch):
    database = tmp_path / "concurrent-emotions.sqlite3"
    _isolate_database(monkeypatch, database)
    server.ensure_user_state_initialized("creator")

    real_get_emotions = server.get_emotions
    barrier = threading.Barrier(2)
    counter_lock = threading.Lock()
    reads = 0

    def synchronized_read(user_id: str):
        nonlocal reads
        snapshot = real_get_emotions(user_id)
        with counter_lock:
            reads += 1
            should_wait = reads <= 2
        if should_wait:
            barrier.wait(timeout=10)
        return snapshot

    monkeypatch.setattr(server, "get_emotions", synchronized_read)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(server.update_emotions_once, "creator", "Merci !")
        second = pool.submit(server.update_emotions_once, "creator", "Merci !")
        first.result(timeout=20)
        second.result(timeout=20)

    with server.db_connection() as db:
        state = db.execute(
            "SELECT joy FROM emotional_state WHERE user_id=?",
            ("creator",),
        ).fetchone()
        events = db.execute(
            "SELECT COUNT(*) FROM mood_events WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]

    # Each completed turn contributes +3.5 joy. The CAS retry must apply
    # both contributions rather than allowing one stale writer to overwrite.
    assert state["joy"] >= 6.99
    assert state["joy"] <= 7.0
    assert events == 2


def test_emotional_state_survives_a_fresh_process_restart(tmp_path, monkeypatch):
    database = tmp_path / "emotion-restart.sqlite3"
    _isolate_database(monkeypatch, database)

    updated = server.update_emotions_once(
        "creator",
        "Merci, super ! Comment apprendre ?",
    )
    assert updated["joy"] > 0
    assert updated["curiosity"] > 0

    child_env = os.environ.copy()
    child_env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    child_env["CHAPPIE_SQLITE_PATH"] = str(database)
    child_env["CHAPPIE_DATA_DIR"] = str(tmp_path)
    child_env.pop("TURSO_DATABASE_URL", None)
    child_env.pop("TURSO_AUTH_TOKEN", None)
    child_env.pop("CHAPPIE_ALLOW_TURSO_MIGRATION", None)
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(BACKEND), child_env.get("PYTHONPATH", "")]
    )
    script = (
        "import json; import server; "
        "server.init_db(); "
        "print('EMOTIONS_JSON=' + json.dumps(server.get_emotions('creator')))"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=45,
        check=True,
    )
    line = next(
        (
            item[len("EMOTIONS_JSON="):]
            for item in result.stdout.splitlines()
            if item.startswith("EMOTIONS_JSON=")
        ),
        None,
    )
    assert line is not None, result.stdout + result.stderr
    persisted = json.loads(line)
    assert persisted["joy"] == pytest.approx(updated["joy"])
    assert persisted["curiosity"] == pytest.approx(updated["curiosity"])
    assert persisted["energy"] == pytest.approx(updated["energy"])
    assert persisted["updated_at"]
