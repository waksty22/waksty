"""Supervised recognition of isolated steady tones, independent of speech services."""
import math
import struct

from .sensory import _load_strict_metadata, _require_user_id, record_observation

SOURCE = "supervised_tone_v1"


def tone_frequency(pcm: bytes, sample_rate: int) -> float | None:
    """Mono signed little-endian PCM16, 0.1–1 second. Reject weak or complex sounds."""
    if type(sample_rate) is not int or sample_rate not in (8000, 16000, 24000, 48000):
        raise ValueError("Fréquence d’échantillonnage non prise en charge.")
    if (not isinstance(pcm, bytes) or len(pcm) % 2
            or not sample_rate // 5 <= len(pcm) <= sample_rate * 2):
        raise ValueError("Extrait PCM16 invalide.")
    size = len(pcm) // 2
    raw = struct.unpack(f"<{size}h", pcm)
    center = sum(raw) / size
    signal = [v - center for v in raw]
    energy = sum(x*x for x in signal)
    if energy < size * 100**2:
        return None
    crossings = [i - y / (y - x) for i, (x, y) in enumerate(zip(signal, signal[1:]), 1)
                 if x <= 0 < y]
    if len(crossings) < 8:
        return None
    hz = (len(crossings) - 1) * sample_rate / (crossings[-1] - crossings[0])
    if not 100 <= hz <= 3000:
        return None
    # A crossing count alone can turn noise into a fictitious match. Verify
    # that one sinusoid explains at least 90% of the centered signal energy.
    step = math.tau * hz / sample_rate
    real = sum(x * math.cos(step*i) for i, x in enumerate(signal))
    imag = sum(x * math.sin(step*i) for i, x in enumerate(signal))
    if 2 * (real*real + imag*imag) < 0.90 * size * energy:
        return None
    return round(hz, 2)


def _label(value, limit):
    return isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= limit


def teach_tone(db, user_id, pcm, sample_rate, label, evidence, *, approved=False):
    """Persist an explicit lesson in sensory memory, never the audio samples."""
    if approved is not True or not _label(label, 80) or not _label(evidence, 500):
        raise ValueError("Nom, preuve et approbation explicite requis.")
    hz = tone_frequency(pcm, sample_rate)
    if hz is None:
        raise ValueError("Le son ne contient pas une tonalité stable.")
    return record_observation(
        db, user_id, "audio", label.strip(), SOURCE, confidence=0.0,
        metadata={"frequency_hz": hz, "evidence": evidence.strip(),
                  "supervisor_approved": True, "semantic_analysis_performed": False,
                  "raw_audio_persisted": False},
    )


def recognize_tone(db, user_id, pcm, sample_rate):
    """Offer a candidate within 1% of a lesson. Conflicting labels force abstention."""
    owner = _require_user_id(user_id)
    hz = tone_frequency(pcm, sample_rate)
    result = {"frequency_hz": hz, "candidate": None, "observation_id": None,
              "requires_confirmation": True, "conflict": False}
    if hz is None:
        return result
    after = ""
    while True:
        rows = db.execute(
            """SELECT observation_id,content,metadata_json FROM sensory_observations
               WHERE user_id=? AND modality='audio' AND source=? AND observation_id>?
               ORDER BY observation_id LIMIT 100""", (owner, SOURCE, after),
        ).fetchall()
        for row in rows:
            try:
                meta = _load_strict_metadata(row["metadata_json"])
            except ValueError:
                continue
            reference = meta.get("frequency_hz")
            if (meta.get("supervisor_approved") is not True
                    or not _label(meta.get("evidence"), 500) or not _label(row["content"], 80)
                    or type(reference) not in (int, float) or not 100 <= reference <= 3000
                    or abs(reference - hz) > reference * 0.01):
                continue
            if result["candidate"] and row["content"].casefold() != result["candidate"].casefold():
                return dict(result, conflict=True, candidate=None, observation_id=None)
            result.update(candidate=row["content"], observation_id=row["observation_id"])
        if len(rows) < 100:
            return result
        after = rows[-1]["observation_id"]
