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
    assert state["joy"] >= 46.99
    assert state["joy"] <= 47.0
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



def test_new_user_receives_the_configured_newborn_emotional_baseline(tmp_path, monkeypatch):
    database = tmp_path / "emotion-baseline.sqlite3"
    _isolate_database(monkeypatch, database)
    server.ensure_user_state_initialized("creator")

    state = server.get_emotions("creator")
    assert state["joy"] == 40.0
    assert state["fear"] == 20.0
    assert state["curiosity"] == 75.0
    assert state["frustration"] == 5.0
    assert state["sadness"] == 5.0
    assert state["energy"] == 100.0


def test_emotion_matching_respects_french_negation_and_word_boundaries(tmp_path, monkeypatch):
    database = tmp_path / "emotion-language.sqlite3"
    _isolate_database(monkeypatch, database)
    server.ensure_user_state_initialized("creator")
    with server.db_connection() as db:
        db.execute(
            """UPDATE emotional_state
               SET joy=0, fear=0, curiosity=0, frustration=0, sadness=0,
                   energy=100, updated_at=?
               WHERE user_id=?""",
            (server.utc_now(), "creator"),
        )
        db.commit()

    negated = server.update_emotions_once(
        "creator",
        "Je ne suis pas content et je ne suis pas triste.",
    )
    assert negated["joy"] == 0.0
    assert negated["sadness"] == 0.0

    # Whole-word matching prevents the positive cue "content" from firing
    # inside "mécontent", while the negative vocabulary recognizes it.
    negative = server.update_emotions_once(
        "creator",
        "Je suis mécontent et malheureux.",
    )
    assert negative["joy"] == 0.0
    assert negative["sadness"] >= 2.99

    # A comma ends the negated clause, so a later positive statement remains
    # visible to the lightweight affect classifier.
    positive = server.update_emotions_once(
        "creator",
        "Je ne suis pas content, mais je suis heureux.",
    )
    assert positive["joy"] > negative["joy"]



def test_reading_missing_emotional_state_returns_baseline_without_writing(tmp_path, monkeypatch):
    database = tmp_path / "emotion-read-default.sqlite3"
    _isolate_database(monkeypatch, database)

    state = server.get_emotions("creator")
    assert state["joy"] == 40.0
    assert state["fear"] == 20.0
    assert state["curiosity"] == 75.0
    assert state["frustration"] == 5.0
    assert state["sadness"] == 5.0
    assert state["energy"] == 100.0

    with server.db_connection() as db:
        count = db.execute(
            "SELECT COUNT(*) FROM emotional_state WHERE user_id=?",
            ("creator",),
        ).fetchone()[0]
    assert count == 0

def test_negation_does_not_suppress_a_later_positive_cue_in_the_same_clause(
    tmp_path, monkeypatch
):
    database = tmp_path / "emotion-negation-scope.sqlite3"
    _isolate_database(monkeypatch, database)
    server.ensure_user_state_initialized("creator")
    with server.db_connection() as db:
        db.execute(
            """UPDATE emotional_state
               SET joy=0, fear=0, curiosity=0, frustration=0, sadness=0,
                   energy=100, updated_at=?
               WHERE user_id=?""",
            (server.utc_now(), "creator"),
        )
        db.commit()

    result = server.update_emotions_once(
        "creator",
        "Je ne suis pas content mais je suis heureux.",
    )

    assert result["joy"] >= 3.49


def test_normal_and_accelerated_turns_have_same_transition_in_distinct_databases(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(BACKEND / "scripts"))
    from accelerated_brain import converse, disposition
    from accelerated_recipe_workspace import initialize_workspace

    _isolate_database(monkeypatch, tmp_path / "normal.sqlite3")
    recipe = tmp_path / "accelerated"
    initialize_workspace(recipe)
    for index, text in enumerate(("Merci !", "Je ne suis pas heureux.", "Comment comprendre mon erreur ?")):
        normal = server.update_emotions_once("creator", text)
        converse(recipe, str(index), text)
        fast = disposition(recipe)["history"][0]["state"]
        assert fast == pytest.approx(normal, abs=0.1)
    assert disposition(recipe)["proposal"]["disposition"]["tendency"] == "curious"
    before = server.get_emotions("creator")
    converse(recipe, "independent", "danger")
    assert server.get_emotions("creator") == before
