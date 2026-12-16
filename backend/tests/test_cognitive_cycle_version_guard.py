import sqlite3
import pytest
from cognition.cycle import init_cognitive_cycle_tables, begin_cognitive_cycle, advance_cognitive_cycle, get_cognitive_cycle


def test_direct_advance_rejects_incompatible_cycle_version():
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        init_cognitive_cycle_tables(db)
        run = begin_cognitive_cycle(db, "owner", "version-test")
        db.execute("UPDATE cognitive_cycle_runs SET cycle_version='obsolete' WHERE id=?", (run["id"],))
        before = dict(db.execute("SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)).fetchone())
        with pytest.raises(ValueError, match="version mismatch"):
            get_cognitive_cycle(db, "owner", run["id"])
        with pytest.raises(ValueError, match="version mismatch"):
            advance_cognitive_cycle(db, "owner", run["id"], "perception", {"source": "test"})
        after = dict(db.execute("SELECT * FROM cognitive_cycle_runs WHERE id=?", (run["id"],)).fetchone())
        assert after == before
        assert db.execute("SELECT COUNT(*) FROM cognitive_cycle_events WHERE run_id=?", (run["id"],)).fetchone()[0] == 0
