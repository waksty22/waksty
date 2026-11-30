from __future__ import annotations

import sqlite3

from scripts.backup_turso import create_backup_archive
from scripts.test_daily_encrypted_backup_recovery import restore_daily_artifact


def test_actual_encrypted_daily_archive_restores_into_disposable_sqlite(tmp_path):
    source = sqlite3.connect(":memory:")
    source.execute("PRAGMA foreign_keys = ON")
    source.execute(
        "CREATE TABLE owner_profile (id INTEGER PRIMARY KEY, label TEXT NOT NULL)"
    )
    source.execute(
        "CREATE TABLE autobiographical_event ("
        "id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL "
        "REFERENCES owner_profile(id), detail TEXT NOT NULL)"
    )
    source.execute("INSERT INTO owner_profile VALUES (1, 'creator')")
    source.execute(
        "INSERT INTO autobiographical_event VALUES (7, 1, 'first learned word')"
    )
    source.commit()

    key = "test-only-encryption-key-for-local-recovery"
    archive_path = tmp_path / "chappie-turso-daily.zip"
    report = create_backup_archive(source, archive_path, key)
    assert report["encrypted"] is True
    assert report["verified_after_packaging"] is True

    recovery = restore_daily_artifact(tmp_path, key)

    assert recovery["success"] is True
    assert recovery["table_count"] == 2
    assert recovery["total_rows"] == 2
    assert recovery["integrity_check"] == "ok"
    assert recovery["foreign_key_violations"] == 0
    assert recovery["destination"] == "disposable SQLite"
    assert recovery["destination_path"] is None
    assert recovery["production_database_contacted"] is False
    source.close()


def test_restarted_server_reads_memory_from_restored_encrypted_archive(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    source = sqlite3.connect(":memory:")
    source.execute("CREATE TABLE recovery_probe (id INTEGER PRIMARY KEY, detail TEXT NOT NULL)")
    source.execute("INSERT INTO recovery_probe VALUES (42, 'remembered-after-restart')")
    source.commit()
    key = "test-only-encryption-key-for-local-recovery"
    artifact_dir = tmp_path / "artifact"
    artifact_dir.mkdir()
    create_backup_archive(source, artifact_dir / "chappie-turso-daily.zip", key)
    restored = tmp_path / "restored-memory.sqlite3"
    report = restore_daily_artifact(artifact_dir, key, restored)
    source.close()

    assert report["success"] is True
    assert report["destination_path"] == str(restored.resolve())
    backend = Path(__file__).resolve().parents[1]
    code = (
        "import server; "
        "from storage.connection_factory import open_storage_connection, StorageSettings; "
        "settings=StorageSettings.from_env(); "
        "assert settings.backend=='sqlite'; "
        "assert str(server.DB_PATH) == "
        + repr(str(restored.resolve()))
        + "; "
        "assert settings.sqlite_path == str(server.DB_PATH); "
        "c=open_storage_connection(settings); "
        "r=c.execute('SELECT detail FROM recovery_probe WHERE id=42').fetchone(); "
        "assert r[0]=='remembered-after-restart'; print(r[0]); c.close()"
    )
    env = os.environ.copy()
    env["CHAPPIE_STORAGE_BACKEND"] = "sqlite"
    env["CHAPPIE_SQLITE_PATH"] = str(restored.resolve())
    env["CHAPPIE_DATA_DIR"] = str(tmp_path)
    env.pop("TURSO_DATABASE_URL", None)
    env.pop("TURSO_AUTH_TOKEN", None)
    result = subprocess.run([sys.executable, "-c", code], cwd=backend, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "remembered-after-restart" in result.stdout
