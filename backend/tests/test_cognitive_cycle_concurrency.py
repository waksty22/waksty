"""Concurrent access guarantees for the durable cognitive-cycle journal."""
from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from cognition.cycle import (
    advance_cognitive_cycle,
    begin_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
    record_completed_cognitive_cycle,
)


def _connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def test_concurrent_cycle_starts_share_one_idempotent_run(tmp_path):
    path = tmp_path / "concurrent-start.sqlite3"
    with _connect(path) as db:
        init_cognitive_cycle_tables(db)
        db.commit()

    barrier = Barrier(8)

    def start(_):
        with _connect(path) as db:
            barrier.wait(timeout=10)
            return begin_cognitive_cycle(db, "creator", "same-live-turn")["id"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        run_ids = list(pool.map(start, range(8)))

    assert len(set(run_ids)) == 1
    with _connect(path) as db:
        rows = db.execute(
            "SELECT COUNT(*) FROM cognitive_cycle_runs "
            "WHERE user_id=? AND idempotency_key=?",
            ("creator", "same-live-turn"),
        ).fetchone()[0]
    assert rows == 1


def test_only_one_concurrent_caller_can_advance_the_same_stage(tmp_path):
    path = tmp_path / "concurrent-advance.sqlite3"
    with _connect(path) as db:
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "creator", "same-chat-turn")
        db.commit()

    barrier = Barrier(8)

    def advance(caller_id):
        with _connect(path) as db:
            barrier.wait(timeout=10)
            try:
                state = advance_cognitive_cycle(
                    db,
                    "creator",
                    run["id"],
                    "perception",
                    {"operation": "observation_saved", "frame": 17, "caller": caller_id},
                )
                return ("advanced", state["current_stage"])
            except ValueError as exc:
                return ("conflict", str(exc))

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(advance, range(8)))

    assert sum(kind == "advanced" for kind, _ in outcomes) == 1
    assert sum(kind == "conflict" for kind, _ in outcomes) == 7

    with _connect(path) as db:
        state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["current_stage"] == "perception"
    assert [event["stage"] for event in state["events"]] == ["perception"]


def test_concurrent_wrapper_retries_with_identical_evidence_converge(tmp_path):
    path = tmp_path / "concurrent-wrapper-retry.sqlite3"
    with _connect(path) as db:
        init_cognitive_cycle_tables(db)
        db.commit()

    evidence = {
        stage: {"operation": f"{stage}_completed", "evidence_id": stage}
        for stage in (
            "perception", "memory", "learning", "reasoning",
            "decision", "action", "consolidation",
        )
    }
    barrier = Barrier(8)

    def record(_):
        with _connect(path) as db:
            barrier.wait(timeout=10)
            state = record_completed_cognitive_cycle(
                db, "creator", "same-chat-live-turn", evidence
            )
            return state["id"], state["status"], state["current_stage"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(record, range(8)))

    assert len({run_id for run_id, _, _ in outcomes}) == 1
    assert all(status == "completed" for _, status, _ in outcomes)
    assert all(stage == "consolidation" for _, _, stage in outcomes)

    with _connect(path) as db:
        state = get_cognitive_cycle(db, "creator", outcomes[0][0])
    assert state["status"] == "completed"
    assert [event["stage"] for event in state["events"]] == [
        "perception", "memory", "learning", "reasoning",
        "decision", "action", "consolidation",
    ]
    assert [event["evidence"] for event in state["events"]] == list(evidence.values())
