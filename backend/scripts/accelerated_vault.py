"""One selected, consenting participant per comparison. Never used for login or discovery."""

import asyncio
import base64
import json
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from time import monotonic

from accelerated_archive import seal, unseal
from learning.volunteer_features import descriptor, resemblance
from fastapi import Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool


@contextmanager
def ledger(workspace):
    path = workspace / "volunteers.sqlite3"
    try:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Invalid vault")
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA secure_delete=ON")
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS volunteers
            (slot TEXT PRIMARY KEY, revision INTEGER NOT NULL, envelope BLOB)""")
        yield db


def revision(workspace, slot, erase=False):
    with ledger(workspace) as db:
        db.execute("INSERT OR IGNORE INTO volunteers VALUES (?,0,NULL)", (slot,))
        if erase:
            # Even an empty slot invalidates pending captures. Keep no biometric tombstone.
            db.execute(
                "UPDATE volunteers SET envelope=NULL,revision=revision+1 WHERE slot=?",
                (slot,),
            )
        return db.execute(
            "SELECT revision FROM volunteers WHERE slot=?", (slot,)
        ).fetchone()[0]


def apply(workspace, slot, version, action, data):
    if not isinstance(data, dict) or not isinstance(data.get("sample"), str):
        raise ValueError("Invalid capture")
    mode = slot.split(":")[0]
    phrase = data.get("phrase")
    purpose = b"CEUI-VOLUNTEER-1:" + slot.encode()
    with ledger(workspace) as db:
        row = db.execute(
            "SELECT revision,envelope FROM volunteers WHERE slot=?", (slot,)
        ).fetchone()
        if not row or row[0] != version:
            raise HTTPException(409)
        envelope = row[1]
    if action == "enroll":
        if envelope:
            raise HTTPException(409)
        alias = data.get("alias")
        if (
            not isinstance(alias, str)
            or not 1 <= len(alias.strip()) <= 32
            or not alias.isprintable()
        ):
            raise ValueError("Alias required")
        profile = {"alias": alias.strip(), "views": [], "version": 2}
    elif not envelope:
        return {"result": "unknown"}
    else:
        profile = json.loads(unseal(envelope, phrase, purpose))
    captures = [data["sample"]]
    if "extra" in data:
        if (
            mode != "face"
            or action != "enroll"
            or not isinstance(data["extra"], list)
            or len(data["extra"]) != 2
            or not all(isinstance(item, str) for item in data["extra"])
        ):
            raise ValueError("Three face frames required")
        captures.extend(data["extra"])
    views = profile["views"]
    for encoded in captures:
        raw = bytearray(base64.b64decode(encoded, validate=True))
        try:
            sample = descriptor(mode, raw, version=profile.get("version", 1))
        finally:
            raw[:] = bytes(len(raw))
        try:
            if views:
                result = resemblance(mode, views, sample)
                if action != "verify" and (
                    result != "similar" or len(views) >= 3 or sample.tolist() in views
                ):
                    raise HTTPException(409)
            if action != "verify":
                views.append(sample.tolist())
        finally:
            sample.fill(0)
    # No partial enrollment, even when the last frame is unusable.
    if action != "verify":
        envelope = seal(json.dumps(profile).encode(), phrase, purpose)
        result = "enrolled" if action == "enroll" else "added"
    # Compare-and-swap after extraction and encryption. A revoked or replaced
    # slot cannot return its name, nor be repopulated by a slow upload.
    with ledger(workspace) as db:
        if db.execute(
            "SELECT revision FROM volunteers WHERE slot=?", (slot,)
        ).fetchone() != (version,):
            raise HTTPException(409)
        if action != "verify":
            db.execute(
                "UPDATE volunteers SET envelope=?,revision=revision+1 WHERE slot=?",
                (envelope, slot),
            )
    return {
        "result": result,
        "alias": profile["alias"] if result == "similar" else None,
    }


def register_vault(app, authorize, workspace):
    tickets = {}
    guard = asyncio.Lock()

    @app.post("/recipe/volunteers/{mode}/{position}/{action}")
    async def process(
        mode: str,
        position: str,
        action: str,
        request: Request,
        authorization: str = Header(default=""),
    ):
        authorize(authorization)
        if (
            mode not in ("face", "voice")
            or position not in ("1", "2", "3")
            or action not in ("reserve", "enroll", "append", "verify", "revoke")
        ):
            raise HTTPException(404)
        slot = mode + ":" + position
        body = bytearray()
        try:
            if action == "revoke":
                await run_in_threadpool(revision, workspace, slot, True)
                return {"result": "revoked"}
            if any(
                request.headers.get(h) != "yes"
                for h in ("x-participant", "x-supervisor", "x-retention")
            ):
                raise HTTPException(403)
            if action == "reserve":
                version = await run_in_threadpool(revision, workspace, slot)
                ticket = secrets.token_urlsafe(32)
                tickets[slot] = (ticket, version, monotonic() + 60)
                return {"ticket": ticket}
            pending = tickets.get(slot)
            if (
                not pending
                or pending[0] != request.headers.get("x-ticket")
                or pending[2] <= monotonic()
            ):
                raise HTTPException(409)
            del tickets[slot]
            batch = (
                mode == "face"
                and action == "enroll"
                and request.headers.get("x-three-views") == "yes"
            )
            async for chunk in request.stream():
                if len(body) + len(chunk) > (234000 if batch else 134000):
                    raise HTTPException(413)
                body.extend(chunk)
            if guard.locked():
                raise HTTPException(429)
            async with guard:
                data = json.loads(body)
                if not isinstance(data, dict) or data.get(
                    "phrase"
                ) == authorization.removeprefix("Bearer "):
                    raise ValueError("Separate passphrase required")
                if batch != ("extra" in data):
                    raise HTTPException(403)
                return await run_in_threadpool(
                    apply, workspace, slot, pending[1], action, data
                )
        except (ValueError, TypeError, RecursionError, sqlite3.Error, OSError):
            raise HTTPException(
                422, "Profil, phrase ou capture inutilisable."
            ) from None
        finally:
            body[:] = bytes(len(body))
