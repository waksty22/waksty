"""Opt-in, short-lived one-to-one similarity trials. Never an authentication factor."""

import hashlib
import threading
from time import monotonic

from fastapi import Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool


def _face_patch(image):
    import cv2

    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    faces = detector.detectMultiScale(image, 1.1, 5, minSize=(72, 72))
    if len(faces) != 1:
        raise ValueError("One face required")
    x, y, w, h = faces[0]
    return image[y : y + h, x : x + w]


def _face(raw):
    import cv2
    import numpy as np

    if len(raw) != 240 * 240:
        raise ValueError("Invalid frame")
    patch = _face_patch(np.frombuffer(raw, np.uint8).reshape((240, 240)))
    if patch.std() < 15:
        raise ValueError("Poor contrast")
    small = cv2.resize(cv2.equalizeHist(patch), (32, 32), interpolation=cv2.INTER_AREA)
    # Low spatial frequencies of the detected face, excluding illumination.
    return cv2.dct(small.astype(np.float32))[:12, :12].ravel()[1:]


def _voice(raw):
    import numpy as np

    if not 48000 <= len(raw) <= 96000 or len(raw) % 2:
        raise ValueError("Invalid sample")
    signal = np.frombuffer(raw, "<i2").astype(float) / 32768
    frames = np.lib.stride_tricks.sliding_window_view(signal, 400)[::160]
    frames = frames[frames.std(axis=1) > 0.008]
    if len(frames) < 70:
        raise ValueError("Too little speech")
    power = abs(np.fft.rfft(frames * np.hanning(400), 512)) ** 2
    hz = np.geomspace(780, 8300, 28) - 700
    bins = np.fft.rfftfreq(512, 1 / 16000)
    slopes = bins[None, :] - hz[:, None]
    filters = np.maximum(
        0,
        np.minimum(
            slopes[:-2] / np.diff(hz)[:-1, None], -slopes[2:] / np.diff(hz)[1:, None]
        ),
    )
    logmel = np.log(1e-6 + power @ filters.T)
    cosine = np.cos(np.pi * (np.arange(26)[:, None] + 0.5) * np.arange(2, 15) / 26)
    features = logmel @ cosine
    # Pool spectral envelope and variation across voiced frames. An utterance
    # can use the same timbre with different phonemes in a different order.
    envelope = np.concatenate([features.mean(axis=0), features.std(axis=0)])
    # Periodicity adds a separate cue when vowel envelopes are close. Use
    # a smoothed distribution of voiced periods, not a single pitch decision.
    corr = np.fft.irfft(power, axis=1)
    peak = corr[:, 40:201].argmax(axis=1) + 40
    periodic = corr[np.arange(len(peak)), peak] > 0.35 * corr[:, 0]
    if periodic.sum() < len(frames) // 3:
        raise ValueError("Insufficient periodic signal")
    distance = np.log(peak[periodic, None] / np.geomspace(40, 200, 24))
    periods = np.exp(-0.5 * (distance / 0.16) ** 2).mean(axis=0)
    return np.concatenate([envelope, 0.4 * np.linalg.norm(envelope) * periods / np.linalg.norm(periods)])


def descriptor(mode,raw):
    import numpy as np
    sample = _face(raw) if mode == "face" else _voice(raw)
    norm = np.linalg.norm(sample)
    if not np.isfinite(norm) or norm < 1e-5:
        raise ValueError("Insufficient signal")
    sample /= norm
    return sample


def resemblance(mode,views,sample):
    import numpy as np
    scores = [np.dot(view,sample) for view in views]
    threshold = 0.94 if mode == "face" else 0.96
    if max(scores) >= threshold and min(scores) >= threshold-0.06:
        return "similar"
    return "uncertain" if max(scores) >= threshold - 0.06 else "unknown"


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
