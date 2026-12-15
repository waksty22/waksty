"""Durable, evidence-gated state for Chappie's cognitive-cycle orchestrator.

This module deliberately records orchestration state only. It does not claim
that a cognitive stage ran: callers must advance a stage only after its real
operation has succeeded and provide a non-empty evidence envelope.
"""
from __future__ import annotations

import json
import math
from typing import Any

from storage.learning_transaction import learning_transaction

CYCLE_VERSION = "1"
CYCLE_STAGES = (
    "perception",
    "memory",
    "learning",
    "reasoning",
    "decision",
    "action",
    "consolidation",
)
MAX_USER_ID_LENGTH = 256
MAX_KEY_LENGTH = 160
MAX_EVIDENCE_CHARS = 8000


def _required_text(value: Any, label: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text.")
    value = value.strip()
    if not value or len(value) > maximum:
        raise ValueError(f"{label} is empty or too long.")
    return value


def cognitive_cycle_storage_enabled(value: str | None) -> bool:
    """Require an explicit opt-in before creating cognitive-cycle tables."""
    return value == "1"


def _required_run_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value < 2**63:
        raise ValueError("run_id must be a positive integer.")
    return value


def _json_object(value: Any) -> str:
    """Serialize strict JSON evidence; reject values JSON cannot represent."""
    if not isinstance(value, dict) or not value:
        raise ValueError("A non-empty evidence object is required.")

    def validate_string(item: str) -> None:
        # Lone UTF-16 surrogates are not Unicode scalar values and cannot be
        # safely encoded by SQLite drivers or interoperably consumed as JSON.
        if any(0xD800 <= ord(char) <= 0xDFFF for char in item):
            raise ValueError("Evidence strings must contain valid Unicode.")

    def validate(item: Any) -> None:
        if isinstance(item, dict):
            if any(not isinstance(key, str) for key in item):
                raise ValueError("Evidence object keys must be strings.")
            for key, nested in item.items():
                validate_string(key)
                validate(nested)
        elif isinstance(item, list):
            for nested in item:
                validate(nested)
        elif isinstance(item, str):
            validate_string(item)
        elif isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("Evidence numbers must be finite.")
        elif item is None or isinstance(item, (str, int, bool)):
            return
        else:
            raise ValueError("Evidence contains a value that is not JSON-compatible.")

    # Keep deliberate validation errors (including invalid Unicode) distinct
    # from serializer failures so callers receive the actionable reason.
    try:
        validate(value)
    except RecursionError as exc:
        raise ValueError("Evidence object is too deeply nested.") from exc
    try:
        encoded = json.dumps(
            value, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("Evidence must be a strict JSON object.") from exc
    if len(encoded) > MAX_EVIDENCE_CHARS:
        raise ValueError("Evidence object is too large.")
    return encoded


def _parse_persisted_evidence(raw: Any) -> dict[str, Any]:
    """Decode bounded, strict JSON evidence from the durable cycle journal."""
    if not isinstance(raw, str) or not raw or len(raw) > MAX_EVIDENCE_CHARS:
        raise ValueError("Persisted cognitive-cycle evidence is invalid.")

    def reject_constant(value: str) -> None:
        raise ValueError(f"Non-standard JSON constant: {value}")

    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate evidence JSON key.")
            result[key] = value
        return result

    try:
        parsed = json.loads(
            raw, parse_constant=reject_constant,
            object_pairs_hook=reject_duplicate_keys,
        )
        # Reuse the write-side validator: persisted evidence must remain a
        # bounded, non-empty object with finite numbers and valid Unicode.
        _json_object(parsed)
    except (TypeError, ValueError, RecursionError, OverflowError) as exc:
        raise ValueError("Persisted cognitive-cycle evidence is invalid.") from exc
    return parsed

def init_cognitive_cycle_tables(db) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cognitive_cycle_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            cycle_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('running','failed','completed')),
            current_stage TEXT NOT NULL DEFAULT '',
            failure_stage TEXT NOT NULL DEFAULT '',
            failure_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, idempotency_key)
        );
        CREATE INDEX IF NOT EXISTS idx_cognitive_cycle_user
            ON cognitive_cycle_runs(user_id, id DESC);
        CREATE TABLE IF NOT EXISTS cognitive_cycle_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL REFERENCES cognitive_cycle_runs(id) ON DELETE CASCADE,
            user_id TEXT NOT NULL,
            stage TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(run_id, stage)
        );
        CREATE INDEX IF NOT EXISTS idx_cognitive_cycle_events_run
            ON cognitive_cycle_events(run_id, id ASC);
    """)


def begin_cognitive_cycle(db, user_id: str, idempotency_key: str) -> dict[str, Any]:
    user_id = _required_text(user_id, "user_id", MAX_USER_ID_LENGTH)
    key = _required_text(idempotency_key, "idempotency_key", MAX_KEY_LENGTH)
    db.execute(
        """INSERT OR IGNORE INTO cognitive_cycle_runs
        (user_id, idempotency_key, cycle_version, status)
        VALUES (?, ?, ?, 'running')""",
        (user_id, key, CYCLE_VERSION),
    )
    row = db.execute(
        """SELECT * FROM cognitive_cycle_runs
        WHERE user_id=? AND idempotency_key=?""",
        (user_id, key),
    ).fetchone()
    if row is None:
        raise RuntimeError("Cognitive cycle could not be created or loaded.")
    if row["cycle_version"] != CYCLE_VERSION:
        # Never resume an older journal with a newer stage contract. Mixing
        # evidence from two orchestrator versions would make the run appear
        # complete without proving that every stage used the same semantics.
        raise ValueError(
            "Cognitive cycle version mismatch; the existing run cannot be resumed."
        )
    return dict(row)


def advance_cognitive_cycle(
    db,
    user_id: str,
    run_id: int,
    stage: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    user_id = _required_text(user_id, "user_id", MAX_USER_ID_LENGTH)
    run_id = _required_run_id(run_id)
    if stage not in CYCLE_STAGES:
        raise ValueError("Unknown cognitive-cycle stage.")
    evidence_json = _json_object(evidence)
    # Use the same validated cursor for the transition and its write guard.
    row = get_cognitive_cycle(db, user_id, run_id)
    if row is None:
        raise ValueError("Cognitive cycle not found.")
    row.pop("events")
    if row["status"] != "running":
        raise ValueError("Only a running cognitive cycle can advance.")
    current = row["current_stage"]
    expected_index = 0 if not current else CYCLE_STAGES.index(current) + 1
    if expected_index >= len(CYCLE_STAGES) or CYCLE_STAGES[expected_index] != stage:
        # A retry of the exact same persisted stage is idempotent only when
        # its evidence is byte-for-byte identical.
        existing = db.execute(
            "SELECT evidence_json FROM cognitive_cycle_events WHERE run_id=? AND stage=?",
            (run_id, stage),
        ).fetchone()
        if existing is not None and existing["evidence_json"] == evidence_json and current == stage:
            return dict(row)
        raise ValueError("Cognitive-cycle stages must advance exactly once and in order.")
    # Keep the stage cursor, evidence event, and terminal status in one
    # transaction even when the caller uses an autocommit connection.
    with learning_transaction(db):
        cursor = db.execute(
            """UPDATE cognitive_cycle_runs SET current_stage=?, updated_at=CURRENT_TIMESTAMP
            WHERE id=? AND user_id=? AND status='running' AND current_stage=? AND cycle_version=?""",
            (stage, run_id, user_id, current, CYCLE_VERSION),
        )
        if cursor.rowcount != 1:
            raise ValueError("Cognitive cycle changed concurrently; reload before advancing.")
        event = db.execute(
            """INSERT INTO cognitive_cycle_events(run_id,user_id,stage,evidence_json)
            VALUES(?,?,?,?)""",
            (run_id, user_id, stage, evidence_json),
        )
        if event.rowcount != 1:
            raise ValueError("Cognitive-cycle event write is incomplete.")
        if stage == CYCLE_STAGES[-1]:
            completed = db.execute(
                """UPDATE cognitive_cycle_runs SET status='completed',
                updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?
                AND status='running' AND current_stage=?""",
                (run_id, user_id, stage),
            )
            if completed.rowcount != 1:
                raise ValueError("Cognitive cycle changed before completion.")
        updated = db.execute(
            "SELECT * FROM cognitive_cycle_runs WHERE id=? AND user_id=?",
            (run_id, user_id),
        ).fetchone()
        return dict(updated)


def fail_cognitive_cycle(
    db, user_id: str, run_id: int, reason: str
) -> dict[str, Any]:
    user_id = _required_text(user_id, "user_id", MAX_USER_ID_LENGTH)
    run_id = _required_run_id(run_id)
    reason = _required_text(reason, "reason", 1000)
    row = get_cognitive_cycle(db, user_id, run_id)
    if row is None or row["status"] != "running":
        raise ValueError("Only an active cycle owned by this user can fail.")
    cursor = db.execute(
        """UPDATE cognitive_cycle_runs SET status='failed',
        failure_stage=current_stage, failure_reason=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=? AND user_id=? AND status='running' AND cycle_version=? AND current_stage=?""",
        (reason, run_id, user_id, CYCLE_VERSION, row["current_stage"]),
    )
    if cursor.rowcount != 1:
        raise ValueError("Only an active cycle owned by this user can fail.")
    return dict(db.execute(
        "SELECT * FROM cognitive_cycle_runs WHERE id=? AND user_id=?",
        (run_id, user_id),
    ).fetchone())


def get_cognitive_cycle(db, user_id: str, run_id: int) -> dict[str, Any] | None:
    user_id = _required_text(user_id, "user_id", MAX_USER_ID_LENGTH)
    run_id = _required_run_id(run_id)
    row = db.execute(
        "SELECT * FROM cognitive_cycle_runs WHERE id=? AND user_id=?",
        (run_id, user_id),
    ).fetchone()
    if row is None:
        return None
    result = dict(row)
    if result["cycle_version"] != CYCLE_VERSION:
        raise ValueError("Persisted cognitive-cycle version mismatch.")
    events = db.execute(
        """SELECT stage,evidence_json,created_at,user_id FROM cognitive_cycle_events
        WHERE run_id=? ORDER BY id ASC LIMIT ?""",
        (run_id, len(CYCLE_STAGES) + 1),
    ).fetchall()
    result["events"] = []
    for index, event in enumerate(events):
        item = dict(event)
        if item.pop("user_id") != user_id:
            raise ValueError("Persisted cognitive-cycle event owner is inconsistent.")
        # A corrupt or partially rewritten journal must never be treated as
        # a valid cognitive history by a later Chat/Live retry.
        if index >= len(CYCLE_STAGES) or item["stage"] != CYCLE_STAGES[index]:
            raise ValueError("Persisted cognitive-cycle stage sequence is invalid.")
        item["evidence"] = _parse_persisted_evidence(item.pop("evidence_json"))
        result["events"].append(item)
    expected_stage = result["events"][-1]["stage"] if result["events"] else ""
    if result["current_stage"] != expected_stage:
        raise ValueError("Persisted cognitive-cycle stage cursor is inconsistent.")
    if result["status"] not in ("running", "failed", "completed"):
        raise ValueError("Persisted cognitive-cycle status is invalid.")
    if result["status"] != "completed" and expected_stage == CYCLE_STAGES[-1]:
        raise ValueError("Only a completed cognitive cycle may contain the terminal stage.")
    if result["status"] == "running" and (result["failure_stage"] or result["failure_reason"]):
        raise ValueError("Running cognitive cycle has unexpected failure metadata.")
    if result["status"] == "completed" and (result["failure_stage"] or result["failure_reason"]):
        raise ValueError("Completed cognitive cycle has unexpected failure metadata.")
    if result["status"] == "completed" and len(result["events"]) != len(CYCLE_STAGES):
        raise ValueError("Completed cognitive cycle is missing stage evidence.")
    if result["status"] == "completed" and result["current_stage"] != CYCLE_STAGES[-1]:
        raise ValueError("Completed cognitive cycle has an invalid terminal stage.")
    if result["status"] == "failed":
        if (
            result["failure_stage"] != result["current_stage"]
            or not isinstance(result["failure_reason"], str)
            or not result["failure_reason"].strip()
        ):
            raise ValueError("Failed cognitive cycle has inconsistent failure metadata.")
    return result


def _record_remote_cycle(db, user_id: str, key: str, encoded: dict[str, str]) -> dict[str, Any]:
    """Append the missing suffix in one remote transaction after all operations succeeded."""
    with learning_transaction(db):
        run_id = begin_cognitive_cycle(db, user_id, key)["id"]
        run = get_cognitive_cycle(db, user_id, run_id)
        if run is None or run["status"] == "failed":
            raise ValueError("A failed or missing cognitive cycle cannot be resumed.")
        prefix = run.pop("events")
        for event in prefix:
            if _json_object(event["evidence"]) != encoded[event["stage"]]:
                raise ValueError("Evidence differs from the already persisted cognitive-cycle stage.")
        if run["status"] == "completed":
            return run

        missing = CYCLE_STAGES[len(prefix):]
        values = ",".join("(?,?,?,?)" for _ in missing)
        parameters = [
            value for stage in missing for value in (run_id, user_id, stage, encoded[stage])
        ]
        written = db.execute(
            "INSERT INTO cognitive_cycle_events(run_id,user_id,stage,evidence_json) VALUES " + values,
            parameters,
        )
        if written.rowcount != len(missing):
            raise ValueError("Cognitive-cycle event write is incomplete.")
        changed = db.execute(
            """UPDATE cognitive_cycle_runs SET current_stage=?, status='completed',
               updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=? AND cycle_version=?
               AND status='running' AND current_stage=?""",
            (CYCLE_STAGES[-1], run_id, user_id, CYCLE_VERSION, run["current_stage"]),
        )
        if changed.rowcount != 1:
            raise ValueError("Cognitive cycle changed before completion.")
        final = get_cognitive_cycle(db, user_id, run_id)
        if final is None or final["status"] != "completed" or any(
            _json_object(item["evidence"]) != encoded[item["stage"]] for item in final["events"]
        ):
            raise ValueError("Persisted cognitive-cycle evidence changed during completion.")
        final.pop("events")
        return final


def record_completed_cognitive_cycle(
    db, user_id: str, idempotency_key: str,
    evidence_by_stage: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Persist all seven stages after their real operations have succeeded.

    Callers must supply one evidence object per stage. This helper records
    orchestration evidence; it does not execute any cognitive operation.
    """
    if not isinstance(evidence_by_stage, dict) or tuple(evidence_by_stage) != CYCLE_STAGES:
        raise ValueError("Evidence must cover all cognitive-cycle stages in order.")
    # Reject malformed later stages before creating or advancing any journal.
    encoded = {stage: _json_object(proof) for stage, proof in evidence_by_stage.items()}
    user_id = _required_text(user_id, "user_id", MAX_USER_ID_LENGTH)
    if getattr(db, "supports_remote_transactions_only", False):
        return _record_remote_cycle(db, user_id, idempotency_key, encoded)
    run = begin_cognitive_cycle(db, user_id, idempotency_key)
    if run["status"] == "failed":
        raise ValueError("A failed cognitive cycle cannot be resumed.")

    # Existing stage evidence is immutable. A retry may skip an already
    # persisted stage only when the canonical JSON evidence is identical.
    existing_events = {
        event["stage"]: event["evidence"]
        for event in get_cognitive_cycle(db, user_id, run["id"])["events"]
    }
    for stage in CYCLE_STAGES:
        evidence_json = encoded[stage]
        if stage in existing_events:
            if _json_object(existing_events[stage]) != evidence_json:
                raise ValueError(
                    "Evidence differs from the already persisted cognitive-cycle stage."
                )
            continue
        if run["status"] == "completed":
            raise ValueError("Completed cognitive cycle is missing persisted stage evidence.")
        try:
            run = advance_cognitive_cycle(
                db, user_id, run["id"], stage, evidence_by_stage[stage]
            )
        except ValueError:
            # A parallel Chat/Live retry may have persisted this exact stage
            # after our initial event snapshot. Treat only identical durable
            # evidence as success; conflicting or unrelated errors still fail.
            latest = get_cognitive_cycle(db, user_id, run["id"])
            persisted = {
                event["stage"]: event["evidence"]
                for event in latest["events"]
            }
            if stage not in persisted or _json_object(persisted[stage]) != evidence_json:
                raise
            run = latest
    return run
