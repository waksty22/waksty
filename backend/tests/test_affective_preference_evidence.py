"""Integrity across the personality API, shared context and a cold restart."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.development import (
    init_development_tables, list_affective_history, list_preferences,
    record_affective_snapshot, record_preference,
)
from cognition.shared_brain import format_shared_brain_context, get_shared_brain_snapshot


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_development_tables(connection)
    yield connection
    connection.close()


@pytest.mark.parametrize("raw", [
    '{"joy":1,"joy":2}', '{"joy":1e999}', '{"joy":NaN}', '{"joy":true}',
    '{"fear":101}', '{"fear":-1}', '{"joy":"0"}', '{"fake":5}', '{}',
    '[' * 1200 + ']' * 1200, '{"energy":1}' + ' ' * 5000,
])
def test_bad_history_is_preserved_but_never_used_as_an_emotion(db, raw):
    db.execute("INSERT INTO affective_history VALUES(NULL,'u','chat','test',?,'now')", (raw,))
    for row in (list_affective_history(db, "u")[0],
                get_shared_brain_snapshot(db, "u")["affective_history"][0]):
        assert row["state"] is None and row["state_valid"] is False
        json.dumps(row, allow_nan=False)
    assert db.execute("SELECT state_json FROM affective_history").fetchone()[0] == raw


@pytest.mark.parametrize("state", [
    {}, {"fear": True}, {"joy": -1}, {"energy": float("inf")},
    {"joy": 4, "user_id": "another"}, {"curiosity": "85"},
])
def test_snapshot_does_not_invent_zeroes_or_change_owner(db, state):
    with pytest.raises(ValueError):
        record_affective_snapshot(db, "u", state)
    assert not list_affective_history(db, "u")


@pytest.mark.parametrize("field,value", [
    ("user_id", " "), ("domain", True), ("domain", "a" * 101),
    ("preference", ["casual"]), ("evidence", {}), ("evidence", "x" * 2001),
    ("evidence", "bad\ud800"), ("basis", []), ("confidence", True),
    ("confidence", "0.8"), ("confidence", float("nan")), ("confidence", 1.01),
])
def test_bad_proof_never_creates_a_preference(db, field, value):
    data = dict(user_id="u", domain="style", preference="court", evidence="choix")
    data[field] = value
    with pytest.raises(ValueError):
        record_preference(db, **data)
    assert db.execute("SELECT count(*) FROM preference_evidence").fetchone()[0] == 0


def test_corrupt_rows_cannot_replace_documented_preferences(db):
    valid = record_preference(db, "u", "style", "court", "choix")
    db.executemany(
        "INSERT INTO preference_evidence VALUES(NULL,'u','style',?,'x','documented_choice','bad','now')",
        [(f"contaminé-{i}",) for i in range(120)],
    )
    assert list_preferences(db, "u", limit=1) == [valid]
    snapshot = get_shared_brain_snapshot(db, "u", query="contaminé")
    assert "contaminé" not in format_shared_brain_context(snapshot)
    assert db.execute("SELECT count(*) FROM preference_evidence").fetchone()[0] == 121


@pytest.mark.parametrize("driver", ["sqlite", "libsql"])
def test_restart_retry_conflicting_proof_and_partial_state(tmp_path, driver):
    path = str(tmp_path / "evidence.db")

    def connect():
        if driver == "libsql":
            from storage.libsql_adapter import adapt_libsql_connection
            return adapt_libsql_connection(pytest.importorskip("libsql").connect(database=path))
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        return connection

    args = ("u", "style", "court", "choix")
    first = connect()
    try:
        init_development_tables(first)
        record_affective_snapshot(first, "u", {"joy": 25})
        original = record_preference(first, *args)
        first.commit()
    finally:
        first.close()
    second = connect()
    try:
        assert record_preference(second, *args) == original
        for changes in ({"confidence": 0.3}, {"basis": "documented_choice"}):
            with pytest.raises(ValueError):
                record_preference(second, *args, **changes)
        assert list_preferences(second, "u") == [original]
        assert list_preferences(second, "other") == []
        assert list_affective_history(second, "u")[0]["state"] == {"joy": 25}
        assert get_shared_brain_snapshot(second, "u")["affective_history"][0]["state"] == {"joy": 25}
    finally:
        second.close()
