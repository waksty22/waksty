"""V24 — Cross-modal perception linking.

Links nearby audio and vision observations as reviewable co-occurrence candidates.
A temporal match is NOT treated as proof that both senses refer to the same object.
Only explicit teaching/validation may promote a candidate into learned knowledge.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterator

from .sensory import _load_strict_metadata

MAX_WINDOW_SECONDS = 300
DEFAULT_WINDOW_SECONDS = 120


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_user_id(user_id: str) -> str:
    if not isinstance(user_id, str):
        raise ValueError("Identifiant utilisateur invalide.")
    user_id = user_id.strip()
    if not user_id or len(user_id) > 80:
        raise ValueError("Identifiant utilisateur invalide.")
    return user_id


def _load_strict_object(raw: Any) -> dict[str, Any]:
    """Apply the same byte, Unicode and duplicate-key checks to all evidence."""
    try:
        return _load_strict_metadata(raw)
    except ValueError as exc:
        raise ValueError("Objet JSON invalide.") from exc


def observation_session(row: Any) -> str | None:
    """Return a validated optional session, rejecting non-semantic receipts."""
    if row["source"] == "live_camera_frame_received_by_server":
        raise ValueError("Une réception technique de caméra ne peut pas devenir un fait appris.")
    for key in ("observation_id", "content", "source", "created_at"):
        if not isinstance(row[key], str) or not row[key].strip():
            raise ValueError("Observation sensorielle invalide.")
    try:
        metadata = _load_strict_metadata(row["metadata_json"])
    except ValueError as exc:
        raise ValueError("Les métadonnées sensorielles sont invalides.") from exc
    if metadata.get("semantic_analysis_performed", True) is not True:
        raise ValueError("Une observation non analysée ne peut pas devenir un fait appris.")
    if "session_id" not in metadata:
        return None
    session = metadata["session_id"]
    if not isinstance(session, str) or not session.strip() or len(session) > 128:
        raise ValueError("Session sensorielle invalide.")
    return session


def observation_digest(row: Any) -> str:
    """Bind the full immutable source, including text beyond the UI excerpt."""
    fields = ("observation_id", "modality", "content", "source", "confidence", "created_at", "metadata_json")
    encoded = json.dumps([row[field] for field in fields], separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _observation_page(db, owner, observation_id, window, before=None):
    """Fetch the source and first indexed page together, without repeating metadata."""
    fields = """observation_id, modality, content, source, confidence, created_at,
                metadata_json, julianday(created_at) AS instant, rowid AS position"""
    anchor = f"SELECT {fields} FROM current_row" if before is None else ""
    seek = "" if before is None else " AND (julianday(created_at), rowid) < (?, ?)"
    # The extra second accounts for SQLite's timestamp precision. The actual
    # cutoff, session, metadata and digest still use the original Python checks.
    return db.execute(
        f"""WITH current_row AS (
                SELECT rowid AS rowid, * FROM sensory_observations
                WHERE observation_id=? AND user_id=?
            )
            {anchor} {"UNION ALL" if anchor else ""}
            SELECT * FROM (
                SELECT {fields} FROM sensory_observations
                WHERE user_id=? AND modality=(SELECT CASE modality WHEN 'audio' THEN 'vision'
                                                  WHEN 'vision' THEN 'audio' END FROM current_row)
                  AND julianday(created_at) BETWEEN
                      (SELECT julianday(created_at) FROM current_row) - (? / 86400.0)
                      AND (SELECT julianday(created_at) FROM current_row) + (? / 86400.0)
                  AND source <> 'live_camera_frame_received_by_server' {seek}
                ORDER BY julianday(created_at) DESC, rowid DESC LIMIT 20
            )""", (observation_id, owner, owner, window + 1, window + 1, *(before or ())),
    ).fetchall()


def _nearby_observations(db, owner, observation_id, window, rows) -> Iterator[Any]:
    while True:
        yield from rows
        if len(rows) < 20:
            return
        before = (rows[-1]["instant"], rows[-1]["position"])
        rows = _observation_page(db, owner, observation_id, window, before)


def init_perception_fusion_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS perception_fusion_candidates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            audio_observation_id TEXT NOT NULL,
            vision_observation_id TEXT NOT NULL,
            time_delta_seconds REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'candidate'
                CHECK(status IN ('candidate','confirmed','rejected')),
            evidence_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            UNIQUE(user_id, audio_observation_id, vision_observation_id),
            FOREIGN KEY(audio_observation_id)
                REFERENCES sensory_observations(observation_id) ON DELETE CASCADE,
            FOREIGN KEY(vision_observation_id)
                REFERENCES sensory_observations(observation_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_perception_fusion_user
            ON perception_fusion_candidates(user_id, created_at DESC);
    """)


def link_temporally_cooccurring_observation(
    db: sqlite3.Connection,
    user_id: str,
    observation_id: str,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> list[dict[str, Any]]:
    """Create cautious cross-modal candidates around one new observation."""
    user_id = _require_user_id(user_id)
    if not isinstance(observation_id, str) or not observation_id.strip():
        raise ValueError("Identifiant d’observation invalide.")
    if isinstance(window_seconds, bool) or not isinstance(window_seconds, int):
        raise ValueError("La fenêtre temporelle doit être un entier.")
    if window_seconds < 1:
        raise ValueError("La fenêtre temporelle doit être au moins égale à une seconde.")
    window = min(window_seconds, MAX_WINDOW_SECONDS)
    page = _observation_page(db, user_id, observation_id, window)
    if not page or page[0]["observation_id"] != observation_id:
        raise ValueError("Observation sensorielle introuvable.")
    current = page[0]
    if current["modality"] not in {"audio", "vision"}:
        return []
    try:
        current_session_id = observation_session(current)
        current_time = datetime.fromisoformat(current["created_at"])
        if current_time.tzinfo is None:
            current_time = current_time.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return []

    current_digest = observation_digest(current)
    pending = []
    for other in _nearby_observations(db, user_id, observation_id, window, page[1:]):
        try:
            if observation_session(other) != current_session_id:
                continue
        except ValueError:
            continue
        try:
            other_time = datetime.fromisoformat(other["created_at"])
            if other_time.tzinfo is None:
                other_time = other_time.replace(tzinfo=timezone.utc)
            delta = abs((current_time - other_time).total_seconds())
        except (TypeError, ValueError):
            continue
        if delta > window:
            continue
        audio_id = observation_id if current["modality"] == "audio" else other["observation_id"]
        vision_id = observation_id if current["modality"] == "vision" else other["observation_id"]
        evidence = {
            "rule": "temporal_cooccurrence_only",
            "source_sha256": {
                current["modality"]: current_digest,
                other["modality"]: observation_digest(other),
            },
            "warning": "Temporal proximity does not prove semantic identity.",
            "audio_excerpt": (current["content"] if current["modality"] == "audio" else other["content"])[:500],
            "vision_excerpt": (current["content"] if current["modality"] == "vision" else other["content"])[:500],
        }
        pending.append((user_id, audio_id, vision_id, delta,
                        json.dumps(evidence, ensure_ascii=False), _now().isoformat()))
        if len(pending) == 20:
            break
    if not pending:
        return []

    # RETURNING order is unspecified. Reassemble by pair, using the durable
    # status and original delta on conflicts, without rewriting reviewed rows.
    columns = "id,audio_observation_id,vision_observation_id,status,time_delta_seconds"
    slots = ",".join(["(?,?,?,?,'candidate',?,?)"] * len(pending))
    inserted = db.execute(
        f"""INSERT OR IGNORE INTO perception_fusion_candidates
            (user_id,audio_observation_id,vision_observation_id,
             time_delta_seconds,status,evidence_json,created_at)
            VALUES {slots} RETURNING {columns}""",
        tuple(value for item in pending for value in item),
    ).fetchall()
    pairs = [(item[1], item[2]) for item in pending]
    stored = {(row["audio_observation_id"], row["vision_observation_id"]): row for row in inserted}
    new = set(stored)
    missing = [pair for pair in pairs if pair not in new]
    if missing:
        slots = ",".join(["(?,?)"] * len(missing))
        rows = db.execute(
            f"""SELECT {columns} FROM perception_fusion_candidates
                WHERE user_id=? AND (audio_observation_id,vision_observation_id) IN (VALUES {slots})""",
            (user_id, *(value for pair in missing for value in pair)),
        ).fetchall()
        stored.update({(row["audio_observation_id"], row["vision_observation_id"]): row for row in rows})
    created = []
    for pair in pairs:
        if pair not in stored:
            continue
        persisted = stored[pair]
        created.append({
            "id": persisted["id"], "audio_observation_id": pair[0], "vision_observation_id": pair[1],
            "time_delta_seconds": round(float(persisted["time_delta_seconds"]), 3),
            "status": persisted["status"], "created": pair in new,
            "requires_validation": persisted["status"] == "candidate",
        })
    return created


def list_perception_fusions(
    db: sqlite3.Connection, user_id: str, limit: int = 50
) -> list[dict[str, Any]]:
    user_id = _require_user_id(user_id)
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("La limite doit être un entier.")
    if limit < 1:
        raise ValueError("La limite doit être un entier positif.")
    limit = min(limit, 100)
    rows = db.execute(
        """SELECT id,audio_observation_id,vision_observation_id,
                  time_delta_seconds,status,evidence_json,created_at
           FROM perception_fusion_candidates
           WHERE user_id=? ORDER BY COALESCE(julianday(created_at), -1.0) DESC, id DESC LIMIT ?""",
        (user_id, limit),
    ).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        raw_evidence = item.pop("evidence_json")
        try:
            parsed_evidence = _load_strict_object(raw_evidence)
        except ValueError:
            parsed_evidence = None
        evidence_valid = parsed_evidence is not None
        item["evidence"] = parsed_evidence if evidence_valid else None
        item["evidence_valid"] = evidence_valid
        result.append(item)
    return result



def review_perception_fusion(
    db: sqlite3.Connection,
    user_id: str,
    candidate_id: int,
    decision: str,
    evidence: str,
) -> dict[str, Any]:
    """Record an explicit human review without promoting a candidate to world knowledge."""
    user_id = _require_user_id(user_id)
    if (
        isinstance(candidate_id, bool)
        or not isinstance(candidate_id, int)
        or not 1 <= candidate_id <= 2**63 - 1
    ):
        raise ValueError("Identifiant de rapprochement invalide.")

    if not isinstance(decision, str):
        raise ValueError("La décision doit être confirm ou reject.")
    decision = decision.strip().casefold()
    if decision not in {"confirm", "reject"}:
        raise ValueError("La décision doit être confirm ou reject.")

    if not isinstance(evidence, str):
        raise ValueError("Une preuve de validation (1 à 1000 caractères) est obligatoire.")
    evidence = evidence.strip()
    if not evidence or len(evidence) > 1000:
        raise ValueError("Une preuve de validation (1 à 1000 caractères) est obligatoire.")

    row = db.execute(
        """SELECT id, status, evidence_json
           FROM perception_fusion_candidates
           WHERE id=? AND user_id=?""",
        (candidate_id, user_id),
    ).fetchone()
    if row is None:
        raise ValueError("Candidat de rapprochement introuvable.")

    if row["status"] != "candidate":
        raise ValueError("Ce candidat a déjà été examiné et ne peut plus être modifié.")

    try:
        stored_evidence = _load_strict_object(row["evidence_json"])
    except ValueError as exc:
        raise ValueError("Les preuves du rapprochement sont corrompues.") from exc

    reviewed_at = _now().isoformat()
    stored_evidence["human_review"] = {
        "decision": decision,
        "evidence": evidence,
        "reviewed_at": reviewed_at,
    }
    status = "confirmed" if decision == "confirm" else "rejected"
    cursor = db.execute(
        """UPDATE perception_fusion_candidates
           SET status=?, evidence_json=?
           WHERE id=? AND user_id=? AND status='candidate' AND evidence_json=?""",
        (
            status,
            json.dumps(stored_evidence, ensure_ascii=False, allow_nan=False),
            candidate_id,
            user_id,
            row["evidence_json"],
        ),
    )
    if cursor.rowcount != 1:
        raise ValueError("Le candidat a été examiné entre-temps.")

    return {
        "id": candidate_id,
        "status": status,
        "evidence": stored_evidence,
        "world_knowledge_promoted": False,
    }
