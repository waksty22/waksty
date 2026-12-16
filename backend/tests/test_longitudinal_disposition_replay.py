"""Longitudinal synthetic replay: distinguish durable evidence from current mood."""
import sqlite3

from cognition.development import (
    init_development_tables, record_affective_snapshot, list_affective_history,
    simulated_disposition,
)


def test_disposition_replay_across_restarts_and_reversal(tmp_path):
    path = tmp_path / "longitudinal.sqlite"
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    def profile(db, owner="owner"):
        return simulated_disposition(list_affective_history(db, owner, 20))

    db = connect()
    init_development_tables(db)
    for _ in range(12):
        record_affective_snapshot(db, "owner", {"curiosity": 80, "fear": 20})
        record_affective_snapshot(db, "other", {"curiosity": 20, "fear": 80})
    db.commit()
    initial = profile(db)
    assert initial["tendency"] == "curious"
    assert profile(db, "other")["tendency"] == "cautious"
    db.close()

    db = connect()
    assert profile(db) == initial
    record_affective_snapshot(db, "owner", {"curiosity": 0, "fear": 100})
    assert profile(db)["tendency"] == "curious"
    for _ in range(5):
        record_affective_snapshot(db, "owner", {"curiosity": 20, "fear": 80})
    assert profile(db)["tendency"] == "mixed"
    for _ in range(6):
        record_affective_snapshot(db, "owner", {"curiosity": 20, "fear": 80})
    db.commit()
    changed = profile(db)
    assert changed["tendency"] == "cautious"
    assert not changed["permanent_trait"]
    db.close()

    db = connect()
    try:
        assert profile(db) == changed
        assert profile(db, "other")["tendency"] == "cautious"
        before = db.total_changes
        assert profile(db) == changed
        assert db.total_changes == before
    finally:
        db.close()
