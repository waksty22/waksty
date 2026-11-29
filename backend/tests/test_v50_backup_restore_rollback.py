"""Backup, restore and rollback tests using temporary local SQLite files."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from storage.backup import create_verified_backup, restore_verified_backup


def _read_value(path: Path) -> str:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            "SELECT value FROM app_state WHERE id=1"
        ).fetchone()[0]
    finally:
        connection.close()


def _write_value(path: Path, value: str) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE app_state SET value=? WHERE id=1", (value,)
        )
        connection.commit()
    finally:
        connection.close()


def test_verified_backup_restore_and_rollback(tmp_path):
    database = tmp_path / "chappie.sqlite3"
    backup = tmp_path / "backups" / "known-good.sqlite3"

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO app_state(id, value) VALUES (1, 'before-change')"
        )
        connection.commit()
    finally:
        connection.close()

    backup_result = create_verified_backup(database, backup)
    assert backup_result["integrity"] == "ok"
    assert backup_result["sha256"]
    assert backup_result["size_bytes"] > 0
    assert _read_value(backup) == "before-change"

    # Simulate a later application write, then restore the known-good copy.
    _write_value(database, "after-change")
    assert _read_value(database) == "after-change"

    restore_result = restore_verified_backup(backup, database)
    assert restore_result["integrity"] == "ok"
    assert _read_value(database) == "before-change"

    # The pre-restore state is preserved and can itself be restored.
    rollback = Path(restore_result["rollback_path"])
    assert rollback.exists()
    assert _read_value(rollback) == "after-change"

    rollback_result = restore_verified_backup(rollback, database)
    assert rollback_result["integrity"] == "ok"
    assert _read_value(database) == "after-change"


def test_corrupt_backup_is_rejected_without_touching_target(tmp_path):
    database = tmp_path / "active.sqlite3"
    corrupt_backup = tmp_path / "corrupt.sqlite3"

    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO app_state(id, value) VALUES (1, 'must-survive')"
        )
        connection.commit()
    finally:
        connection.close()

    corrupt_backup.write_bytes(b"not a SQLite database")
    with pytest.raises(sqlite3.DatabaseError):
        restore_verified_backup(corrupt_backup, database)

    assert _read_value(database) == "must-survive"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))


def test_backup_cannot_overwrite_the_live_database(tmp_path):
    database = tmp_path / "same.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE sample (value TEXT)")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(ValueError, match="distinct"):
        create_verified_backup(database, database)
    with pytest.raises(ValueError, match="distinct"):
        restore_verified_backup(database, database)



def test_backup_persists_checksum_and_refuses_overwrite(tmp_path):
    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'safe')")
        connection.commit()
    finally:
        connection.close()

    result = create_verified_backup(database, backup)
    sidecar = Path(result["checksum_path"])
    assert sidecar.exists()
    assert result["checksum_verified"] is True
    assert result["sha256"] in sidecar.read_text(encoding="ascii")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        create_verified_backup(database, backup)
    assert _read_value(backup) == "safe"


def test_restore_rejects_checksum_mismatch_before_touching_target(tmp_path):
    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'must-survive')")
        connection.commit()
    finally:
        connection.close()

    create_verified_backup(database, backup)
    _write_value(backup, "tampered-but-valid-sqlite")
    with pytest.raises(sqlite3.DatabaseError, match="Checksum SHA-256 invalide"):
        restore_verified_backup(backup, database)

    assert _read_value(database) == "must-survive"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))


def test_restore_refuses_backup_without_checksum_sidecar(tmp_path):
    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'must-survive')")
        connection.commit()
    finally:
        connection.close()
    _write_value(database, "later-value")
    # A valid SQLite file without a matching checksum is not trusted.
    connection = sqlite3.connect(backup)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'old-value')")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(sqlite3.DatabaseError, match="Checksum absent"):
        restore_verified_backup(backup, database)
    assert _read_value(database) == "later-value"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))


def test_successful_restore_keeps_verifiable_rollback_artifact(tmp_path):
    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'current')")
        connection.commit()
    finally:
        connection.close()
    create_verified_backup(database, backup)
    _write_value(database, "changed-after-backup")

    result = restore_verified_backup(backup, database)
    rollback = Path(result["rollback_path"])
    assert rollback.exists()
    assert Path(result["rollback_checksum_path"]).exists()
    assert result["rollback_sha256"]
    rollback_result = restore_verified_backup(rollback, database)
    assert rollback_result["integrity"] == "ok"
    assert _read_value(database) == "changed-after-backup"


def test_backup_refuses_hardlink_alias_of_source(tmp_path):
    import os

    database = tmp_path / "active.sqlite3"
    alias = tmp_path / "alias.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'preserve')")
        connection.commit()
    finally:
        connection.close()
    try:
        os.link(database, alias)
    except OSError as exc:
        pytest.skip(f"Hard links are unavailable on this filesystem: {exc}")

    with pytest.raises(ValueError, match="distinct"):
        create_verified_backup(database, alias)
    assert _read_value(database) == "preserve"


def test_backup_refuses_preexisting_checksum_without_clobbering_it(tmp_path):
    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    sidecar = Path(str(backup) + ".sha256")
    connection = sqlite3.connect(database)
    try:
        connection.execute("CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO app_state VALUES (1, 'safe')")
        connection.commit()
    finally:
        connection.close()
    sidecar.write_text("keep-existing-checksum\\n", encoding="ascii")

    with pytest.raises(FileExistsError, match="Refusing to overwrite"):
        create_verified_backup(database, backup)
    assert sidecar.read_text(encoding="ascii") == "keep-existing-checksum\\n"
    assert not backup.exists()


def test_restore_interruption_while_staging_backup_preserves_target_and_cleans_rollback(
    tmp_path, monkeypatch
):
    import storage.backup as backup_module

    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "known-good.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO app_state VALUES (1, 'current-state')")
        connection.commit()
    finally:
        connection.close()
    create_verified_backup(database, backup)
    _write_value(database, "state-after-backup")

    original_copy = backup_module._copy_database

    def interrupted_copy(source, destination):
        if Path(source).resolve() == backup.resolve():
            raise OSError("simulated interruption while staging restore")
        return original_copy(source, destination)

    monkeypatch.setattr(backup_module, "_copy_database", interrupted_copy)
    with pytest.raises(OSError, match="simulated interruption"):
        restore_verified_backup(backup, database)

    assert _read_value(database) == "state-after-backup"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3.sha256"))
    assert not list(tmp_path.glob(".active.sqlite3.restore-*.tmp"))


def test_restore_interruption_at_atomic_replace_preserves_target_and_cleans_staging(
    tmp_path, monkeypatch
):
    import storage.backup as backup_module

    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "known-good.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO app_state VALUES (1, 'before-backup')")
        connection.commit()
    finally:
        connection.close()
    create_verified_backup(database, backup)
    _write_value(database, "current-state")

    def interrupted_replace(source, destination):
        raise OSError("simulated interruption at atomic replacement")

    monkeypatch.setattr(backup_module.os, "replace", interrupted_replace)
    with pytest.raises(OSError, match="simulated interruption"):
        restore_verified_backup(backup, database)

    assert _read_value(database) == "current-state"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3.sha256"))
    assert not list(tmp_path.glob(".active.sqlite3.restore-*.tmp"))


def test_restore_interruption_while_copying_current_database_preserves_target(
    tmp_path, monkeypatch
):
    import storage.backup as backup_module

    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "known-good.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO app_state VALUES (1, 'current-state')")
        connection.commit()
    finally:
        connection.close()
    create_verified_backup(database, backup)
    _write_value(database, "state-before-restore")

    def interrupted_copy(source, destination):
        if Path(source).resolve() == database.resolve():
            raise OSError("simulated interruption while creating rollback")
        raise AssertionError(f"unexpected copy source: {source}")

    monkeypatch.setattr(backup_module, "_copy_database", interrupted_copy)
    with pytest.raises(OSError, match="simulated interruption"):
        restore_verified_backup(backup, database)

    assert _read_value(database) == "state-before-restore"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3.sha256"))
    assert not list(tmp_path.glob(".active.sqlite3.restore-*.tmp"))


def test_restore_interruption_while_publishing_rollback_checksum_preserves_target(
    tmp_path, monkeypatch
):
    import storage.backup as backup_module

    database = tmp_path / "active.sqlite3"
    backup = tmp_path / "known-good.sqlite3"
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "CREATE TABLE app_state (id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO app_state VALUES (1, 'current-state')")
        connection.commit()
    finally:
        connection.close()
    create_verified_backup(database, backup)
    _write_value(database, "state-before-restore")

    def interrupted_checksum(path, digest):
        raise OSError("simulated interruption while publishing rollback checksum")

    monkeypatch.setattr(
        backup_module, "_write_checksum_no_clobber", interrupted_checksum
    )
    with pytest.raises(OSError, match="simulated interruption"):
        restore_verified_backup(backup, database)

    assert _read_value(database) == "state-before-restore"
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3"))
    assert not list(tmp_path.glob("active.sqlite3.rollback-*.sqlite3.sha256"))
    assert not list(tmp_path.glob(".active.sqlite3.restore-*.tmp"))
