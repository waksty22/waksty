import sqlite3

import pytest


@pytest.fixture
def isolated_state(monkeypatch, tmp_path):
    import server
    path = tmp_path / "atomic-emotions.sqlite3"
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()
    server.ensure_user_state_initialized("creator")
    return server, path


def snapshot(path):
    with sqlite3.connect(path) as db:
        return tuple(db.execute(
            f"SELECT * FROM {table} WHERE user_id=? ORDER BY rowid",
            ("creator",),
        ).fetchall() for table in (
            "user_intentions", "emotional_state", "maintenance_state", "mood_events"
        ))


def test_successful_update_persists_intent_and_mood(isolated_state):
    server, path = isolated_state
    before = snapshot(path)
    server.update_emotions_once("creator", "merci, explique")
    after = snapshot(path)
    assert server.get_user_intention("creator")["current_intent"] == "enseigner / transmettre"
    assert after[1] != before[1]
    assert len(after[3]) == len(before[3]) + 1


def test_mood_failure_rolls_back_intent_and_emotions(isolated_state):
    server, path = isolated_state
    before = snapshot(path)
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TRIGGER reject_test_mood BEFORE INSERT ON mood_events
            BEGIN SELECT RAISE(ABORT, 'test mood failure'); END""")
    with pytest.raises(sqlite3.DatabaseError, match="test mood failure"):
        server.update_emotions_once("creator", "merci, explique")
    assert snapshot(path) == before


def test_concurrent_turns_preserve_both_mood_events(isolated_state):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    server, path = isolated_state
    before = snapshot(path)
    barrier = Barrier(2)

    def update(message):
        barrier.wait(timeout=5)
        return server.update_emotions_once("creator", message)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(update, "merci")
        second = pool.submit(update, "explique")
        first.result(timeout=15)
        second.result(timeout=15)

    after = snapshot(path)
    assert len(after[3]) == len(before[3]) + 2
    assert server.get_user_intention("creator")["current_intent"] in {
        "discussion libre", "enseigner / transmettre"
    }
