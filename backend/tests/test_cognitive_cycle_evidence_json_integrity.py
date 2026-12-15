"""Reject ambiguous durable evidence without silently changing a cognitive run."""
import sqlite3
import pytest
from cognition.cycle import (
    begin_cognitive_cycle,
    get_cognitive_cycle,
    init_cognitive_cycle_tables,
    advance_cognitive_cycle,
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
