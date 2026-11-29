"""Recovery guarantees for the all-stages cognitive-cycle helper."""
from __future__ import annotations

import sqlite3

import pytest

from cognition.cycle import (
    CYCLE_STAGES,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
    record_completed_cognitive_cycle,
)


def _db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognitive_cycle_tables(db)
    return db


def _evidence():
    return {
        stage: {"operation": f"{stage}_completed", "proof": stage}
        for stage in CYCLE_STAGES
    }


def test_batch_helper_resumes_after_late_stage_evidence_rejection():
    db = _db()
    evidence = _evidence()
    invalid = dict(evidence)
    invalid["decision"] = {"unsupported": object()}

    with pytest.raises(ValueError, match="not JSON-compatible"):
        record_completed_cognitive_cycle(
            db, "creator", "batch-resume", invalid
        )

    run = db.execute(
        "SELECT id FROM cognitive_cycle_runs WHERE user_id=? AND idempotency_key=?",
        ("creator", "batch-resume"),
    ).fetchone()
    assert run is not None
    partial = get_cognitive_cycle(db, "creator", run["id"])
    assert partial["status"] == "running"
    assert [event["stage"] for event in partial["events"]] == list(CYCLE_STAGES[:4])

    completed = record_completed_cognitive_cycle(
        db, "creator", "batch-resume", evidence
    )
    final = get_cognitive_cycle(db, "creator", run["id"])
    assert completed["status"] == "completed"
    assert final["status"] == "completed"
    assert [event["stage"] for event in final["events"]] == list(CYCLE_STAGES)
    assert len(final["events"]) == len(CYCLE_STAGES)
    db.close()


def test_replaying_completed_batch_is_idempotent():
    db = _db()
    evidence = _evidence()

    first = record_completed_cognitive_cycle(
        db, "creator", "batch-complete-replay", evidence
    )
    second = record_completed_cognitive_cycle(
        db, "creator", "batch-complete-replay", evidence
    )

    assert first["id"] == second["id"]
    assert second["status"] == "completed"
    final = get_cognitive_cycle(db, "creator", first["id"])
    assert [event["stage"] for event in final["events"]] == list(CYCLE_STAGES)
    assert len(final["events"]) == len(CYCLE_STAGES)
    db.close()


def test_completed_batch_replay_rejects_changed_persisted_evidence():
    db = _db()
    evidence = _evidence()
    record_completed_cognitive_cycle(
        db, "creator", "batch-conflicting-replay", evidence
    )
    changed = _evidence()
    changed["memory"] = {"operation": "different_memory_result"}

    with pytest.raises(ValueError, match="differs from the already persisted"):
        record_completed_cognitive_cycle(
            db, "creator", "batch-conflicting-replay", changed
        )

    run = db.execute(
        "SELECT id FROM cognitive_cycle_runs WHERE user_id=? AND idempotency_key=?",
        ("creator", "batch-conflicting-replay"),
    ).fetchone()
    final = get_cognitive_cycle(db, "creator", run["id"])
    assert final["status"] == "completed"
    assert len(final["events"]) == len(CYCLE_STAGES)
    assert final["events"][1]["evidence"]["operation"] == "memory_completed"
    db.close()
