"""Strict JSON validation for goal-linked supervised skill assessments."""
import json
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from learning.personal_goals import list_goal_skill_assessments


def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE goals (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL
        );
        CREATE TABLE goal_steps (
            id INTEGER PRIMARY KEY,
            goal_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            evidence TEXT NOT NULL
        );
        CREATE TABLE competency_tests (
            id INTEGER PRIMARY KEY,
            user_id TEXT NOT NULL,
            test_name TEXT NOT NULL,
            passed INTEGER NOT NULL,
            score REAL NOT NULL,
            tested_at TEXT NOT NULL,
            details TEXT NOT NULL
        );
        INSERT INTO goals(id, user_id) VALUES (1, 'creator');
        INSERT INTO goal_steps(id, goal_id, status, evidence)
            VALUES (1, 1, 'completed', 'Preuve de réalisation');
        """
    )
    return db


def _details():
    return {
        "goal_id": 1,
        "goal_step_id": 1,
        "source": "supervised_assessment",
        "supervisor_approved": True,
        "evidence": "Preuve supervisée suffisamment détaillée.",
    }


def _insert(db, details, row_id):
    db.execute(
        """INSERT INTO competency_tests
           (id, user_id, test_name, passed, score, tested_at, details)
           VALUES (?, 'creator', 'mots:vocabulaire', 1, 95,
                   '2026-12-02T10:00:00Z', ?)""",
        (row_id, details),
    )


def test_goal_assessment_listing_ignores_non_strict_or_corrupt_details():
    db = make_db()
    valid = json.dumps(_details())
    _insert(db, valid, 1)
    _insert(db, "", 2)
    _insert(db, "{broken", 3)
    _insert(db, json.dumps({**_details(), "extra": float("nan")}), 4)
    _insert(db, json.dumps({**_details(), "extra": float("inf")}), 5)
    nested = _details()
    for _ in range(1200):
        nested = {"nested": nested}
    try:
        nested_json = json.dumps(nested)
    except RecursionError:
        nested_json = '{"nested":' * 1200 + "0" + "}" * 1200
    _insert(db, nested_json, 6)
    oversized = json.dumps({**_details(), "padding": "x" * 40000})
    _insert(db, oversized, 7)

    result = list_goal_skill_assessments(db, "creator", 1)
    assert len(result) == 1
    assert result[0]["test_name"] == "mots:vocabulaire"
    assert result[0]["passed"] is True
    assert result[0]["goal_step_id"] == 1
    db.close()


def test_goal_assessment_listing_does_not_replace_empty_corrupt_details():
    db = make_db()
    _insert(db, "", 1)
    assert list_goal_skill_assessments(db, "creator", 1) == []
    stored = db.execute(
        "SELECT details FROM competency_tests WHERE id=1"
    ).fetchone()["details"]
    assert stored == ""
    db.close()


def test_ambiguous_evidence_is_never_treated_as_approved():
    db = make_db()
    raw = json.dumps(_details())
    _insert(db, '{"supervisor_approved":false,' + raw[1:], 1)
    _insert(db, '{"goal_id":2,' + raw[1:], 2)
    _insert(db, json.dumps({**_details(), "evidence": "\ud800"}), 3)
    _insert(db, json.dumps({**_details(), "goal_step_id": 2**65}), 4)
    assert list_goal_skill_assessments(db, "creator", 1) == []
    db.close()
