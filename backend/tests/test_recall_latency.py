"""Reproduce the two-page search on the native adapter, without network."""
from contextlib import closing

import libsql
import pytest

from scripts import verify_recall_latency as bench
from scripts.verify_d5_isolated import SafetyRefusal
from storage.libsql_adapter import LibSQLConnectionAdapter


def test_recall_budgets_and_provenance_after_reopen(tmp_path):
    def opener():
        return LibSQLConnectionAdapter(libsql.connect(str(tmp_path / "synthetic.db")))

    with bench.isolated_schema(opener, bench.make_schema()):
        with closing(opener()) as db:
            bench.seed(db)
        with closing(opener()) as db:
            assert {term: values["max_sql"] for term, values in bench.measure(db).items()} == {
                "astrolabe": 4, "atelier": 4,
            }
            db.execute("UPDATE conversations SET content='différent' WHERE id=2")
            db.commit()
            hits = bench.search_autobiographical_events(db, "creator", "astrolabe")
            assert [item["id"] for item in hits] == [1]
            assert not bench.search_autobiographical_events(db, "other", "astrolabe")
    with closing(opener()) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()


def test_recall_remote_without_authorized_identity_stops_before_connect(monkeypatch):
    for key in ("CHAPPIE_TEST_TURSO_DATABASE_URL", "CHAPPIE_TEST_TURSO_AUTH_TOKEN",
                "CHAPPIE_PRODUCTION_TURSO_DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(bench, "open_storage_connection", lambda _: pytest.fail("unexpected connection"))
    with pytest.raises(SafetyRefusal):
        bench.run(True)
