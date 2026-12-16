"""Remote transaction contract on disposable native libSQL files."""
from contextlib import closing

import libsql
import pytest

from cognition.cycle import (
    CYCLE_STAGES, advance_cognitive_cycle, begin_cognitive_cycle, get_cognitive_cycle,
    init_cognitive_cycle_tables, record_completed_cognitive_cycle,
)
from storage.libsql_adapter import LibSQLConnectionAdapter


class RemoteSession(LibSQLConnectionAdapter):
    calls = 0

    def execute(self, sql, parameters=()):
        self.calls += 1
        assert "SAVEPOINT" not in sql.upper()
        return super().execute(sql, parameters)


PROOF = {stage: {"operation": stage, "observed": True} for stage in CYCLE_STAGES}


def test_libsql_commits_all_stages_in_bounded_calls_and_replays_after_restart(tmp_path):
    path = str(tmp_path / "cycles.db")
    with closing(RemoteSession(libsql.connect(path))) as db:
        init_cognitive_cycle_tables(db)
        db.calls = 0
        run = record_completed_cognitive_cycle(db, "owner", "live:one", PROOF)
        assert db.calls <= 9
        assert not db.in_transaction
        assert run["status"] == "completed"
    with closing(RemoteSession(libsql.connect(path))) as db:
        assert record_completed_cognitive_cycle(db, "owner", "live:one", PROOF)["id"] == run["id"]
        with pytest.raises(ValueError, match="differs"):
            record_completed_cognitive_cycle(db, "owner", "live:one", {**PROOF, "action": {"x": 1}})
        events = get_cognitive_cycle(db, "owner", run["id"])["events"]
        assert [event["evidence"] for event in events] == list(PROOF.values())
        assert get_cognitive_cycle(db, "other", run["id"]) is None


@pytest.mark.parametrize("failure", ["IGNORE", "ABORT, 'outage'"])
def test_failed_remote_resume_preserves_committed_prefix_and_retries_once(tmp_path, failure):
    path = str(tmp_path / "retry.db")
    with closing(RemoteSession(libsql.connect(path))) as db:
        init_cognitive_cycle_tables(db)
        run_id = begin_cognitive_cycle(db, "owner", "chat:one")["id"]
        db.commit()
        advance_cognitive_cycle(db, "owner", run_id, "perception", PROOF["perception"])
        db.execute(f"""CREATE TRIGGER interrupt BEFORE INSERT ON cognitive_cycle_events
                      WHEN NEW.stage='decision' BEGIN SELECT RAISE({failure}); END""")
        db.commit()
        with pytest.raises(Exception, match="outage|incomplete"):
            record_completed_cognitive_cycle(db, "owner", "chat:one", PROOF)
        assert not db.in_transaction
    with closing(RemoteSession(libsql.connect(path))) as db:
        run = get_cognitive_cycle(db, "owner", run_id)
        assert [item["stage"] for item in run["events"]] == ["perception"]
        db.execute("DROP TRIGGER interrupt")
        db.commit()
        db.execute("BEGIN")
        record_completed_cognitive_cycle(db, "owner", "chat:one", PROOF)
        assert db.in_transaction
        db.rollback()
        assert get_cognitive_cycle(db, "owner", run_id)["current_stage"] == "perception"
        record_completed_cognitive_cycle(db, "owner", "chat:one", PROOF)
        assert get_cognitive_cycle(db, "owner", run_id)["status"] == "completed"


def test_ignored_terminal_event_never_advances_cursor():
    import sqlite3
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        init_cognitive_cycle_tables(db)
        run_id = begin_cognitive_cycle(db, "owner", "terminal")["id"]
        for stage in CYCLE_STAGES[:-1]:
            advance_cognitive_cycle(db, "owner", run_id, stage, PROOF[stage])
        db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON cognitive_cycle_events
                      BEGIN SELECT RAISE(IGNORE); END""")
        with pytest.raises(ValueError, match="incomplete"):
            advance_cognitive_cycle(db, "owner", run_id, "consolidation", PROOF["consolidation"])
        assert get_cognitive_cycle(db, "owner", run_id)["current_stage"] == "action"


def test_rewritten_remote_evidence_cannot_be_committed_as_verified():
    with closing(RemoteSession(libsql.connect(":memory:"))) as db:
        init_cognitive_cycle_tables(db)
        db.execute("""CREATE TRIGGER rewrite AFTER INSERT ON cognitive_cycle_events
                      WHEN NEW.stage='memory' BEGIN
                      UPDATE cognitive_cycle_events SET evidence_json='{"other":true}'
                      WHERE id=NEW.id; END""")
        db.commit()
        with pytest.raises(ValueError, match="changed during completion"):
            record_completed_cognitive_cycle(db, "owner", "live:rewrite", PROOF)
        for table in ("cognitive_cycle_runs", "cognitive_cycle_events"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_foreign_event_is_never_an_empty_prefix_and_oversized_ids_are_rejected():
    with closing(RemoteSession(libsql.connect(":memory:"))) as db:
        init_cognitive_cycle_tables(db)
        run_id = begin_cognitive_cycle(db, "owner", "chat:foreign")["id"]
        db.execute("""INSERT INTO cognitive_cycle_events(run_id,user_id,stage,evidence_json)
                      VALUES (?, 'other', 'memory', '{"operation":"private"}')""", (run_id,))
        db.commit()
        with pytest.raises(ValueError, match="owner"):
            record_completed_cognitive_cycle(db, "owner", "chat:foreign", PROOF)
        assert db.execute("SELECT COUNT(*) FROM cognitive_cycle_events").fetchone()[0] == 1
        with pytest.raises(ValueError, match="run_id"):
            get_cognitive_cycle(db, "owner", 2**63)
