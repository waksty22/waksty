import json
import sqlite3

import pytest

from storage.logical_backup import (
    export_logical_backup,
    restore_logical_backup_payload,
)


def test_logical_restore_rolls_back_all_created_objects_after_mid_restore_failure(tmp_path):
    source = sqlite3.connect(":memory:")
    source.execute(
        "CREATE TABLE a_first (id INTEGER PRIMARY KEY, label TEXT NOT NULL)"
    )
    source.execute(
        "CREATE TABLE z_second (id INTEGER PRIMARY KEY, score INTEGER NOT NULL "
        "CHECK(score > 0))"
    )
    source.execute("INSERT INTO a_first VALUES (1, 'must roll back')")
    source.execute("INSERT INTO z_second VALUES (1, 1)")
    source.commit()

    artifact = tmp_path / "atomic-restore.json"
    export_logical_backup(source, artifact)
    payload = json.loads(artifact.read_text(encoding="utf-8"))

    # Force a deterministic failure after the first table and its row have
    # already been created in the disposable restore target.
    second = next(table for table in payload["tables"] if table["name"] == "z_second")
    second["rows"][0][1] = -1

    target = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            restore_logical_backup_payload(
                target,
                payload,
                target_identity="isolated-restore-test.invalid",
                expected_target_identity="isolated-restore-test.invalid",
                production_identity="production.invalid",
            )

        assert target.in_transaction is False
        assert target.execute(
            "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' "
            "AND type IN ('table', 'index', 'view', 'trigger')"
        ).fetchall() == []
    finally:
        target.close()
        source.close()
