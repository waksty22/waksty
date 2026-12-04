"""Tests for durable, evidence-gated cognitive-cycle state."""
from __future__ import annotations

import sqlite3

import pytest

from cognition.cycle import (
    CYCLE_STAGES,
    cognitive_cycle_storage_enabled,
    record_completed_cognitive_cycle,
    advance_cognitive_cycle,
    begin_cognitive_cycle,
    fail_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
)


def _db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognitive_cycle_tables(db)
    return db


def test_cycle_requires_ordered_stages_and_evidence():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "chat:turn-1")
    with pytest.raises(ValueError):
        advance_cognitive_cycle(db, "creator", run["id"], "memory", {"source": "x"})
    with pytest.raises(ValueError):
        advance_cognitive_cycle(db, "creator", run["id"], "perception", {})
    run = advance_cognitive_cycle(
        db, "creator", run["id"], "perception",
        {"operation": "frame_received", "record_id": 12},
    )
    assert run["current_stage"] == "perception"
    assert run["status"] == "running"


def test_cycle_retry_is_idempotent_but_conflicting_evidence_is_rejected():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "turn-2")
    evidence = {"operation": "memory_retrieval", "count": 2}
    first = advance_cognitive_cycle(db, "creator", run["id"], "perception",
                                    {"operation": "observation_saved", "id": 4})
    second = advance_cognitive_cycle(db, "creator", run["id"], "memory", evidence)
    retry = advance_cognitive_cycle(db, "creator", run["id"], "memory", evidence)
    assert retry["current_stage"] == second["current_stage"] == "memory"
    assert len(get_cognitive_cycle(db, "creator", run["id"])["events"]) == 2
    with pytest.raises(ValueError):
        advance_cognitive_cycle(
            db, "creator", run["id"], "memory",
            {"operation": "different_result"},
        )


def test_cycle_completes_only_after_all_seven_stages():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "turn-3")
    for stage in CYCLE_STAGES:
        run = advance_cognitive_cycle(
            db, "creator", run["id"], stage,
            {"operation": f"{stage}_completed", "evidence_id": stage},
        )
    assert run["status"] == "completed"
    with pytest.raises(ValueError):
        advance_cognitive_cycle(
            db, "creator", run["id"], "consolidation",
            {"operation": "duplicate"},
        )


def test_failed_cycle_preserves_failure_stage_and_is_user_scoped():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "turn-4")
    run = advance_cognitive_cycle(
        db, "creator", run["id"], "perception",
        {"operation": "observation_saved"},
    )
    failed = fail_cognitive_cycle(db, "creator", run["id"], "memory store unavailable")
    assert failed["status"] == "failed"
    assert failed["failure_stage"] == "perception"
    assert get_cognitive_cycle(db, "another-user", run["id"]) is None
    with pytest.raises(ValueError):
        fail_cognitive_cycle(db, "another-user", run["id"], "wrong owner")


def test_cycle_start_is_idempotent_per_user_and_key():
    db = _db()
    first = begin_cognitive_cycle(db, "creator", "same-turn")
    second = begin_cognitive_cycle(db, "creator", "same-turn")
    other = begin_cognitive_cycle(db, "another-user", "same-turn")
    assert first["id"] == second["id"]
    assert other["id"] != first["id"]


def test_stage_cursor_and_evidence_roll_back_together_on_storage_failure():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "turn-atomic")
    advance_cognitive_cycle(
        db, "creator", run["id"], "perception",
        {"operation": "observation_saved", "id": 9},
    )
    db.execute("""
        CREATE TRIGGER reject_memory_evidence
        BEFORE INSERT ON cognitive_cycle_events
        WHEN NEW.stage = 'memory'
        BEGIN
            SELECT RAISE(ABORT, 'simulated evidence-store failure');
        END;
    """)
    with pytest.raises(sqlite3.IntegrityError):
        advance_cognitive_cycle(
            db, "creator", run["id"], "memory",
            {"operation": "memory_retrieved", "count": 1},
        )
    restored = get_cognitive_cycle(db, "creator", run["id"])
    assert restored["current_stage"] == "perception"
    assert [event["stage"] for event in restored["events"]] == ["perception"]

    db.execute("DROP TRIGGER reject_memory_evidence")
    resumed = advance_cognitive_cycle(
        db, "creator", run["id"], "memory",
        {"operation": "memory_retrieved", "count": 1},
    )
    assert resumed["current_stage"] == "memory"
    assert [event["stage"] for event in get_cognitive_cycle(db, "creator", run["id"])["events"]] == [
        "perception", "memory"
    ]



@pytest.mark.parametrize(
    "evidence",
    [
        {"confidence": float("nan")},
        {"confidence": float("inf")},
        {"nested": [float("-inf")]},
        {1: "numeric key"},
        {"unsupported": object()},
    ],
)
def test_cycle_rejects_non_strict_json_evidence(evidence):
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "strict-json")
    with pytest.raises(ValueError):
        advance_cognitive_cycle(db, "creator", run["id"], "perception", evidence)
    state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["current_stage"] == ""
    assert state["events"] == []


def test_cycle_accepts_nested_strict_json_evidence_and_normalizes_keys():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "strict-json-valid")
    advanced = advance_cognitive_cycle(
        db, "creator", run["id"], "perception",
        {"labels": ["observed", "confirmed"], "metadata": {"count": 2, "valid": True}},
    )
    assert advanced["current_stage"] == "perception"
    stored = get_cognitive_cycle(db, "creator", run["id"])["events"][0]["evidence"]
    assert stored == {
        "labels": ["observed", "confirmed"],
        "metadata": {"count": 2, "valid": True},
    }



@pytest.mark.parametrize("container", [list, dict])
def test_cycle_rejects_excessively_nested_evidence_without_mutating_state(container):
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "deeply-nested-evidence")
    evidence = {"nested": None}
    value = None
    for _ in range(1500):
        value = [value] if container is list else {"nested": value}
    evidence["nested"] = value

    with pytest.raises(ValueError, match="too deeply nested"):
        advance_cognitive_cycle(db, "creator", run["id"], "perception", evidence)

    state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["current_stage"] == ""
    assert state["events"] == []
    db.close()


def test_cycle_rejects_python_tuple_instead_of_json_array():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "tuple-is-not-json")
    with pytest.raises(ValueError):
        advance_cognitive_cycle(
            db, "creator", run["id"], "perception",
            {"labels": ("observed", "confirmed")},
        )
    state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["current_stage"] == ""
    assert state["events"] == []



@pytest.mark.parametrize(
    "evidence",
    [
        {"label": "\ud800"},
        {"\udfff": "invalid key"},
        {"nested": ["valid", "\ud800"]},
    ],
)
def test_cycle_rejects_unpaired_unicode_surrogates(evidence):
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "unicode-surrogate")
    with pytest.raises(ValueError, match="Unicode"):
        advance_cognitive_cycle(db, "creator", run["id"], "perception", evidence)
    state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["current_stage"] == ""
    assert state["events"] == []


@pytest.mark.parametrize("invalid_run_id", [True, False, 0, -1, 1.5, "1", None])
def test_cycle_rejects_non_positive_or_non_integer_run_ids(invalid_run_id):
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "strict-run-id")
    with pytest.raises(ValueError, match="positive integer"):
        advance_cognitive_cycle(
            db, "creator", invalid_run_id, "perception",
            {"operation": "observation_saved"},
        )
    with pytest.raises(ValueError, match="positive integer"):
        get_cognitive_cycle(db, "creator", invalid_run_id)
    with pytest.raises(ValueError, match="positive integer"):
        fail_cognitive_cycle(db, "creator", invalid_run_id, "invalid identifier")
    assert get_cognitive_cycle(db, "creator", run["id"])["current_stage"] == ""


@pytest.mark.parametrize("value", [None, "", "0", "true", "yes", " 1", "1 "])
def test_cognitive_cycle_storage_requires_exact_opt_in(value):
    assert cognitive_cycle_storage_enabled(value) is False


def test_cognitive_cycle_storage_accepts_explicit_opt_in():
    assert cognitive_cycle_storage_enabled("1") is True


def test_completed_cycle_requires_all_stage_evidence_in_order():
    db = _db()
    evidence = {
        stage: {"operation": f"{stage}_completed"}
        for stage in CYCLE_STAGES
    }
    run = record_completed_cognitive_cycle(db, "creator", "chat:completed", evidence)
    assert run["status"] == "completed"
    events = get_cognitive_cycle(db, "creator", run["id"])["events"]
    assert [event["stage"] for event in events] == list(CYCLE_STAGES)


def test_completed_cycle_rejects_missing_or_reordered_stage_evidence():
    db = _db()
    evidence = {
        stage: {"operation": f"{stage}_completed"}
        for stage in CYCLE_STAGES
    }
    with pytest.raises(ValueError, match="all cognitive-cycle stages"):
        record_completed_cognitive_cycle(
            db, "creator", "chat:missing",
            {"perception": evidence["perception"]},
        )
    reordered = dict(reversed(list(evidence.items())))
    with pytest.raises(ValueError, match="all cognitive-cycle stages"):
        record_completed_cognitive_cycle(db, "creator", "chat:reordered", reordered)


def test_cycle_refuses_to_resume_a_run_from_another_cycle_version():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "versioned-turn")
    db.execute(
        "UPDATE cognitive_cycle_runs SET cycle_version=? WHERE id=?",
        ("legacy-version", run["id"]),
    )

    with pytest.raises(ValueError, match="version mismatch"):
        begin_cognitive_cycle(db, "creator", "versioned-turn")

    # The incompatible run remains untouched for explicit migration/recovery.
    stored = db.execute(
        "SELECT cycle_version, status, current_stage FROM cognitive_cycle_runs WHERE id=?",
        (run["id"],),
    ).fetchone()
    assert tuple(stored) == ("legacy-version", "running", "")



def test_final_stage_and_completion_status_roll_back_together_on_storage_failure():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "turn-terminal-atomic")
    for stage in CYCLE_STAGES[:-1]:
        run = advance_cognitive_cycle(
            db, "creator", run["id"], stage,
            {"operation": f"{stage}_completed"},
        )

    db.execute("""
        CREATE TRIGGER reject_cycle_completion
        BEFORE UPDATE OF status ON cognitive_cycle_runs
        WHEN NEW.status = 'completed'
        BEGIN
            SELECT RAISE(ABORT, 'simulated terminal-state failure');
        END;
    """)
    with pytest.raises(sqlite3.IntegrityError, match="terminal-state failure"):
        advance_cognitive_cycle(
            db, "creator", run["id"], "consolidation",
            {"operation": "consolidation_completed"},
        )

    restored = get_cognitive_cycle(db, "creator", run["id"])
    assert restored["status"] == "running"
    assert restored["current_stage"] == "action"
    assert [event["stage"] for event in restored["events"]] == list(CYCLE_STAGES[:-1])

    db.execute("DROP TRIGGER reject_cycle_completion")
    completed = advance_cognitive_cycle(
        db, "creator", run["id"], "consolidation",
        {"operation": "consolidation_completed"},
    )
    assert completed["status"] == "completed"
    assert completed["current_stage"] == "consolidation"
    assert [event["stage"] for event in get_cognitive_cycle(db, "creator", run["id"])["events"]] == list(CYCLE_STAGES)



def test_completed_cycle_recovers_after_interruption_between_persisted_stages(monkeypatch):
    import cognition.cycle as cycle_module

    db = _db()
    evidence = {
        stage: {"operation": f"{stage}_completed", "evidence_id": stage}
        for stage in CYCLE_STAGES
    }
    original_advance = cycle_module.advance_cognitive_cycle
    calls = {"count": 0}

    def interrupt_before_reasoning(db_arg, user_id, run_id, stage, stage_evidence):
        calls["count"] += 1
        if calls["count"] == 3:
            raise RuntimeError("simulated process interruption")
        return original_advance(db_arg, user_id, run_id, stage, stage_evidence)

    monkeypatch.setattr(cycle_module, "advance_cognitive_cycle", interrupt_before_reasoning)
    with pytest.raises(RuntimeError, match="process interruption"):
        cycle_module.record_completed_cognitive_cycle(
            db, "creator", "chat:restart-recovery", evidence
        )

    # Simulate the durable boundary before a process restart.
    db.commit()
    interrupted = db.execute(
        "SELECT id, status, current_stage FROM cognitive_cycle_runs "
        "WHERE user_id=? AND idempotency_key=?",
        ("creator", "chat:restart-recovery"),
    ).fetchone()
    assert tuple(interrupted)[1:] == ("running", "memory")
    assert [
        event["stage"]
        for event in get_cognitive_cycle(db, "creator", interrupted["id"])["events"]
    ] == list(CYCLE_STAGES[:2])

    monkeypatch.setattr(cycle_module, "advance_cognitive_cycle", original_advance)
    resumed = cycle_module.record_completed_cognitive_cycle(
        db, "creator", "chat:restart-recovery", evidence
    )
    assert resumed["status"] == "completed"
    recovered = get_cognitive_cycle(db, "creator", resumed["id"])
    assert [event["stage"] for event in recovered["events"]] == list(CYCLE_STAGES)
    assert [event["evidence"] for event in recovered["events"]] == [
        evidence[stage] for stage in CYCLE_STAGES
    ]


def test_completed_cycle_restart_rejects_changed_already_persisted_evidence():
    db = _db()
    evidence = {
        stage: {"operation": f"{stage}_completed"}
        for stage in CYCLE_STAGES
    }
    run = begin_cognitive_cycle(db, "creator", "chat:restart-conflict")
    for stage in CYCLE_STAGES[:2]:
        run = advance_cognitive_cycle(db, "creator", run["id"], stage, evidence[stage])

    changed = dict(evidence)
    changed["perception"] = {"operation": "different_observation"}
    with pytest.raises(ValueError, match="already persisted"):
        record_completed_cognitive_cycle(
            db, "creator", "chat:restart-conflict", changed
        )
    state = get_cognitive_cycle(db, "creator", run["id"])
    assert state["status"] == "running"
    assert state["current_stage"] == "memory"
    assert [event["stage"] for event in state["events"]] == list(CYCLE_STAGES[:2])


@pytest.mark.parametrize(
    "raw_evidence",
    [
        '{"confidence":NaN}',
        '{"confidence":Infinity}',
        '[]',
        'not-json',
        r'{"label":"\\ud800"}',
    ],
)
def test_cycle_rejects_corrupt_persisted_evidence_without_returning_it(raw_evidence):
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "corrupt-persisted-evidence")
    advance_cognitive_cycle(
        db, "creator", run["id"], "perception", {"operation": "saved"}
    )
    db.execute(
        "UPDATE cognitive_cycle_events SET evidence_json=? WHERE run_id=? AND stage='perception'",
        (raw_evidence, run["id"]),
    )

    with pytest.raises(ValueError, match="Persisted cognitive-cycle evidence is invalid"):
        get_cognitive_cycle(db, "creator", run["id"])
    db.close()


def test_cycle_rejects_oversized_persisted_evidence_before_decoding():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "oversized-persisted-evidence")
    advance_cognitive_cycle(
        db, "creator", run["id"], "perception", {"operation": "saved"}
    )
    oversized = '{"value":"' + ('x' * 8100) + '"}'
    db.execute(
        "UPDATE cognitive_cycle_events SET evidence_json=? WHERE run_id=? AND stage='perception'",
        (oversized, run["id"]),
    )

    with pytest.raises(ValueError, match="Persisted cognitive-cycle evidence is invalid"):
        get_cognitive_cycle(db, "creator", run["id"])
    db.close()


def test_cycle_rejects_deeply_nested_persisted_evidence():
    db = _db()
    run = begin_cognitive_cycle(db, "creator", "deep-persisted-evidence")
    advance_cognitive_cycle(
        db, "creator", run["id"], "perception", {"operation": "saved"}
    )
    nested = '{"value":' + ('[' * 1500) + '0' + (']' * 1500) + '}'
    db.execute(
        "UPDATE cognitive_cycle_events SET evidence_json=? WHERE run_id=? AND stage='perception'",
        (nested, run["id"]),
    )

    with pytest.raises(ValueError, match="Persisted cognitive-cycle evidence is invalid"):
        get_cognitive_cycle(db, "creator", run["id"])
    db.close()
