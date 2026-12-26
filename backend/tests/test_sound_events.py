"""Non-biometric, procedurally generated transients with no recorded samples."""

import sqlite3

import pytest

from learning.sensory import init_sensory_tables
from learning.sound_events import sound_event

np = pytest.importorskip("numpy")


def transient(gain=1, shift=0, low=False, seed=35):
    rng = np.random.default_rng(seed)
    signal = np.zeros(12000)
    for start in [1600, 5400]:
        noise = rng.normal(size=2100)
        if low:
            noise = np.convolve(noise, np.ones(10) / 3, mode="same")
        signal[start + shift : start + shift + 2100] = noise * np.exp(
            -np.arange(2100) / 840
        )
    return (gain * signal * 6200).astype("<i2").tobytes()


def test_event_recall_boundaries():
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        init_sensory_tables(db)

        def hear(pcm, who="a", **kwargs):
            return sound_event(db, who, pcm, 16000, approved=True, **kwargs)

        with pytest.raises(ValueError):
            sound_event(db, "a", transient(), 16000)
        for raw in (
            bytes(16000),
            bytes(30),
            (10000 * np.sin(np.arange(8000) * 0.05)).astype("<i2").tobytes(),
        ):
            with pytest.raises(ValueError):
                hear(raw)
        assert not hear(transient())["candidate"]
        assert hear(transient(), label="kasol", evidence="pair")["learned"]
        assert not hear(transient(), label="kasol", evidence="pair")["learned"]
        assert hear(transient(0.5, 160, seed=77))["candidate"] == "kasol"
        assert not hear(transient(), "b")["candidate"]
        assert hear(transient(), label="renamed", evidence="conflict")["conflict"]
        assert not hear(transient(low=True))["candidate"]
        assert hear(transient(low=True), label="pivola", evidence="low")["learned"]
        assert hear(transient(0.75, 320, True))["candidate"] == "pivola"
        assert (
            db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 2
        )
