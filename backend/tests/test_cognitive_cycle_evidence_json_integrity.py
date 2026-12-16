"""Reject ambiguous durable evidence without silently changing a cognitive run."""
import sqlite3
import pytest
from cognition.cycle import (
    begin_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
    advance_cognitive_cycle,
    record_completed_cognitive_cycle,
    CYCLE_STAGES,
    fail_cognitive_cycle,
)


@pytest.mark.parametrize("invalid_json", [
    '{"source":"confirmed","source":"fabricated"}',
    '{"nested":{"status":"confirmed","status":"fabricated"}}',
    '{"value":NaN}',
    '{"value":Infinity}',
    '{"value":{}} trailing',
])
def test_persisted_cycle_evidence_rejects_ambiguous_json(invalid_json):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "strict-evidence")
        advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "confirmed"})
        db.execute(
            "UPDATE cognitive_cycle_events SET evidence_json=? WHERE run_id=? AND stage='perception'",
            (invalid_json, run["id"]),
        )
        with pytest.raises(ValueError, match="Persisted cognitive-cycle evidence is invalid"):
            get_cognitive_cycle(db, "owner", run["id"])
    finally:
        db.close()


def test_valid_nested_cycle_evidence_roundtrips():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "valid-evidence")
        advance_cognitive_cycle(
            db, "owner", run["id"], "perception",
            {"source": "confirmed", "nested": {"status": "observed"}},
        )
        result = get_cognitive_cycle(db, "owner", run["id"])
        assert result["events"][0]["evidence"] == {
            "source": "confirmed", "nested": {"status": "observed"}
        }
    finally:
        db.close()


@pytest.mark.parametrize("corruption", ["wrong_stage", "wrong_cursor", "premature_completion"])
def test_corrupt_cycle_journal_cannot_be_reused(corruption):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "corrupt-journal")
        advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "confirmed"})
        if corruption == "wrong_stage":
            db.execute(
                "UPDATE cognitive_cycle_events SET stage='decision' WHERE run_id=?",
                (run["id"],),
            )
        elif corruption == "wrong_cursor":
            db.execute(
                "UPDATE cognitive_cycle_runs SET current_stage='reasoning' WHERE id=?",
                (run["id"],),
            )
        else:
            db.execute(
                "UPDATE cognitive_cycle_runs SET status='completed' WHERE id=?",
                (run["id"],),
            )
        with pytest.raises(ValueError, match="(sequence|cursor|missing stage evidence)"):
            get_cognitive_cycle(db, "owner", run["id"])
        with pytest.raises(ValueError, match="(sequence|cursor|missing stage evidence)"):
            record_completed_cognitive_cycle(
                db, "owner", "corrupt-journal",
                {stage: {"source": "confirmed"} for stage in CYCLE_STAGES},
            )
    finally:
        db.close()


def test_complete_seven_stage_cycle_remains_readable_and_idempotent():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        evidence = {stage: {"source": stage} for stage in CYCLE_STAGES}
        first = record_completed_cognitive_cycle(db, "owner", "complete-journal", evidence)
        assert first["status"] == "completed"
        journal = get_cognitive_cycle(db, "owner", first["id"])
        assert [event["stage"] for event in journal["events"]] == list(CYCLE_STAGES)
        replay = record_completed_cognitive_cycle(db, "owner", "complete-journal", evidence)
        assert replay["id"] == first["id"]
        assert len(get_cognitive_cycle(db, "owner", first["id"])["events"]) == 7
    finally:
        db.close()


def test_old_cycle_version_cannot_be_read_as_current_journal():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "old-version")
        advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "confirmed"})
        db.execute(
            "UPDATE cognitive_cycle_runs SET cycle_version='obsolete' WHERE id=?",
            (run["id"],),
        )
        with pytest.raises(ValueError, match="version mismatch"):
            get_cognitive_cycle(db, "owner", run["id"])
        with pytest.raises(ValueError, match="version mismatch"):
            record_completed_cognitive_cycle(
                db, "owner", "old-version",
                {stage: {"source": stage} for stage in CYCLE_STAGES},
            )
    finally:
        db.close()


@pytest.mark.parametrize("corruption", ["wrong_failure_stage", "empty_failure_reason"])
def test_failed_cycle_metadata_must_match_durable_cursor(corruption):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "failed-metadata")
        advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "observed"})
        failed = fail_cognitive_cycle(db, "owner", run["id"], "storage interrupted")
        assert failed["status"] == "failed"
        assert get_cognitive_cycle(db, "owner", run["id"])["failure_stage"] == "perception"
        if corruption == "wrong_failure_stage":
            db.execute(
                "UPDATE cognitive_cycle_runs SET failure_stage='reasoning' WHERE id=?",
                (run["id"],),
            )
        else:
            db.execute(
                "UPDATE cognitive_cycle_runs SET failure_reason='' WHERE id=?",
                (run["id"],),
            )
        with pytest.raises(ValueError, match="failure metadata"):
            get_cognitive_cycle(db, "owner", run["id"])
    finally:
        db.close()


def test_failed_cycle_before_first_stage_is_valid():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "failure-before-perception")
        fail_cognitive_cycle(db, "owner", run["id"], "no confirmed input")
        result = get_cognitive_cycle(db, "owner", run["id"])
        assert result["status"] == "failed"
        assert result["failure_stage"] == ""
        assert result["events"] == []
    finally:
        db.close()


@pytest.mark.parametrize("status", ["running", "completed"])
def test_nonfailed_cycle_rejects_stale_failure_metadata(status):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", f"stale-failure-{status}")
        if status == "completed":
            record_completed_cognitive_cycle(
                db, "owner", f"stale-failure-{status}",
                {stage: {"source": stage} for stage in CYCLE_STAGES},
            )
        db.execute(
            "UPDATE cognitive_cycle_runs SET failure_stage='perception', "
            "failure_reason='old failure' WHERE id=?",
            (run["id"],),
        )
        with pytest.raises(ValueError, match="unexpected failure metadata"):
            get_cognitive_cycle(db, "owner", run["id"])
    finally:
        db.close()


@pytest.mark.parametrize("corruption", ["obsolete_version", "invalid_cursor"])
def test_corrupt_cycle_cannot_advance_or_fail(corruption):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", f"corrupt-transition-{corruption}")
        if corruption == "obsolete_version":
            db.execute("UPDATE cognitive_cycle_runs SET cycle_version='obsolete' WHERE id=?", (run["id"],))
        else:
            db.execute("UPDATE cognitive_cycle_runs SET current_stage='unknown' WHERE id=?", (run["id"],))
        before = dict(db.execute("SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)).fetchone())
        with pytest.raises(ValueError):
            advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "observed"})
        with pytest.raises(ValueError, match="version mismatch" if corruption == "obsolete_version" else "cursor"):
            fail_cognitive_cycle(db, "owner", run["id"], "failed")
        after = dict(db.execute("SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)).fetchone())
        assert before == after
        assert db.execute("SELECT COUNT(*) FROM cognitive_cycle_events WHERE run_id=?", (run["id"],)).fetchone()[0] == 0
    finally:
        db.close()


@pytest.mark.parametrize("corruption", ["missing_event", "invalid_evidence", "wrong_event_stage"])
def test_advance_refuses_corrupt_prior_journal_without_mutation(corruption):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", f"prior-journal-{corruption}")
        advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "observed"})
        if corruption == "missing_event":
            db.execute("DELETE FROM cognitive_cycle_events WHERE run_id=?", (run["id"],))
        elif corruption == "invalid_evidence":
            db.execute(
                "UPDATE cognitive_cycle_events SET evidence_json=? WHERE run_id=?",
                ('{"source":"one","source":"two"}', run["id"]),
            )
        else:
            db.execute(
                "UPDATE cognitive_cycle_events SET stage='decision' WHERE run_id=?",
                (run["id"],),
            )
        before_run = dict(db.execute(
            "SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)
        ).fetchone())
        before_events = [
            tuple(row) for row in db.execute(
                "SELECT id,stage,evidence_json FROM cognitive_cycle_events WHERE run_id=?",
                (run["id"],),
            ).fetchall()
        ]
        with pytest.raises(ValueError):
            advance_cognitive_cycle(
                db, "owner", run["id"], "memory", {"source": "observed"}
            )
        with pytest.raises(ValueError):
            fail_cognitive_cycle(db, "owner", run["id"], "cannot mask invalid history")
        assert dict(db.execute(
            "SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)
        ).fetchone()) == before_run
        assert [
            tuple(row) for row in db.execute(
                "SELECT id,stage,evidence_json FROM cognitive_cycle_events WHERE run_id=?",
                (run["id"],),
            ).fetchall()
        ] == before_events
    finally:
        db.close()


@pytest.mark.parametrize("status", ["running", "failed", "invalid"])
def test_terminal_stage_cannot_be_reopened_or_relabelled(status):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        init_cognitive_cycle_tables(db)
        run = record_completed_cognitive_cycle(
            db, "owner", "terminal", {stage: {"source": stage} for stage in CYCLE_STAGES}
        )
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute("UPDATE cognitive_cycle_runs SET status=?", (status,))
        if status == "failed":
            db.execute("UPDATE cognitive_cycle_runs SET failure_stage=current_stage, failure_reason='late'")
        before = db.total_changes
        with pytest.raises(ValueError):
            get_cognitive_cycle(db, "owner", run["id"])
        with pytest.raises(ValueError):
            fail_cognitive_cycle(db, "owner", run["id"], "retry")
        assert db.total_changes == before
    finally:
        db.close()
