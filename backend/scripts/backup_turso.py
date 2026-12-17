#!/usr/bin/env python3
"""Create an encrypted, verified logical backup of the active Turso database."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from storage.logical_backup import (  # noqa: E402
    export_encrypted_logical_backup,
    verify_encrypted_logical_backup,
)


BACKUP_CIPHERTEXT_NAME = "chappie-turso-backup.json.enc"
BACKUP_CHECKSUM_NAME = BACKUP_CIPHERTEXT_NAME + ".sha256"


def _extract_expected_archive_members(
    archive: zipfile.ZipFile,
    destination: Path,
    expected_names: set[str],
) -> None:
    """Reject duplicate/unexpected ZIP members and extract only fixed names."""
    member_names = archive.namelist()
    if len(member_names) != len(expected_names) or set(member_names) != expected_names:
        raise ValueError("Backup archive contains missing, duplicate, or unexpected files.")
    for name in sorted(expected_names):
        # Callers supply fixed, application-owned member names; still refuse
        # any path component so this helper cannot become a ZIP-slip primitive.
        if Path(name).name != name or name in {"", ".", ".."}:
            raise ValueError("Backup archive member name is not a safe file name.")
        (destination / name).write_bytes(archive.read(name))


def create_backup_archive(
    connection: Any,
    output_path: str | Path,
    encryption_key: str,
    *,
    manage_snapshot: bool = True,
) -> dict[str, Any]:
    """Create and re-verify a ZIP containing ciphertext and its SHA-256 sidecar."""
    output = Path(output_path).expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite backup archive: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        prefix=output.name + ".", suffix=".tmp", dir=output.parent
    )
    os.close(fd)
    temporary_archive = Path(temporary_name)
    try:
        with tempfile.TemporaryDirectory(prefix="chappie-turso-job-") as work:
            root = Path(work)
            encrypted_path = root / BACKUP_CIPHERTEXT_NAME
            report = export_encrypted_logical_backup(
                connection,
                encrypted_path,
                encryption_key,
                manage_snapshot=manage_snapshot,
            )
            checksum_path = root / BACKUP_CHECKSUM_NAME

            with zipfile.ZipFile(
                temporary_archive, mode="w", compression=zipfile.ZIP_STORED
            ) as archive:
                archive.write(encrypted_path, arcname=encrypted_path.name)
                archive.write(checksum_path, arcname=checksum_path.name)

            # Verify the exact temporary artifact before publishing it.
            verify_dir = root / "archive-verification"
            verify_dir.mkdir()
            with zipfile.ZipFile(temporary_archive, mode="r") as archive:
                expected = {
                    BACKUP_CIPHERTEXT_NAME,
                    BACKUP_CHECKSUM_NAME,
                }
                _extract_expected_archive_members(
                    archive, verify_dir, expected
                )

            packaged_backup = verify_dir / encrypted_path.name
            verification = verify_encrypted_logical_backup(
                packaged_backup, encryption_key
            )
            if not verification.get("valid"):
                raise ValueError(
                    "Packaged backup verification failed: "
                    + str(verification.get("reason", "unknown"))
                )

        size_bytes = temporary_archive.stat().st_size
        # Publish atomically and never replace an archive created concurrently.
        os.link(temporary_archive, output)
        temporary_archive.unlink()
    except Exception:
        # Best-effort cleanup must not replace the original archive failure.
        try:
            temporary_archive.unlink(missing_ok=True)
        except Exception:
            pass
        raise

    return {
        "archive": str(output),
        "sha256": report["sha256"],
        "size_bytes": size_bytes,
        "table_count": report["table_count"],
        "total_rows": report["total_rows"],
        "encrypted": True,
        "verified_after_packaging": True,
        "encryption": report["encryption"],
    }


def _run_backup() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default="backup-output")
    args = parser.parse_args()

    database_url = os.getenv("TURSO_DATABASE_URL", "").strip()
    auth_token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    encryption_key = os.getenv("BACKUP_ENCRYPTION_KEY", "")
    if not database_url or not auth_token or len(encryption_key) < 12:
        print(
            "Backup refused: required Turso or encryption settings are missing.",
            file=sys.stderr,
        )
        return 2

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = Path(args.output_dir) / f"chappie-turso-{timestamp}.zip"
    client = None
    transaction = None
    try:
        from storage.hrana_backup import HranaTransactionConnection
        from storage.hrana_http import HranaHttpClient

        # Use the same serialized Hrana HTTP v2 transport as the migration
        # backup path; do not fall back to the legacy libsql WebSocket client.
        client = HranaHttpClient(database_url, auth_token)
        transaction = client.transaction()
        connection = HranaTransactionConnection(transaction)
        result = create_backup_archive(
            connection,
            output,
            encryption_key,
            manage_snapshot=False,
        )
        transaction.commit()
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:
        if transaction is not None:
            try:
                transaction.rollback()
            except Exception:
                pass
        # Never include exception text: HTTP/database clients can echo connection data.
        print(
            f"Backup failed: {type(exc).__name__}",
            file=sys.stderr,
        )
        return 1
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def _notify_backup_failure(endpoint: str, code: int) -> bool:
    """One optional HTTPS POST, without redirects, cookies or database context."""
    from http.client import HTTPSConnection
    from urllib.parse import urlsplit

    try:
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.fragment or any(ord(char) < 33 for char in endpoint)):
            return False
        path = (url.path or "/") + ("?" + url.query if url.query else "")
        data = {"event": "backup_failed", "reason": "configuration" if code == 2 else "export"}
        connection = HTTPSConnection(url.hostname, port=url.port, timeout=3)
        try:
            connection.request("POST", path, json.dumps(data).encode(), {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                return 200 <= response.status < 300
        finally:
            connection.close()
    except Exception:
        # Even an invalid endpoint may contain private routing tokens.
        return False


def main() -> int:
    code = _run_backup()
    endpoint = os.getenv("CHAPPIE_BACKUP_ALERT_URL", "")
    if code and endpoint:
        # _run_backup has already attempted rollback and released its connection.
        accepted = _notify_backup_failure(endpoint, code)
        print("Backup alert accepted." if accepted else "Backup alert delivery failed.", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
