"""Strict input validation for Chappie's cognitive curriculum."""
import sqlite3
import pytest
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from learning.curriculum import (
    init_learning_tables,
    evaluate_competency_test,
    get_competency_test_history,
    update_cognitive_milestones,
)


def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_learning_tables(db)
    return db


def test_competency_score_rejects_coerced_and_non_finite_values():
    db = make_db()
    for score in ("90", True, None, {}, [], float("nan"), float("inf")):
        try:
            evaluate_competency_test(db, "creator", "test", True, score)
            assert False, f"Score invalide accepté: {score!r}"
        except ValueError:
            pass
    assert db.execute("SELECT COUNT(*) FROM competency_tests").fetchone()[0] == 0
    db.close()


def test_competency_maturity_and_user_validation_remain_strict():
    db = make_db()
    for user in (None, "", " ", 7, True, {}, []):
        try:
            get_competency_test_history(db, user)
            assert False, f"Utilisateur invalide accepté: {user!r}"
        except ValueError:
            pass
    for maturity in ("3", True, None, {}, [], float("nan"), float("inf")):
        try:
            from learning.curriculum import update_cognitive_milestones
            update_cognitive_milestones(db, "creator", maturity)
            assert False, f"Maturité invalide acceptée: {maturity!r}"
        except ValueError:
            pass
    db.close()


def test_competency_history_uses_strict_integer_limit():
    db = make_db()
    evaluate_competency_test(db, "creator", "test", True, 90)
    assert len(get_competency_test_history(db, "creator", 1)) == 1
    for limit in (0, -1, True, 1.5, "10", None):
        try:
            get_competency_test_history(db, "creator", limit)
            assert False, f"Limite invalide acceptée: {limit!r}"
        except ValueError:
            pass
    assert len(get_competency_test_history(db, "creator")) == 1
    db.close()



def test_failed_assessments_never_unlock_higher_cognitive_stages():
    db = make_db()
    evaluate_competency_test(db, "creator", "test_echec", False, 95)
    milestones = update_cognitive_milestones(db, "creator", 8.0)
    assert milestones[0]["status"] == "achieved"
    assert all(item["status"] != "achieved" for item in milestones[1:])
    db.close()


def test_previously_achieved_milestone_is_never_revoked():
    db = make_db()
    evaluate_competency_test(db, "creator", "test_reussi", True, 90)
    first = update_cognitive_milestones(db, "creator", 3.0)
    assert first[1]["status"] == "achieved"
    evaluate_competency_test(db, "creator", "test_echec", False, 20)
    later = update_cognitive_milestones(db, "creator", 0.0)
    assert later[1]["status"] == "achieved"
    assert later[1]["achieved_at"] == first[1]["achieved_at"]
    db.close()


def test_competency_history_does_not_fabricate_valid_details_or_pass_status():
    db = make_db()
    evaluate_competency_test(db, "creator", "assessment", True, 90)
    row_id = db.execute(
        "SELECT id FROM competency_tests WHERE user_id='creator'"
    ).fetchone()["id"]

    # Simulate storage corruption that bypassed the schema CHECK constraint.
    db.execute("PRAGMA ignore_check_constraints=ON")
    invalid_cases = [
        ("", 1),
        ("{broken", 1),
        ("[]", 1),
        ("null", 1),
        ('"scalar"', 1),
        ('{"value": NaN}', 1),
        ('{"value": Infinity}', 1),
        ('{"source":"supervised_assessment"}', "false"),
    ]
    for raw_details, raw_passed in invalid_cases:
        db.execute(
            "UPDATE competency_tests SET details=?, passed=? WHERE id=?",
            (raw_details, raw_passed, row_id),
        )
        result = get_competency_test_history(db, "creator")[0]
        if raw_details == '{"source":"supervised_assessment"}':
            assert result["details"] == {"source": "supervised_assessment"}
            assert result["details_valid"] is True
        else:
            assert result["details"] is None
            assert result["details_valid"] is False
        if isinstance(raw_passed, str):
            assert result["passed"] is None
            assert result["passed_valid"] is False
        else:
            assert result["passed"] is True
            assert result["passed_valid"] is True
        stored = db.execute(
            "SELECT details, passed FROM competency_tests WHERE id=?",
            (row_id,),
        ).fetchone()
        assert stored["details"] == raw_details
        assert stored["passed"] == raw_passed

    db.close()


def test_competency_history_preserves_valid_empty_details_and_exact_boolean_status():
    db = make_db()
    evaluate_competency_test(db, "creator", "assessment", False, 40)
    result = get_competency_test_history(db, "creator")[0]
    assert result["details"] == {}
    assert result["details_valid"] is True
    assert result["passed"] is False
    assert result["passed_valid"] is True
    db.close()


def test_competency_history_marks_excessively_nested_details_invalid():
    db = make_db()
    evaluate_competency_test(db, "creator", "assessment", True, 90)
    row_id = db.execute(
        "SELECT id FROM competency_tests WHERE user_id='creator'"
    ).fetchone()["id"]
    raw_details = '{"nested":' * 12000 + '0' + '}' * 12000
    db.execute(
        "UPDATE competency_tests SET details=? WHERE id=?",
        (raw_details, row_id),
    )

    result = get_competency_test_history(db, "creator")[0]
    assert result["details"] is None
    assert result["details_valid"] is False
    stored = db.execute(
        "SELECT details FROM competency_tests WHERE id=?",
        (row_id,),
    ).fetchone()["details"]
    assert stored == raw_details
    db.close()



def test_corrupt_pass_flags_do_not_unlock_milestones_or_inflate_statistics():
    from learning.curriculum import get_learning_statistics

    db = make_db()
    evaluate_competency_test(db, "creator", "valid_failure", False, 90)
    db.execute("PRAGMA ignore_check_constraints=ON")
    db.execute(
        """INSERT INTO competency_tests
           (user_id, test_name, passed, score, details, tested_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("creator", "corrupt_truthy_integer", 2, 100, "{}", "2026-12-02T10:00:00Z"),
    )
    db.execute(
        """INSERT INTO competency_tests
           (user_id, test_name, passed, score, details, tested_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("creator", "corrupt_truthy_text", "false", 100, "{}", "2026-12-02T10:01:00Z"),
    )

    milestones = update_cognitive_milestones(db, "creator", 8.0)
    assert milestones[0]["status"] == "achieved"
    assert all(item["status"] != "achieved" for item in milestones[1:])

    stats = get_learning_statistics(db, "creator")
    assert stats["total_tests"] == 1
    assert stats["passed_tests"] == 0
    assert stats["failed_tests"] == 1
    assert stats["invalid_tests"] == 2
    assert stats["success_rate"] == 0.0
    assert stats["average_score"] == 90.0
    assert stats["best_score"] == 90.0

    db.close()



def test_competency_input_rejects_excessively_nested_details_without_insert():
    db = make_db()
    details = {"level": 1}
    for _ in range(1200):
        details = {"nested": details}
    with pytest.raises(ValueError, match="compatibles JSON"):
        evaluate_competency_test(db, "creator", "deep_details", True, 90, details)
    assert db.execute("SELECT COUNT(*) FROM competency_tests").fetchone()[0] == 0
    db.close()

def test_corrupt_scores_do_not_unlock_milestones_or_inflate_statistics():
    from learning.curriculum import get_learning_statistics

    db = make_db()
    evaluate_competency_test(db, "creator", "valid_failure", False, 90)
    db.execute("PRAGMA ignore_check_constraints=ON")
    corrupt_rows = [
        ("out_of_range_score", 1, 101),
        ("text_score", 1, "not-a-number"),
    ]
    for name, passed, score in corrupt_rows:
        db.execute(
            """INSERT INTO competency_tests
               (user_id, test_name, passed, score, details, tested_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            ("creator", name, passed, score, "{}", "2026-12-02T10:00:00Z"),
        )

    milestones = update_cognitive_milestones(db, "creator", 8.0)
    assert milestones[0]["status"] == "achieved"
    assert all(item["status"] != "achieved" for item in milestones[1:])

    stats = get_learning_statistics(db, "creator")
    assert stats["total_tests"] == 1
    assert stats["passed_tests"] == 0
    assert stats["failed_tests"] == 1
    assert stats["invalid_tests"] == 2
    assert stats["success_rate"] == 0.0
    assert stats["average_score"] == 90.0
    assert stats["best_score"] == 90.0
    db.close()

