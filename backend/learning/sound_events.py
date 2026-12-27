"""Supervised short non-speech events. Store coarse time/band energy, never PCM."""

from math import isfinite, sqrt

from .sensory import _load_strict_metadata, _require_user_id, record_observation
from .tones import _label

SOURCE = "supervised_sound_event_v1"


def signature(pcm, sample_rate):
    import numpy as np

    if sample_rate != 16000 or not 6400 <= len(pcm) <= 32000 or len(pcm) % 2:
        raise ValueError("Extrait PCM mono 16 kHz de 0,2 à 1 seconde requis.")
    x = np.frombuffer(pcm, "<i2").astype(float) / 32768
    if np.mean(abs(x) > 0.995) > 0.01:
        raise ValueError("Saturation.")
    x -= x.mean()
    frames = np.lib.stride_tricks.sliding_window_view(x, 320)[::160]
    level = frames.std(axis=1)
    peak = level.max()
    active = np.flatnonzero(level > max(0.006, peak * 0.12))
    if peak < 0.018 or len(active) < 4 or np.percentile(level, 10) > 0.65 * peak:
        raise ValueError("Bruit trop uniforme ou trop faible.")
    frames = frames[active[0] : active[-1] + 1]
    # The experiment excludes speech. Abstain on sustained periodic signals too.
    power = abs(np.fft.rfft(frames * np.hanning(320), 640)) ** 2
    ac = np.fft.irfft(power)
    periodic = ac[:, 40:161].max(axis=1) > 0.38 * ac[:, 0]
    if periodic.mean() > 0.6:
        raise ValueError("Utilise un bruit non vocal et non périodique.")
    energy = np.add.reduceat(power, [3, 10, 20, 40, 80, 160, 240], axis=1)
    cells = np.array(
        [
            energy[group].mean(axis=0)
            for group in np.array_split(np.arange(len(frames)), min(8, len(frames)))
        ]
    )
    cells = cells[np.linspace(0, len(cells) - 1, 8).round().astype(int)]
    values = np.sqrt(cells.ravel())
    norm = np.linalg.norm(values)
    if not norm > 0:
        raise ValueError("Signal insuffisant.")
    return {"duration": len(frames), "bands": (values / norm).round(5).tolist()}


def examples(db, owner):
    rows = db.execute(
        """SELECT content, observation_id, metadata_json FROM sensory_observations
        WHERE user_id=? AND source=? AND modality='audio' ORDER BY created_at DESC""",
        (_require_user_id(owner), SOURCE),
    )
    for row in rows:
        try:
            meta = _load_strict_metadata(row["metadata_json"])
        except ValueError:
            continue
        bands = meta.get("bands")
        if (
            meta.get("supervisor_approved") is True
            and meta.get("raw_audio_persisted") is False
            and _label(meta.get("evidence"), 500)
            and _label(row["content"], 80)
            and type(meta.get("duration")) is int
            and 4 <= meta["duration"] <= 99
            and isinstance(bands, list)
            and len(bands) == 56
            and all(
                type(v) in (float, int) and 0 <= v <= 1 and isfinite(v) for v in bands
            )
            and abs(sum(v * v for v in bands) - 1) < 0.001
        ):
            yield row, meta


def sound_event(
    db, owner, pcm, sample_rate, *, label=None, evidence=None, approved=False
):
    if approved is not True or (
        label is not None and not (_label(label, 80) and _label(evidence, 500))
    ):
        raise ValueError("Accord et leçon explicites requis.")
    sig = signature(pcm, sample_rate)
    matches = {}
    for row, ref in examples(db, owner):
        ratio = sig["duration"] / ref["duration"]
        if not 0.67 <= ratio <= 1.5:
            continue
        distance = sqrt(sum((a - b) ** 2 for a, b in zip(sig["bands"], ref["bands"])))
        key = row["content"].casefold()
        if distance < 0.36 and (key not in matches or distance < matches[key][0]):
            matches[key] = (distance, row["content"], row["observation_id"])
    result = dict(
        candidate=None,
        conflict=False,
        observation_id=None,
        learned=False,
        requires_confirmation=True,
    )
    if matches:
        distance, name, oid = min(matches.values())
        if (
            len(matches) > 1
            or distance > 0.26
            or (label and name.casefold() != label.strip().casefold())
        ):
            return dict(result, conflict=True)
        return dict(result, candidate=name, observation_id=oid)
    if label is not None:
        saved = record_observation(
            db,
            owner,
            "audio",
            label.strip(),
            SOURCE,
            confidence=0.0,
            metadata={
                **sig,
                "supervisor_approved": True,
                "evidence": evidence.strip(),
                "semantic_analysis_performed": False,
                "raw_audio_persisted": False,
            },
        )
        return dict(
            result,
            candidate=label.strip(),
            observation_id=saved["observation_id"],
            learned=True,
        )
    return result
