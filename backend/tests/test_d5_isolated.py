import json
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from scripts import verify_d5_isolated as d5
from scripts.compare_live_benchmarks import compare


@pytest.fixture
def fixture(tmp_path):
    with closing(sqlite3.connect(":memory:")) as src:
        src.execute("CREATE TABLE sample(user_id TEXT, payload TEXT)")
        schema = d5.schema_of(src)
    return lambda: sqlite3.connect(tmp_path / "demo.sqlite"), schema


def test_never_adopt_an_existing_store(fixture):
    open_db, schema = fixture
    with closing(open_db()) as db:
        db.execute("CREATE TABLE sample(user_id TEXT, payload TEXT)")
        with pytest.raises(d5.SafetyRefusal), d5.isolated_schema(open_db, schema):
            pytest.fail("Existing schema accepted")
        assert db.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 0


@pytest.mark.parametrize("damage", ["foreign", "nonce", "unexpected"])
def test_never_clean_if_ownership_changes(fixture, damage):
    open_db, schema = fixture
    with pytest.raises(d5.SafetyRefusal), d5.isolated_schema(open_db, schema):
        with closing(open_db()) as db, db:
            if damage == "foreign":
                db.execute("INSERT INTO sample VALUES('another','protected')")
            elif damage == "nonce":
                db.execute(f"UPDATE {d5.MARKER} SET nonce='changed'")
            else:
                db.execute("CREATE TABLE unrelated(id)")
    with closing(open_db()) as db:
        assert db.execute("SELECT * FROM sample").fetchall() == (
            [("another", "protected")] if damage == "foreign" else []
        )


def test_exception_still_cleans_own_fixture(fixture):
    open_db, schema = fixture
    with pytest.raises(TimeoutError), d5.isolated_schema(open_db, schema):
        raise TimeoutError
    with closing(open_db()) as db:
        assert not d5.objects(db)


def test_paired_driver_replay_offline_and_guarded_remote(tmp_path):
    env = {"PATH": os.defpath, "CHAPPIE_STORAGE_BACKEND": "turso",
           "CHAPPIE_TEST_TURSO_DATABASE_URL": "libsql://invalid.example.invalid",
           "CHAPPIE_TEST_TURSO_AUTH_TOKEN": "synthetic-token",
           "CHAPPIE_PRODUCTION_TURSO_DATABASE_URL": "libsql://production.example.invalid"}
    cmd = [sys.executable, d5.__file__, "--samples", "2"]
    for args in (["--remote"], []):
        process = subprocess.run(cmd + args, env=env, cwd=tmp_path, timeout=60, capture_output=True, text=True)
        assert "synthetic-token" not in process.stdout + process.stderr
        if args:
            assert process.returncode == 1 and "SafetyRefusal" in process.stdout
        else:
            assert process.returncode == 0, process.stdout
            data = json.loads(process.stdout.split("D5_RESULT ")[1])
            assert data["target"] == "native_local_libsql" and data["cleanup_empty"]
            assert data["cycles"] == 4 and data["messages"] == 8
            assert data["checks"]["heard_exposures"] == 4 and data["checks"]["audio"] == 2


def test_compare_rejects_cognitive_drift_and_boolean_counts():
    item = {"samples": 1, "cycles": 2, "messages": 4, "checks": {"audio": 1}, "workload": "A"}
    for change in ({"checks": {"audio": 0}}, {"samples": True}, {"workload": "B"}):
        with pytest.raises(ValueError):
            compare(item, {**item, **change})
