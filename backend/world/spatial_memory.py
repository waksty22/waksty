"""Consent-based spatial memory for Chappie.

Stores only explicit browser geolocation samples and textual visual place
observations. A GPS coordinate or visual resemblance is evidence, not proof
of identity. No background tracking is performed by this module.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
import uuid
from datetime import datetime, timezone
from typing import Any


def visible_place_sql(columns: set[str] | None = None) -> str:
    """Require the original owner's consent for any session or GPS data.

    Older visual-only schemas may omit one or both coordinate columns.
    Only fixed column names enter SQL, never user-provided identifiers.
    """
    visual = "place_memories.session_id IS NULL"
    for column in ("latitude", "longitude"):
        if columns is None or column in columns:
            visual += f" AND place_memories.{column} IS NULL"
    return f"""(({visual}) OR EXISTS (
        SELECT 1 FROM spatial_sessions AS consent_session
        WHERE consent_session.session_id=place_memories.session_id
          AND consent_session.user_id=place_memories.user_id
          AND consent_session.consented=1
    ))"""


_ACTIVE_SESSION = """EXISTS (
    SELECT 1 FROM spatial_sessions
    WHERE session_id=? AND user_id=? AND consented=1 AND ended_at IS NULL
)"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} invalide.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} invalide.") from exc
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"{name} hors limites.")
    return number


def _text(value: Any, name: str, limit: int, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{name} doit être du texte.")
    result = value.strip()
    if required and not result:
        raise ValueError(f"{name} est obligatoire.")
    if len(result) > limit:
        raise ValueError(f"{name} dépasse {limit} caractères.")
    return result


def init_spatial_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS spatial_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            device_label TEXT NOT NULL DEFAULT '',
            consented INTEGER NOT NULL DEFAULT 1 CHECK(consented IN (0,1)),
            started_at TEXT NOT NULL,
            ended_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_spatial_sessions_user
            ON spatial_sessions(user_id, started_at DESC);

        CREATE TABLE IF NOT EXISTS spatial_visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            accuracy_m REAL,
            altitude_m REAL,
            heading_deg REAL,
            speed_mps REAL,
            recorded_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'browser_geolocation',
            created_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES spatial_sessions(session_id)
                ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_spatial_visits_user_time
            ON spatial_visits(user_id, recorded_at);
        CREATE INDEX IF NOT EXISTS idx_spatial_visits_session
            ON spatial_visits(session_id, recorded_at);

        CREATE TABLE IF NOT EXISTS place_memories (
            place_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL,
            visual_signature TEXT NOT NULL DEFAULT '',
            session_id TEXT,
            latitude REAL,
            longitude REAL,
            confidence REAL NOT NULL DEFAULT 0.0,
            identity_status TEXT NOT NULL DEFAULT 'unconfirmed'
                CHECK(identity_status IN ('unconfirmed','candidate','confirmed')),
            candidate_place_id TEXT,
            similarity_score REAL NOT NULL DEFAULT 0.0,
            confirmation_evidence TEXT NOT NULL DEFAULT '',
            confirmed_at TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            observations_count INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_place_memories_user
            ON place_memories(user_id, last_seen_at DESC);
        CREATE INDEX IF NOT EXISTS idx_place_memories_scan
            ON place_memories(user_id, place_id);
    """)
    columns = {row[1] for row in db.execute("PRAGMA table_info(place_memories)").fetchall()}
    if "candidate_place_id" not in columns:
        db.execute("ALTER TABLE place_memories ADD COLUMN candidate_place_id TEXT")
    if "similarity_score" not in columns:
        db.execute("ALTER TABLE place_memories ADD COLUMN similarity_score REAL NOT NULL DEFAULT 0.0")
    if "confirmation_evidence" not in columns:
        db.execute("ALTER TABLE place_memories ADD COLUMN confirmation_evidence TEXT NOT NULL DEFAULT ''")
    if "confirmed_at" not in columns:
        db.execute("ALTER TABLE place_memories ADD COLUMN confirmed_at TEXT")
    db.commit()


def start_location_session(
    db: sqlite3.Connection, user_id: str, consented: bool,
    device_label: str = ""
) -> dict[str, Any]:
    if consented is not True:
        raise ValueError("Le consentement explicite est nécessaire.")
    now = _now()
    session_id = str(uuid.uuid4())
    db.execute(
        """INSERT INTO spatial_sessions
           (session_id,user_id,device_label,consented,started_at,created_at)
           VALUES (?,?,?,?,?,?)""",
        (session_id, user_id, _text(device_label, "Appareil", 80), 1, now, now),
    )
    db.commit()
    return {
        "session_id": session_id, "user_id": user_id,
        "started_at": now, "consented": True,
    }


def stop_location_session(
    db: sqlite3.Connection, user_id: str, session_id: str
) -> dict[str, Any]:
    session_id = _text(session_id, "Session", 80, True)
    row = db.execute(
        "SELECT * FROM spatial_sessions WHERE session_id=? AND user_id=?",
        (session_id, user_id),
    ).fetchone()
    if row is None:
        raise ValueError("Session de localisation introuvable.")
    now = _now()
    db.execute(
        "UPDATE spatial_sessions SET ended_at=? WHERE session_id=? AND user_id=?",
        (now, session_id, user_id),
    )
    db.commit()
    return {"session_id": session_id, "ended_at": now, "stopped": True}


def record_location(
    db: sqlite3.Connection, user_id: str, session_id: str,
    latitude: Any, longitude: Any, accuracy_m: Any = None,
    altitude_m: Any = None, heading_deg: Any = None, speed_mps: Any = None,
    recorded_at: str = ""
) -> dict[str, Any]:
    session_id = _text(session_id, "Session", 80, True)
    session = db.execute(
        """SELECT session_id FROM spatial_sessions
           WHERE session_id=? AND user_id=? AND consented=1 AND ended_at IS NULL""",
        (session_id, user_id),
    ).fetchone()
    if session is None:
        raise ValueError("Aucune session de localisation active et autorisée.")
    lat = _finite(latitude, "Latitude", -90, 90)
    lon = _finite(longitude, "Longitude", -180, 180)
    accuracy = None if accuracy_m is None else _finite(accuracy_m, "Précision", 0, 100000)
    if accuracy is not None and accuracy > 250:
        raise ValueError("Précision GPS insuffisante (plus de 250 m).")
    altitude = None if altitude_m is None else _finite(altitude_m, "Altitude", -12000, 100000)
    heading = None if heading_deg is None else _finite(heading_deg, "Cap", 0, 360)
    speed = None if speed_mps is None else _finite(speed_mps, "Vitesse", 0, 500)
    stamp = _text(recorded_at, "Horodatage", 64) or _now()
    # Avoid duplicate browser samples caused by repeated callbacks.
    previous = db.execute(
        """SELECT latitude,longitude,recorded_at FROM spatial_visits
           WHERE session_id=? AND user_id=? ORDER BY id DESC LIMIT 1""",
        (session_id, user_id),
    ).fetchone()
    if previous and previous["recorded_at"] == stamp:
        return {"stored": False, "reason": "duplicate_timestamp"}
    cursor = db.execute(
        f"""INSERT INTO spatial_visits
           (user_id,session_id,latitude,longitude,accuracy_m,altitude_m,
            heading_deg,speed_mps,recorded_at,source,created_at)
           SELECT ?,?,?,?,?,?,?,?,?,'browser_geolocation',? WHERE {_ACTIVE_SESSION}""",
        (user_id, session_id, lat, lon, accuracy, altitude, heading, speed, stamp, _now(),
         session_id, user_id),
    )
    if cursor.rowcount != 1:
        raise ValueError("Aucune session de localisation active et autorisée.")
    db.commit()
    return {"stored": True, "id": cursor.lastrowid, "latitude": lat, "longitude": lon,
            "accuracy_m": accuracy, "recorded_at": stamp}


def _normalized(value: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(char))


def _signature_tokens(normalized: str) -> set[str]:
    stopwords = {
        "avec", "dans", "pour", "une", "des", "les", "sur", "sous",
        "the", "and", "with", "from", "this", "that", "lieu", "image",
        "photo", "scene", "visible", "semble", "probablement",
    }
    return {
        token for token in re.findall(r"[^\W_]+", normalized)
        if (len(token) >= 3 or token.isdigit()) and token not in stopwords
    }


def _signature_similarity(first: str, second: str) -> float:
    # Similar façades cannot resolve contradictory room or street identifiers.
    first, second = _normalized(first), _normalized(second)
    for pattern in (r"\d+", r"\b(?:salle|porte|batiment|quai|hall|bloc|entree)\s+([a-z])\b",
                    r"\b(?:nord|sud|ouest|east|west|north|south)\b",
                    r"\b(?:entree|porte|sortie|aile|facade)\s+(est|ouest|nord|sud)\b"):
        left, right = set(re.findall(pattern, first)), set(re.findall(pattern, second))
        if left and right and left != right:
            return 0.0
    a, b = _signature_tokens(first), _signature_tokens(second)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    value = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(value), math.sqrt(max(0.0, 1 - value)))


def _visible_candidates(db, user_id):
    # Seek by stable ID. A recency cutoff can hide the actual match or a tie.
    after = ""
    while True:
        page = db.execute(
            f"""SELECT place_id,session_id,visual_signature,latitude,longitude,
                       identity_status,observations_count,confidence,label,updated_at
                FROM place_memories
                WHERE user_id=? AND place_id>? AND {visible_place_sql()}
                ORDER BY place_id LIMIT 250""",
            (user_id, after),
        ).fetchall()
        yield from page
        if len(page) < 250:
            return
        after = page[-1]["place_id"]


def _match_place(db, user_id, signature, label, lat, lon, session_id):
    best = None
    tied = False
    for candidate in _visible_candidates(db, user_id):
        if not isinstance(candidate["label"], str) or not isinstance(candidate["updated_at"], str):
            continue
        if not isinstance(candidate["observations_count"], int) or candidate["observations_count"] < 1:
            continue
        if label and candidate["label"] and _normalized(label) != _normalized(candidate["label"]):
            continue
        if not isinstance(candidate["visual_signature"], str):
            continue
        similarity = _signature_similarity(signature, candidate["visual_signature"])
        if similarity < 0.45 or (best and similarity < best["similarity"]):
            continue
        has_gps = candidate["latitude"] is not None
        if has_gps != (candidate["longitude"] is not None):
            continue
        try:
            _finite(candidate["confidence"], "Confiance", 0, 1)
            if has_gps:
                x = _finite(candidate["latitude"], "Latitude", -90, 90)
                y = _finite(candidate["longitude"], "Longitude", -180, 180)
                if lat is not None and _distance_meters(lat, lon, x, y) > 100:
                    continue
        except ValueError:
            continue
        if best and similarity == best["similarity"]:
            tied = True
            continue
        tied = False
        best = dict(candidate)
        best["similarity"] = similarity
        best["can_merge"] = (
            candidate["identity_status"] != "confirmed"
            and candidate["session_id"] == (session_id or None)
            and has_gps == (lat is not None)
        )
    return None if tied else best


def record_place_observation(
    db: sqlite3.Connection, user_id: str, description: str,
    latitude: Any = None, longitude: Any = None,
    label: str = "", visual_signature: str = "", confidence: Any = 0.0,
    session_id: str = ""
) -> dict[str, Any]:
    description = _text(description, "Description visuelle", 4000, True)
    label = _text(label, "Nom du lieu", 120)
    raw_signature = description if visual_signature is None or visual_signature == "" else visual_signature
    signature = _text(raw_signature, "Signature visuelle", 1000) or description.casefold()[:1000]
    conf = _finite(confidence, "Confiance", 0, 1)
    lat = None if latitude is None else _finite(latitude, "Latitude", -90, 90)
    lon = None if longitude is None else _finite(longitude, "Longitude", -180, 180)
    if (lat is None) != (lon is None):
        raise ValueError("Latitude et longitude doivent être fournies ensemble.")
    session_id = _text(session_id, "Session", 80)
    if session_id:
        active = db.execute(
            """SELECT session_id FROM spatial_sessions
               WHERE session_id=? AND user_id=? AND consented=1 AND ended_at IS NULL""",
            (session_id, user_id),
        ).fetchone()
        if active is None:
            raise ValueError(
                "La session associée doit être active, autorisée et appartenir à cet utilisateur."
            )
    elif lat is not None:
        raise ValueError(
            "Une session de localisation active et autorisée est nécessaire pour géolocaliser un lieu."
        )
    best_match = _match_place(db, user_id, signature, label, lat, lon, session_id)

    # Recheck at write time: the session can close during similarity ranking.
    guard = _ACTIVE_SESSION if session_id else "1"
    guard_args = (session_id, user_id) if session_id else ()
    now = _now()
    if best_match and best_match["can_merge"]:
        existing_id = best_match["place_id"]
        saved = db.execute(
            f"""SELECT description FROM place_memories
                WHERE user_id=? AND place_id=? AND updated_at=? AND {visible_place_sql()}""",
            (user_id, existing_id, best_match["updated_at"]),
        ).fetchone()
        if saved is None:
            raise ValueError("Le lieu ou la session a changé pendant l’observation.")
        merged_description = _text(saved["description"], "Description existante", 4000, True)
        if description.casefold() not in merged_description.casefold():
            merged_description += "\nObservation répétée : " + description
        # A separate candidate preserves both observations when a merge
        # would truncate text. Never trim away old or incoming evidence.
        best_match["can_merge"] = len(merged_description) <= 4000

    if best_match and best_match["can_merge"]:
        cursor = db.execute(
            f"""UPDATE place_memories
               SET description=?,label=?,confidence=MAX(confidence,?),
                   latitude=COALESCE(latitude,?),longitude=COALESCE(longitude,?),
                   identity_status='candidate',candidate_place_id=place_id,
                   similarity_score=?,observations_count=observations_count+1,
                   last_seen_at=?,updated_at=?
               WHERE place_id=? AND user_id=? AND session_id IS ?
                 AND identity_status!='confirmed' AND updated_at=? AND observations_count=? AND {guard}""",
            (merged_description, best_match["label"] or label, conf, lat, lon, best_match["similarity"], now, now,
             existing_id, user_id, session_id or None, best_match["updated_at"],
             best_match["observations_count"], *guard_args),
        )
        if cursor.rowcount != 1:
            raise ValueError("Le lieu ou la session a changé pendant l’observation.")
        db.commit()
        return {
            "place_id": existing_id,
            "label": best_match["label"] or label,
            "description": merged_description,
            "latitude": best_match["latitude"],
            "longitude": best_match["longitude"],
            "confidence": max(float(best_match["confidence"] or 0), conf),
            "identity_status": "candidate",
            "candidate_place_id": existing_id,
            "similarity_score": round(best_match["similarity"], 3),
            "observations_count": int(best_match["observations_count"] or 1) + 1,
        }

    if best_match:
        # Consent for the original session can also change during ranking.
        guard += f""" AND EXISTS (SELECT 1 FROM place_memories
            WHERE place_id=? AND user_id=? AND updated_at=? AND {visible_place_sql()})"""
        guard_args += (best_match["place_id"], user_id, best_match["updated_at"])

    identity_status = "candidate" if best_match else "unconfirmed"
    candidate_place_id = best_match["place_id"] if best_match else None
    similarity_score = best_match["similarity"] if best_match else 0.0
    place_id = "place-" + str(uuid.uuid4())
    # Text similarity proposes a candidate only; a person must confirm identity.
    cursor = db.execute(
        f"""INSERT INTO place_memories
           (place_id,user_id,label,description,visual_signature,session_id,latitude,longitude,
            confidence,identity_status,candidate_place_id,similarity_score,
            first_seen_at,last_seen_at,observations_count,created_at,updated_at)
           SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,? WHERE {guard}""",
        (place_id, user_id, label, description, signature, session_id or None,
         lat, lon, conf, identity_status, candidate_place_id, similarity_score,
         now, now, now, now, *guard_args),
    )
    if cursor.rowcount != 1:
        raise ValueError("Aucune session de localisation active et autorisée.")
    db.commit()
    return {"place_id": place_id, "label": label, "description": description,
            "latitude": lat, "longitude": lon, "confidence": conf,
            "identity_status": identity_status, "candidate_place_id": candidate_place_id,
            "similarity_score": round(similarity_score, 3), "observations_count": 1}


def confirm_place_identity(
    db: sqlite3.Connection, user_id: str, place_id: str,
    label: str, evidence: str
) -> dict[str, Any]:
    place_id = _text(place_id, "Identifiant du lieu", 100, True)
    label = _text(label, "Nom confirmé", 120, True)
    evidence = _text(evidence, "Preuve de confirmation", 1000, True)
    now = _now()
    cursor = db.execute(
        f"""UPDATE place_memories
           SET label=?,identity_status='confirmed',confidence=1.0,
               confirmation_evidence=?,confirmed_at=?,updated_at=?,last_seen_at=?
           WHERE place_id=? AND user_id=? AND {visible_place_sql()}""",
        (label, evidence, now, now, now, place_id, user_id),
    )
    if cursor.rowcount != 1:
        raise ValueError("Observation de lieu introuvable.")
    db.commit()
    return {
        "place_id": place_id, "label": label,
        "identity_status": "confirmed",
        "confirmation_evidence": evidence,
        "confirmed_at": now,
    }


def get_map_state(
    db: sqlite3.Connection, user_id: str, limit: int = 2000
) -> dict[str, Any]:
    limit = max(1, min(int(limit), 5000))
    visits = list(reversed(db.execute(
        """SELECT v.id,v.session_id,v.latitude,v.longitude,v.accuracy_m,
                  v.recorded_at,v.source,s.device_label
           FROM spatial_visits v
           JOIN spatial_sessions s ON s.session_id=v.session_id AND s.user_id=v.user_id AND s.consented=1
           WHERE v.user_id=? ORDER BY COALESCE(julianday(v.recorded_at), -1.0) DESC, v.id DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()))
    sessions = db.execute(
        """SELECT session_id,device_label,started_at,ended_at
           FROM spatial_sessions WHERE user_id=? AND consented=1 ORDER BY COALESCE(julianday(started_at), -1.0) DESC, session_id DESC LIMIT 100""",
        (user_id,),
    ).fetchall()
    places = db.execute(
        f"""SELECT place_id,label,description,session_id,latitude,longitude,confidence,
                  identity_status,candidate_place_id,similarity_score,confirmation_evidence,
                  confirmed_at,first_seen_at,last_seen_at,observations_count
           FROM place_memories WHERE user_id=? AND {visible_place_sql()}
           ORDER BY COALESCE(julianday(last_seen_at), -1.0) DESC, place_id DESC LIMIT 200""",
        (user_id,),
    ).fetchall()
    counts = db.execute(
        f"""SELECT
            (SELECT COUNT(*) FROM spatial_sessions WHERE user_id=? AND consented=1),
            (SELECT COUNT(*) FROM spatial_visits v JOIN spatial_sessions s
             ON s.session_id=v.session_id AND s.user_id=v.user_id AND s.consented=1
             WHERE v.user_id=?),
            (SELECT COUNT(*) FROM place_memories WHERE user_id=? AND {visible_place_sql()})""",
        (user_id, user_id, user_id),
    ).fetchone()
    return {
        "sessions": [dict(row) for row in sessions],
        "visits": [dict(row) for row in visits],
        "places": [dict(row) for row in places],
        "statistics": {
            "sessions": counts[0],
            "location_samples": counts[1],
            "known_place_observations": counts[2],
        },
        "tracking_requires_active_consent": True,
        "visual_identity_is_not_automatically_confirmed": True,
    }
