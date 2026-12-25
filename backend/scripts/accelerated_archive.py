"""Private CEUI snapshots. Only the offline launcher can restore to a fresh directory."""

import asyncio
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import monotonic

from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import Header, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

MAGIC = b"CEUI-MEMORY-1\x00"
LIMIT = 48 * 1024 * 1024


def _cipher(password, salt):
    if not isinstance(password, str) or not 16 <= len(password.strip()) <= 128:
        raise ValueError("Invalid passphrase")
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=2)
    return AESGCM(kdf.derive(password.encode("utf-8")))


def seal(data, password, purpose):
    salt, nonce = os.urandom(16), os.urandom(12)
    return (
        purpose + salt + nonce + _cipher(password, salt).encrypt(nonce, data, purpose)
    )


def unseal(blob, password, purpose):
    if not blob.startswith(purpose) or len(blob) < len(purpose) + 44:
        raise ValueError("Invalid archive")
    body = blob[len(purpose) :]
    try:
        return _cipher(password, body[:16]).decrypt(body[16:28], body[28:], purpose)
    except InvalidTag:
        raise ValueError("Archive or passphrase invalid") from None


def _check(db):
    db.execute("PRAGMA trusted_schema=OFF")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Database integrity")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Invalid references")
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view') OR lower(name)='volunteers'"
    ).fetchone():
        raise ValueError("Unexpected schema")
    db.execute("SELECT request_id,first_id,last_id,learned FROM recipe_turns LIMIT 0")
    # The conversation owner alone does not establish ownership of a
    # descriptor, an episode or a word. Reject a mixed workspace as a whole.
    db.execute("SELECT user_id FROM conversations LIMIT 0")
    for (table,) in db.execute("""
        SELECT m.name FROM sqlite_master m
        WHERE m.type='table' AND EXISTS (
            SELECT 1 FROM pragma_table_info(m.name) WHERE lower(name)='user_id'
        )
    """):
        identifier = table.replace('"', '""')
        if db.execute(
            f'SELECT 1 FROM "{identifier}" WHERE user_id IS NOT ? LIMIT 1', ("creator",)
        ).fetchone():
            raise ValueError("Unexpected workspace")


def export_memory(workspace, password):
    source = Path(build_environment(workspace, {})["CHAPPIE_SQLITE_PATH"])
    deadline = monotonic() + 10

    def progress(status, remaining, total):
        if monotonic() > deadline:
            raise TimeoutError("Snapshot busy")

    # The independent profile vault is never selected or attached here.
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "snapshot.sqlite3"
        with (
            closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(path)) as dst,
        ):
            if source.stat().st_size > LIMIT:
                raise ValueError("Snapshot too large")
            src.backup(dst, pages=128, progress=progress)
            _check(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
            dst.execute("VACUUM")
        if path.stat().st_size > LIMIT:
            raise ValueError("Snapshot too large")
        return seal(path.read_bytes(), password, MAGIC)


def restore_fresh(archive, password, destination):
    """No upload, in-place restore, arbitrary SQL scripts or token reuse."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Choose a new directory")
    if (
        archive.is_symlink()
        or not archive.is_file()
        or archive.stat().st_size > LIMIT + 128
    ):
        raise ValueError("Invalid archive")
    data = unseal(archive.read_bytes(), password, MAGIC)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staged = Path(temp) / "recipe"
        db_path = initialize_workspace(staged)
        with db_path.open("wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
            _check(db)
        # Exclusive directory creation also defeats a concurrent restore. Publish
        # the manifest last. An interruption leaves no runnable partial workspace.
        destination.mkdir(mode=0o700, exist_ok=False)
        for name in ("recipe.sqlite3", "recipe.json"):
            source, target = staged / name, destination / name
            try:
                os.link(source, target)
            except FileExistsError:
                raise
            except OSError:
                # A private Windows removable drive may not support hard links.
                # Never overwrite an existing entry, even on a concurrent retry.
                with source.open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                    dst.flush()
                    os.fsync(dst.fileno())
            source.unlink()
    return destination


def register_archive(app, authenticate, workspace, database):
    guard = asyncio.Lock()

    @app.post("/recipe/memory/export")
    async def download(request: Request, authorization: str = Header(default="")):
        authenticate(authorization)
        if request.headers.get("x-recipe-export") != "encrypted":
            raise HTTPException(403)
        if guard.locked():
            raise HTTPException(429)
        async with guard:
            body = bytearray()
            try:
                async for part in request.stream():
                    if len(body) + len(part) > 512:
                        raise HTTPException(413)
                    body.extend(part)

                if body == authorization.removeprefix("Bearer ").encode():
                    raise ValueError("Separate passphrase required.")

                def snapshot():
                    with database(workspace) as db:
                        db.execute("SELECT request_id FROM recipe_turns LIMIT 0")
                    return export_memory(workspace, body.decode("utf-8"))

                result = await run_in_threadpool(snapshot)
                return Response(
                    result,
                    media_type="application/octet-stream",
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Disposition": 'attachment; filename="memoire.ceui"',
                    },
                )
            except (ValueError, sqlite3.Error, OSError):
                raise HTTPException(
                    422,
                    "Sauvegarde impossible. Vérifie la phrase et l’espace disponible.",
                ) from None
            finally:
                body[:] = bytes(len(body))


if __name__ == "__main__":
    from getpass import getpass

    if not sys.stdin.isatty():
        sys.exit("Une console privée est nécessaire.")
    try:
        source = Path(input("Chemin de ta propre sauvegarde .ceui ").strip().strip('"'))
        phrase = getpass("Phrase de sauvegarde (saisie invisible) ")
        restore_fresh(source, phrase, Path(sys.argv[1]))
    except (ValueError, OSError, sqlite3.Error):
        sys.exit(
            "Restauration refusée. Vérifie le fichier, la phrase et le nouveau dossier."
        )
    print("Restauration vérifiée dans un nouveau dossier.")
