"""Isolated adapter for the normal brain's explicit, non-biometric tone lessons."""
import re
from urllib.parse import unquote

from learning.sound_events import examples, sound_event
from learning.tones import SOURCE, recognize_tone, teach_tone
from learning.sensory import _load_strict_metadata


def known_tones(db, owner):
    for row in db.execute(
        """SELECT content, metadata_json FROM sensory_observations
           WHERE user_id=? AND source=? AND modality='audio' ORDER BY created_at DESC""",
        (owner, SOURCE),
    ):
        try:
            meta = _load_strict_metadata(row["metadata_json"])
        except ValueError:
            continue
        hz = meta.get("frequency_hz")
        if (meta.get("supervisor_approved") is True and meta.get("raw_audio_persisted") is False
                and type(hz) in (float, int) and 100 <= hz <= 3000 and meta.get("evidence")
                and row["content"]):
            yield row["content"]


def recall_names(db, owner, text):
    question = " ".join(text.casefold().replace("’", "'").strip(" ?.!").split())
    if not re.fullmatch(
        r"quels (?:sons|bruits|bips|signaux) (?:as-tu appris|connais-tu|reconnais-tu|tu connais|tu as appris)",
        question,
    ):
        return None
    names = []
    for name in known_tones(db, owner):
        if name not in names:
            names.append(name)
        if len(names) == 10:
            break
    events = []
    if "sons" in question or "bruits" in question:
        for row, _ in examples(db, owner):
            if row["content"] not in events:
                events.append(row["content"])
            if len(events)==10:
                break
    if events:
        return ("Tonalités — " + ", ".join(names) + ". " if names else "") + "Bruits appris — " + ", ".join(events) + "."
    if not names:
        return "Je n’ai pas encore appris de son stable."
    return "Tu m’as appris ces tonalités — " + ", ".join(names) + "."


def register_tones(app, authenticate, workspace, database, owner):
    from fastapi import Header, HTTPException, Request
    from starlette.concurrency import run_in_threadpool

    def process(pcm, label, event):
        with database(workspace) as db:
            if label:
                db.execute("BEGIN IMMEDIATE")
            if event:
                result = sound_event(db, owner, pcm, 16000, label=label or None,
                                     evidence="Bruit explicitement enseigné en recette", approved=True)
                if label and result["conflict"]:
                    raise HTTPException(409, "Bruit déjà associé ou ambigu.")
                return result
            result = recognize_tone(db, owner, bytes(pcm), 16000)
            if not label:
                return result
            if result["conflict"] or result["candidate"]:
                if result["candidate"] and result["candidate"].casefold() == label.casefold():
                    return {**result, "learned": False}
                raise HTTPException(409, "Tonalité déjà associée à un autre nom.")
            saved = teach_tone(db, owner, bytes(pcm), 16000, label,
                               "Étiquette explicitement enseignée en recette", approved=True)
            return {**result, "candidate": label, "observation_id": saved["observation_id"], "learned": True}

    @app.post("/recipe/tones/{action}")
    async def tone(action: str, request: Request, authorization: str = Header(default=""),
                   x_recipe_tone: str = Header(default="", max_length=480),
                   x_recipe_consent: str = Header(default="")):
        authenticate(authorization)
        if x_recipe_consent != "yes":
            raise HTTPException(403, "Accord requis pour cet extrait.")
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "PCM 16 kHz requis.")
        if action not in ("teach", "recognize") or bool(x_recipe_tone) != (action == "teach"):
            raise HTTPException(422, "Action ou nom invalide.")
        pcm = bytearray()
        async for part in request.stream():
            if len(pcm) + len(part) > 32000:
                raise HTTPException(413, "Extrait trop long.")
            pcm.extend(part)
        try:
            label = unquote(x_recipe_tone, errors="strict").strip()
            if action == "teach" and not re.fullmatch(r"[^\W\d_][\w ’'-]{0,79}", label):
                raise ValueError("Invalid label")
            kind = request.headers.get("x-recipe-sound","tone")
            if kind not in ("tone","event"):
                raise ValueError("Invalid sound type")
            return await run_in_threadpool(process, pcm, label, kind=="event")
        except ValueError:
            raise HTTPException(422, "Utilise un nom simple et un son stable sans voix.") from None
        finally:
            pcm[:] = bytes(len(pcm))
