"""Opt-in, short-lived one-to-one similarity trials. Never an authentication factor."""

import hashlib
import threading
from time import monotonic

from fastapi import Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool


from learning.volunteer_features import face_patch as _face_patch, descriptor as _describe, resemblance


def _face(raw):
    return _describe("face", raw, detect=_face_patch)


def _voice(raw):
    # The transient audio comparison also permits non-speech test tones.
    return _describe("voice", raw, require_speech=False)


def descriptor(mode, raw):
    return _face(raw) if mode == "face" else _voice(raw)


class Profiles:
    """One instance per workspace. Revocation invalidates late uploads for the same handle."""

    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}
        self.deadlines = {}

    def _remove(self, key):
        self.deadlines.pop(key, None)
        old = self.entries.pop(key, None)
        if old is not None:
            old.fill(0)

    def _authorized(self, key, action):
        # The scheduled eviction may be late. Check both sides of extraction.
        if key in self.entries and monotonic() >= self.deadlines[key]:
            self._remove(key)
        if action == "enroll":
            if key not in self.entries or self.entries[key] is not None:
                raise ValueError("Expired or already enrolled")
            return True
        return self.entries.get(key) is not None

    def erase(self, key):
        with self.lock:
            self._remove(key)

    def apply(self, key, mode, action, raw):
        with self.lock:
            if not self._authorized(key, action):
                return "unknown"
        sample = descriptor(mode,raw)
        try:
            with self.lock:
                if not self._authorized(key, action):
                    return "unknown"
                if action == "enroll":
                    self.entries[key] = sample.copy()
                    return "enrolled"
                return resemblance(mode,[self.entries[key]],sample)
        finally:
            sample.fill(0)

    def reserve(self, key):
        with self.lock:
            now = monotonic()
            for expired in [handle for handle, deadline in self.deadlines.items() if deadline <= now]:
                self._remove(expired)
            if len(self.entries) >= 8 or key in self.entries:
                raise ValueError("Busy")
            self.entries[key] = None
            self.deadlines[key] = monotonic() + 600
            timer = threading.Timer(600, self.erase, args=(key,))
            timer.daemon = True
            timer.start()


def register_identity(app, authorize):
    import secrets

    profiles = Profiles()

    @app.post("/recipe/identity/{mode}/{action}")
    async def compare(
        mode: str,
        action: str,
        request: Request,
        authorization: str = Header(default=""),
        x_profile: str = Header(default=""),
        x_participant: str = Header(default=""),
        x_supervisor: str = Header(default=""),
    ):
        authorize(authorization)
        if mode not in ("face", "voice") or action not in (
            "reserve",
            "enroll",
            "verify",
            "revoke",
        ):
            raise HTTPException(404)
        if action != "revoke" and (x_participant != "yes" or x_supervisor != "yes"):
            raise HTTPException(403)
        if action == "reserve":
            x_profile = secrets.token_urlsafe(32)
        if len(x_profile) != 43:
            raise HTTPException(422)
        key = (mode, hashlib.sha256(x_profile.encode()).digest())
        if action == "revoke":
            profiles.erase(key)
            return {"result": "revoked"}
        if action == "reserve":
            try:
                profiles.reserve(key)
            except ValueError:
                raise HTTPException(429) from None
            return {"profile": x_profile}
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415)
        raw = bytearray()
        try:
            async for part in request.stream():
                if len(raw) + len(part) > 96000:
                    raise HTTPException(413)
                raw.extend(part)
            result = await run_in_threadpool(profiles.apply, key, mode, action, raw)
            return {"result": result}
        except ValueError:
            raise HTTPException(422, "Capture inutilisable ou profil expiré") from None
        finally:
            raw[:] = bytes(len(raw))
