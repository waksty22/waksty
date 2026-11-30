"""Cognition statistics must ignore malformed confidence values."""
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from cognition.reasoning import init_cognition_tables, get_cognition_statistics


def test_statistics_exclude_invalid_confidence_without_losing_trace_count():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognition_tables(db)

    values = (0.2, "not-a-number", 0.8, float("inf"), -0.1, 1.2)
    for value in values:
        db.execute(
            """
            INSERT INTO cognitive_traces (
                user_id, thought_type, context_summary,
                decision_made, confidence, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("creator", "test", "context", "decision", value, "2026-11-29T00:00:00+00:00"),
        )

    stats = get_cognition_statistics(db, "creator")

    assert stats["total_traces"] == 6
    assert stats["confidence_sample_count"] == 2
    assert stats["confidence_available"] is True
    assert stats["invalid_confidence_count"] == 4
    assert stats["average_confidence"] == 0.5
    assert stats["minimum_confidence"] == 0.2
    assert stats["maximum_confidence"] == 0.8
    db.close()


def test_statistics_report_no_measured_confidence_when_all_values_are_invalid():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_cognition_tables(db)
    for value in ("unknown", float("inf"), 1.5):
        db.execute(
            """
            INSERT INTO cognitive_traces (
                user_id, thought_type, context_summary,
                decision_made, confidence, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("creator", "test", "context", "decision", value, "2026-11-29T00:00:00+00:00"),
        )

    stats = get_cognition_statistics(db, "creator")

    assert stats["total_traces"] == 3
    assert stats["confidence_sample_count"] == 0
    assert stats["confidence_available"] is False
    assert stats["invalid_confidence_count"] == 3
    assert stats["average_confidence"] == 0.0
    assert stats["minimum_confidence"] == 0.0
    assert stats["maximum_confidence"] == 0.0
    db.close()
