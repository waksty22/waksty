"""Idempotent replay and terminal-state guarantees for cognitive cycles."""
from __future__ import annotations

import sqlite3

import pytest

from cognition.cycle import (
    advance_cognitive_cycle,
    begin_cognitive_cycle,
    fail_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
)


def _database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognitive_cycle_tables(db)
    return db


def test_exact_stage_replay_is_idempotent_and_does_not_duplicate_evidence():
    db = _database()
    run = begin_cognitive_cycle(db, "creator", "same-stage-replay")
    evidence = {"operation": "observation_saved", "sequence": 12}

    first = advance_cognitive_cycle(db, "creator", run["id"], "perception", evidence)
    replay = advance_cognitive_cycle(db, "creator", run["id"], "perception", evidence)

    assert replay["current_stage"] == first["current_stage"] == "perception"
    state = get_cognitive_cycle(db, "creator", run["id"])
    assert len(state["events"]) == 1
    assert state["events"][0]["evidence"] == evidence
    db.close()


def test_same_stage_replay_with_different_evidence_is_rejected():
    db = _database()
    run = begin_cognitive_cycle(db, "creator", "conflicting-stage-replay")
    advance_cognitive_cycle(
        db, "creator", run["id"], "perception",
        {"operation": "observation_saved", "sequence": 12},
    )

    with pytest.raises(ValueError, match="advance exactly once and in order"):
        advance_cognitive_cycle(
            db, "creator", run["id"], "perception",
            {"operation": "observation_saved", "sequence": 13},
        )

    state = get_cognitive_cycle(db, "creator", run["id"])
    assert len(state["events"]) == 1
    assert state["events"][0]["evidence"]["sequence"] == 12
    db.close()


def test_failed_cycle_is_terminal_and_cannot_accept_more_stages():
    db = _database()
    run = begin_cognitive_cycle(db, "creator", "terminal-failure")
    failed = fail_cognitive_cycle(db, "creator", run["id"], "provider unavailable")

    assert failed["status"] == "failed"
    assert failed["failure_stage"] == ""
    with pytest.raises(ValueError, match="Only a running cognitive cycle can advance"):
        advance_cognitive_cycle(
            db, "creator", run["id"], "perception", {"operation": "late_retry"}
        )
    with pytest.raises(ValueError, match="Only an active cycle owned by this user can fail"):
        fail_cognitive_cycle(db, "creator", run["id"], "second failure")
    db.close()
