"""Shared lexical cues and deterministic transition. Callers own persistence."""

import math
import re
from datetime import datetime, timezone


def cues(message: str) -> tuple[bool, ...]:
    msg = message.casefold()

    positive = (
        "merci",
        "bravo",
        "super",
        "content",
        "heureux",
        "bien joué",
        "ça marche",
        "réussi",
        "génial",
    )
    negative = (
        "triste",
        "ça va mal",
        "je souffre",
        "déçu",
        "déçue",
        "fatigué",
        "fatiguée",
        "seul",
        "seule",
        "angoissé",
        "angoissée",
        "malheureux",
        "malheureuse",
        "mécontent",
        "mécontente",
    )
    threat = (
        "danger",
        "menace",
        "peur",
        "effrayant",
        "effrayante",
        "urgence",
    )
    curious = (
        "pourquoi",
        "comment",
        "explique",
        "apprendre",
        "comprendre",
        "découvrir",
        "comment fonctionne",
    )
    correction = (
        "tu te trompes",
        "c'est faux",
        "erreur",
        "incorrect",
        "ça ne marche pas",
    )

    def matched(words: tuple[str, ...]) -> bool:
        for word in words:
            # Match whole lexical items: "mécontent" must not trigger the
            # positive cue "content", and "malheureux" must not trigger
            # "heureux".
            pattern = re.compile(
                rf"(?<!\w){re.escape(word)}(?!\w)",
                flags=re.UNICODE,
            )
            for match in pattern.finditer(msg):
                left = max(msg.rfind(mark, 0, match.start()) for mark in ".!?;,\n") + 1
                right_candidates = [
                    position
                    for mark in ".!?;,\n"
                    if (position := msg.find(mark, match.end())) != -1
                ]
                right = min(right_candidates) if right_candidates else len(msg)
                clause = msg[left:right]
                prefix = msg[left : match.start()]

                # Scope negation to the cue itself. Searching the whole clause
                # incorrectly suppresses a later positive cue in sentences such
                # as "je ne suis pas content mais je suis heureux".
                circumfix = (
                    r"\bne\s+(?:\w+\s+){0,3}pas(?:\s+du\s+tout)?\s*$",
                    r"\bn['’]\w+\s+pas(?:\s+du\s+tout)?\s*$",
                )
                direct = (
                    r"\bpas(?:\s+du\s+tout)?\s*$",
                    r"\bjamais\s*$",
                    r"\baucun(?:e)?(?:\s+\w+)?\s*$",
                )
                if any(re.search(item, prefix) for item in (*circumfix, *direct)):
                    continue
                return True
        return False

    # Text evidence is immutable across optimistic concurrency retries.
    has_positive = matched(positive)
    has_negative = matched(negative)
    has_threat = matched(threat)
    has_curious = matched(curious)
    has_correction = matched(correction)

    return has_positive, has_negative, has_threat, has_curious, has_correction


def transition(em, signals, instant):
    has_positive, has_negative, has_threat, has_curious, has_correction = signals
    joy = float(em["joy"])
    fear = float(em["fear"])
    curiosity = float(em["curiosity"])
    frustration = float(em["frustration"])
    sadness = float(em["sadness"])
    energy = float(em["energy"])

    elapsed_minutes = 0.0
    try:
        previous = datetime.fromisoformat(str(em.get("updated_at", "")))
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=timezone.utc)
        elapsed_minutes = max(
            0.0,
            min(
                7 * 24 * 60,
                (instant - previous).total_seconds() / 60.0,
            ),
        )
    except (TypeError, ValueError, OverflowError):
        previous = None
        elapsed_minutes = 0.0

    decay = math.pow(0.5, elapsed_minutes / 180.0)
    joy *= decay
    fear *= decay
    curiosity *= decay
    frustration *= decay
    sadness *= decay
    energy = min(100.0, energy + elapsed_minutes * 0.25)

    valence = 0.0
    arousal = 0.0
    event = "neutre"
    if has_positive:
        joy += 3.5
        sadness -= 1.5
        fear -= 1.0
        valence += 0.6
        arousal += 0.2
        event = "signal positif"
    if has_negative:
        sadness += 3.0
        joy -= 1.5
        valence -= 0.5
        arousal += 0.15
        event = "signal de difficulté"
    if has_threat:
        fear += 3.0
        sadness += 1.0
        joy -= 1.0
        valence -= 0.4
        arousal += 0.5
        event = "signal de menace"
    if has_curious:
        curiosity += 4.0
        event = "signal de curiosité"
    if has_correction:
        curiosity += 2.0
        frustration += 0.5
        event = "correction à examiner"

    energy -= 1.5
    vals = {
        key: max(0.0, min(100.0, float(value)))
        for key, value in {
            "joy": joy,
            "fear": fear,
            "curiosity": curiosity,
            "frustration": frustration,
            "sadness": sadness,
            "energy": energy,
        }.items()
    }

    # Ensure the version token always changes, even if two updates occur
    # within the same clock tick or the host clock moves slightly backward.
    now_dt = instant
    if previous is not None and now_dt <= previous:
        from datetime import timedelta

        now_dt = previous + timedelta(microseconds=1)
    now = now_dt.isoformat()

    return vals, event, valence, arousal, now
