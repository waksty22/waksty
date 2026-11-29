"""Failure-boundary rollback and retry tests for every cognitive-cycle stage."""
from __future__ import annotations

import sqlite3

import pytest

from cognition.cycle import (
    CYCLE_STAGES,
    advance_cognitive_cycle,
    begin_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
)


@pytest.mark.parametrize("failed_stage", CYCLE_STAGES)
def test_each_stage_failure_rolls_back_cursor_and_evidence_then_can_retry(failed_stage):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognitive_cycle_tables(db)
    run = begin_cognitive_cycle(db, "creator", f"failure:{failed_stage}")

    failed_index = CYCLE_STAGES.index(failed_stage)
    for stage in CYCLE_STAGES[:failed_index]:
        run = advance_cognitive_cycle(
            db, "creator", run["id"], stage, {"operation": f"{stage}_ok"}
        )

    previous_stage = CYCLE_STAGES[failed_index - 1] if failed_index else ""
    before = get_cognitive_cycle(db, "creator", run["id"])
    trigger_name = f"reject_{failed_stage}_event"
    db.execute(
        f"""
        CREATE TRIGGER {trigger_name}
        BEFORE INSERT ON cognitive_cycle_events
        WHEN NEW.stage = '{failed_stage}'
        BEGIN
            SELECT RAISE(ABORT, 'simulated stage evidence failure');
        END;
        """
    )

    with pytest.raises(sqlite3.IntegrityError, match="simulated stage evidence failure"):
        advance_cognitive_cycle(
            db, "creator", run["id"], failed_stage,
            {"operation": f"{failed_stage}_retryable"},
        )

    after_failure = get_cognitive_cycle(db, "creator", run["id"])
    assert after_failure["current_stage"] == previous_stage
    assert after_failure["status"] == "running"
    assert after_failure["events"] == before["events"]

    db.execute(f"DROP TRIGGER {trigger_name}")
    resumed = advance_cognitive_cycle(
        db, "creator", run["id"], failed_stage,
        {"operation": f"{failed_stage}_retryable"},
    )
    assert resumed["current_stage"] == failed_stage
    final_state = get_cognitive_cycle(db, "creator", run["id"])
    assert [event["stage"] for event in final_state["events"]] == list(
        CYCLE_STAGES[: failed_index + 1]
    )
    if failed_stage == CYCLE_STAGES[-1]:
        assert final_state["status"] == "completed"
    else:
        assert final_state["status"] == "running"
    db.close()
