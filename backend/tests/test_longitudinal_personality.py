"""Synthetic dated histories exercise the software; never a human acceptance."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from cognition.development import (
    init_development_tables, longitudinal_disposition, suggested_initiative,
)
from learning.causal_learning import init_causal_learning_tables, record_observation

NOW = datetime(2026, 12, 17, 18, tzinfo=timezone.utc)
CURIOUS = {"curiosity": 80, "fear": 20}
CAUTIOUS = {"curiosity": 20, "fear": 80}


def insert(db, days_ago, state=CURIOUS, *, user="owner", now=NOW, timestamp=None):
    stamp = timestamp if timestamp is not None else (now - timedelta(days=days_ago)).isoformat()
    return db.execute(
        "INSERT INTO affective_history(user_id,source,event_label,state_json,created_at) VALUES(?,?,?,?,?)",
        (user, "synthetic-test", "fixture", json.dumps(state), stamp),
    ).lastrowid


@pytest.fixture(params=["sqlite", "libsql"])
def connect(tmp_path, request):
    path = str(tmp_path / "history.sqlite3")
    def factory():
        if request.param == "libsql":
            from storage.libsql_adapter import adapt_libsql_connection
            return adapt_libsql_connection(pytest.importorskip("libsql").connect(database=path))
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db
    db = factory()
    init_development_tables(db)
    init_causal_learning_tables(db)
    db.commit()
    db.close()
    return factory


def test_one_intensive_session_is_not_personality(connect):
    db = connect()
    try:
        for _ in range(100):
            insert(db, 0)
        for day in (14, 11, 8, 5, 2, 0):
            insert(db, day, user="other")
        profile = longitudinal_disposition(db, "owner", now=NOW)
        assert profile["observed_days"] == 1
        assert profile["tendency"] == "undetermined"
        assert len(profile["daily_evidence"][0]["evidence_ids"]) == 12
        assert longitudinal_disposition(db, "other", now=NOW)["tendency"] == "curious"
    finally:
        db.close()


def test_stability_and_reversible_daily_votes_across_reopens(connect):
    db = connect()
    for day in (23, 19, 15, 11, 7, 3):
        insert(db, day)
    db.commit()
    initial = longitudinal_disposition(db, "owner", now=NOW)
    assert initial["span_days"] == 20 and initial["observed_days"] == 6
    assert initial["sufficient_evidence"] and initial["tendency"] == "curious"
    db.close()
    db = connect()
    assert longitudinal_disposition(db, "owner", now=NOW) == initial
    for _ in range(50):
        insert(db, 0, CAUTIOUS)
    db.commit()
    after_burst = longitudinal_disposition(db, "owner", now=NOW)
    assert after_burst["tendency"] == "curious" and after_burst["observed_days"] == 7
    # A true change in the *dated fixture*, unlike another burst, can become
    # the majority over successive days and older evidence can leave the window.
    later = NOW + timedelta(days=16)
    for day in (14, 11, 8, 5, 2, 0):
        insert(db, day, CAUTIOUS, now=later)
    db.commit()
    changed = longitudinal_disposition(db, "owner", now=later)
    assert changed["tendency"] == "cautious" and changed["sufficient_evidence"]
    assert changed["permanent_trait"] is False
    db.close()
    db = connect()
    try:
        assert longitudinal_disposition(db, "owner", now=later) == changed
        expired = longitudinal_disposition(db, "owner", now=later + timedelta(days=8))
        assert expired["tendency"] == "undetermined" and not expired["sufficient_evidence"]
    finally:
        db.close()


def test_invalid_missing_future_and_non_utc_evidence_cannot_add_days(connect):
    db = connect()
    try:
        for day in (14, 11, 8, 0):
            insert(db, day)
        insert(db, 5, {"fear": 100})
        insert(db, 4, {"curiosity": True, "fear": 0})
        insert(db, 3, timestamp="2026-12-14T12:00:00")
        insert(db, 2, timestamp="2026-12-15T12:00:00+01:00")
        insert(db, 1, timestamp="2026-12-16T99:00:00+00:00")
        insert(db, -1)
        insert(db, 28)
        insert(db, 0, timestamp="2026-12-17T23:59:59+00:00")
        db.execute("INSERT INTO affective_history(user_id,source,event_label,state_json,created_at) VALUES(?,?,?,?,?)",
                   ("owner", "test", "fixture", '{"curiosity":80,"curiosity":0,"fear":20}', "2026-12-12T10:00:00Z"))
        before = db.execute("SELECT count(*) FROM affective_history").fetchone()[0]
        got = longitudinal_disposition(db, "owner", now=NOW)
        assert got["observed_days"] == 4
        assert sum(len(day["evidence_ids"]) for day in got["daily_evidence"]) == 4
        assert got["tendency"] == "undetermined"
        assert db.execute("SELECT count(*) FROM affective_history").fetchone()[0] == before
    finally:
        db.close()


def test_sparse_or_stale_days_do_not_establish_a_tendency(connect):
    db = connect()
    try:
        for day in (5, 4, 3, 2, 1, 0):
            insert(db, day)
        assert longitudinal_disposition(db, "owner", now=NOW)["tendency"] == "undetermined"
        for day in (23, 21, 19, 17, 15, 9):
            insert(db, day, user="other")
        assert longitudinal_disposition(db, "other", now=NOW)["tendency"] == "undetermined"
    finally:
        db.close()


def test_conflicting_recent_and_longitudinal_initiative_abstains(connect):
    db = connect()
    now = datetime.now(timezone.utc)
    try:
        source = record_observation(db, "owner", "Couleur du cube", "Bleu")
        for day in (20, 17, 14, 11, 8, 5, 2):
            insert(db, day, now=now)
        confirmed = suggested_initiative(db, "owner")
        assert confirmed["initiative_basis"] == "longitudinal_confirmed"
        assert confirmed["question"]["source_id"] == source["id"]
        for _ in range(12):
            insert(db, 0, CAUTIOUS, now=now)
        conflicting = suggested_initiative(db, "owner")
        assert conflicting["disposition"]["tendency"] == "cautious"
        assert conflicting["longitudinal_disposition"]["tendency"] == "curious"
        assert conflicting["initiative_basis"] == "conflicting_or_mixed_evidence"
        assert conflicting["question"] is None
        assert conflicting["read_only"] and conflicting["requires_supervisor_approval"]
    finally:
        db.close()


def test_daily_mixed_evidence_is_not_a_stable_direction(connect):
    db = connect()
    try:
        for day in (20, 16, 12, 8, 4, 0):
            insert(db, day)
            insert(db, day, CAUTIOUS)
        profile = longitudinal_disposition(db, "owner", now=NOW)
        assert profile["sufficient_evidence"]
        assert profile["tendency"] == "mixed"
        assert all(day["tendency"] == "mixed" for day in profile["daily_evidence"])
    finally:
        db.close()


def test_longitudinal_profile_is_one_read_and_never_mutates_history(connect):
    db = connect()
    try:
        for day in (20, 16, 12, 8, 4, 0):
            insert(db, day)
        class ReadOnlySpy:
            calls = 0
            def execute(self, query, parameters):
                assert query.strip().startswith("WITH daily_samples AS (")
                self.calls += 1
                return db.execute(query, parameters)
        spy = ReadOnlySpy()
        assert longitudinal_disposition(spy, "owner", now=NOW)["tendency"] == "curious"
        assert spy.calls == 1
    finally:
        db.close()
