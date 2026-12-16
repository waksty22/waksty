import math
import random
import sqlite3
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.shared_brain import get_shared_brain_snapshot
from learning.sensory import init_sensory_tables
from learning.tones import teach_tone, recognize_tone, tone_frequency


def tone(hz, sample_rate=8000, amplitude=12000, phase=0):
    size = sample_rate // 4
    return struct.pack(f"<{size}h", *(
        round(amplitude * math.sin(math.tau * hz * i / sample_rate + phase)) for i in range(size)
    ))


@pytest.mark.parametrize("driver", ["sqlite", "libsql"])
def test_teaching_and_uncertain_recognition_across_restart(tmp_path, driver):
    def open_store():
        path = str(tmp_path / "tone.db")
        if driver == "libsql":
            from storage.libsql_adapter import adapt_libsql_connection
            return adapt_libsql_connection(pytest.importorskip("libsql").connect(path))
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    db = open_store()
    init_sensory_tables(db)
    with pytest.raises(ValueError):
        teach_tone(db, "owner", tone(440), 8000, "carillon", "essai", approved=1)
    original = teach_tone(db, "owner", tone(440), 8000, "carillon", "Essai annoté", approved=True)
    db.commit()
    db.close()
    db = open_store()
    try:
        changed = tone(441, 16000, amplitude=3000, phase=1.5)
        candidate = recognize_tone(db, "owner", changed, 16000)
        assert candidate["requires_confirmation"]
        assert candidate["candidate"] == "carillon"
        assert candidate["observation_id"] == original["observation_id"]
        assert recognize_tone(db, "other", changed, 16000)["candidate"] is None
        assert recognize_tone(db, "owner", tone(660), 8000)["candidate"] is None
        brain = get_shared_brain_snapshot(db, "owner")
        assert len(brain["sensory_observations"]) == 1 and not brain["world_entities"]
        assert not db.execute("SELECT 1 FROM sensory_observations WHERE typeof(content)='blob'").fetchall()
        teach_tone(db, "owner", tone(442), 8000, "minuteur", "Autre source", approved=True)
        conflict = recognize_tone(db, "owner", changed, 16000)
        assert conflict["conflict"] and conflict["candidate"] is None
        db.execute("UPDATE sensory_observations SET metadata_json='{}' WHERE content='minuteur'")
        assert recognize_tone(db, "owner", changed, 16000) == candidate
    finally:
        db.close()


def test_reject_noise_silence_complex_sounds_and_invalid_buffers():
    rng = random.Random(42)
    assert tone_frequency(bytes(4000), 8000) is None
    assert tone_frequency(rng.randbytes(4000), 8000) is None
    assert tone_frequency(tone(440) + tone(660), 8000) is None
    for payload in (b"", b"x" * 3001, b"x" * 16002):
        with pytest.raises(ValueError):
            tone_frequency(payload, 8000)


def test_authenticated_routes_never_save_audio_or_unsupervised_labels(tmp_path, monkeypatch):
    import base64
    import server
    from fastapi import HTTPException

    path = tmp_path / "tone-api.db"
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    with server.db_connection() as db:
        init_sensory_tables(db)
    encoded = base64.b64encode(tone(523)).decode()
    data = dict(sample_rate=8000, pcm16_base64=encoded)
    lesson = server.ToneLesson(**data, label="cloche", evidence="Référence synthétique")
    for owner in ("other", "creator"):
        with pytest.raises(HTTPException) as error:
            server.api_teach_tone(lesson, auth=owner)
        assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        server.api_recognize_tone(server.ToneSample(sample_rate=8000, pcm16_base64="!"), auth="creator")
    assert error.value.status_code == 422
    lesson.supervisor_approved = True
    learned = server.api_teach_tone(lesson, auth="creator")
    result = server.api_recognize_tone(server.ToneSample(**data), auth="creator")
    assert result["observation_id"] == learned["observation_id"]
    assert encoded not in str(learned)
    with server.db_connection() as db:
        assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 1
        assert not any(encoded in line for line in db.iterdump())
