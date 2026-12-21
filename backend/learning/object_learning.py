"""Progressive object learning for Chappie.

Properties are stored per user with explicit provenance. A visual description
never becomes a learned property unless a teaching/validation action records it.
"""
from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from typing import Any

ALLOWED_PROPERTY_KEYS = {
    "couleur", "forme", "taille", "matiere", "texture",
    "poids", "temperature", "fonction", "usage", "etat",
    "categorie", "son", "odeur", "gout", "autre",
}
MAX_VALUE_LENGTH = 500
MAX_EVIDENCE_LENGTH = 1000


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_object_learning_tables(db: sqlite3.Connection) -> None:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS object_properties (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            object_id TEXT NOT NULL,
            property_key TEXT NOT NULL,
            property_value TEXT NOT NULL,
            source_type TEXT NOT NULL CHECK(source_type IN ('taught','observed','confirmed')),
            confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
            evidence TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, object_id, property_key, property_value),
            FOREIGN KEY(object_id) REFERENCES world_entities(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_object_properties_user_object
        ON object_properties(user_id, object_id);

        CREATE TABLE IF NOT EXISTS object_experiences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            object_id TEXT NOT NULL,
            action TEXT NOT NULL,
            outcome TEXT NOT NULL,
            evidence TEXT NOT NULL DEFAULT '',
            source_type TEXT NOT NULL CHECK(source_type IN ('taught','observed','confirmed')),
            confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
            created_at TEXT NOT NULL,
            autobiographical_event_id INTEGER,
            FOREIGN KEY(object_id) REFERENCES world_entities(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_object_experiences_user_object
        ON object_experiences(user_id, object_id, created_at DESC);
    """)
    # Additive migration: existing experiences remain intact and unlinked.
    columns = {
        row[1] for row in db.execute(
            "PRAGMA table_info(object_experiences)"
        ).fetchall()
    }
    if "autobiographical_event_id" not in columns:
        try:
            db.execute(
                "ALTER TABLE object_experiences "
                "ADD COLUMN autobiographical_event_id INTEGER"
            )
        except sqlite3.OperationalError as exc:
            # Two first requests can observe the old schema before either ALTER.
            if (str(exc) != "duplicate column name: autobiographical_event_id"
                    or not any(row[1] == "autobiographical_event_id"
                               for row in db.execute("PRAGMA table_info(object_experiences)"))):
                raise

    db.executescript("""
        CREATE TABLE IF NOT EXISTS object_property_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            object_id TEXT NOT NULL,
            property_key TEXT NOT NULL,
            previous_value TEXT NOT NULL,
            corrected_value TEXT NOT NULL,
            previous_source_type TEXT NOT NULL,
            previous_confidence REAL NOT NULL,
            previous_evidence TEXT NOT NULL,
            correction_evidence TEXT NOT NULL,
            corrected_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_object_property_history_owner
        ON object_property_history(user_id, object_id, property_key, id DESC);
    """)


def _clean(value: Any, label: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} doit être du texte.")
    value = value.strip()
    if not value or len(value) > maximum:
        raise ValueError(f"{label} est vide ou trop long.")
    return value


def _clean_optional_evidence(evidence: str) -> str:
    if not isinstance(evidence, str):
        raise ValueError("La preuve doit être du texte.")
    evidence = evidence.strip()
    if len(evidence) > MAX_EVIDENCE_LENGTH:
        raise ValueError("La preuve est trop longue.")
    return evidence


def _validated_confidence(value: Any) -> float:
    """Accept only explicit finite numeric confidence values in [0, 1]."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Confiance invalide.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Confiance invalide.") from exc
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError("La confiance doit être une valeur finie comprise entre 0 et 1.")
    return number


def _normalize_user_id(user_id: str) -> str:
    if not isinstance(user_id, str):
        raise ValueError("Identifiant utilisateur invalide.")
    user_id = user_id.strip()
    if not user_id or len(user_id) > 80:
        raise ValueError("Identifiant utilisateur invalide.")
    return user_id


def _require_known_object(
    db: sqlite3.Connection, user_id: str, word: str
) -> tuple[str, str]:
    user_id = _normalize_user_id(user_id)
    word = _clean(word, "Mot", 80).casefold()
    vocab = db.execute(
        """SELECT state FROM personal_vocabulary
           WHERE user_id=? AND word=?""",
        (user_id, word),
    ).fetchone()
    if vocab is None or vocab["state"] not in (
        "recognized", "understood", "usable"
    ):
        raise ValueError(
            "Chappie doit d'abord avoir imité puis reconnu ce mot."
        )
    object_id = "object:" + word
    association = db.execute(
        """SELECT 1
           FROM word_visual_associations a
           JOIN sensory_observations o
             ON o.observation_id = a.observation_id
           WHERE a.user_id=? AND a.word=?
             AND o.user_id=a.user_id AND o.modality='vision'
           LIMIT 1""",
        (user_id, word),
    ).fetchone()
    if association is None:
        raise ValueError(
            "Montre d'abord cet objet à Chappie et valide son association visuelle."
        )
    entity = db.execute(
        """SELECT id FROM world_entities
           WHERE id=? AND user_id=? AND entity_type='object'""",
        (object_id, user_id),
    ).fetchone()
    if entity is None:
        raise ValueError(
            "Montre d'abord cet objet à Chappie et valide son association visuelle."
        )
    return word, object_id


def teach_object_property(
    db: sqlite3.Connection,
    user_id: str,
    word: str,
    property_key: str,
    property_value: str,
    evidence: str = "",
    confidence: float = 0.9,
    source_type: str = "taught",
) -> dict[str, Any]:
    user_id = _normalize_user_id(user_id)
    word, object_id = _require_known_object(db, user_id, word)
    key = _clean(property_key, "Propriété", 40).casefold()
    if key not in ALLOWED_PROPERTY_KEYS:
        raise ValueError("Type de propriété non autorisé.")
    value = _clean(property_value, "Valeur", MAX_VALUE_LENGTH)
    evidence = _clean_optional_evidence(evidence)
    if not isinstance(source_type, str) or source_type not in {"taught", "observed", "confirmed"}:
        raise ValueError("Provenance invalide.")
    confidence = _validated_confidence(confidence)
    now = utc_now()
    db.execute(
        """INSERT INTO object_properties
           (user_id, object_id, property_key, property_value, source_type,
            confidence, evidence, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(user_id, object_id, property_key, property_value)
           DO UPDATE SET
             source_type=CASE
               WHEN object_properties.source_type='confirmed'
                    AND excluded.source_type<>'confirmed'
               THEN object_properties.source_type
               WHEN excluded.confidence >= object_properties.confidence
               THEN excluded.source_type
               ELSE object_properties.source_type
             END,
             confidence=MAX(object_properties.confidence, excluded.confidence),
             evidence=CASE
               WHEN object_properties.source_type='confirmed'
                    AND excluded.source_type<>'confirmed'
               THEN object_properties.evidence
               WHEN excluded.confidence >= object_properties.confidence
               THEN excluded.evidence
               ELSE object_properties.evidence
             END,
             updated_at=excluded.updated_at""",
        (user_id, object_id, key, value, source_type, confidence, evidence, now, now),
    )
    row = db.execute(
        """SELECT property_key, property_value, source_type, confidence,
                  evidence, created_at, updated_at
           FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (user_id, object_id, key, value),
    ).fetchone()
    return {"word": word, **dict(row)}



def correct_object_property(
    db: sqlite3.Connection,
    user_id: str,
    word: str,
    property_key: str,
    previous_value: str,
    corrected_value: str,
    evidence: str,
) -> dict[str, Any]:
    """Correct one learned object property while retaining its prior evidence."""
    user_id = _normalize_user_id(user_id)
    word, object_id = _require_known_object(db, user_id, word)
    key = _clean(property_key, "Propriété", 40).casefold()
    if key not in ALLOWED_PROPERTY_KEYS:
        raise ValueError("Type de propriété non autorisé.")
    previous = _clean(previous_value, "Ancienne valeur", MAX_VALUE_LENGTH)
    corrected = _clean(corrected_value, "Nouvelle valeur", MAX_VALUE_LENGTH)
    if previous == corrected:
        raise ValueError("La nouvelle valeur doit être différente de l'ancienne.")
    evidence = _clean_optional_evidence(evidence)
    if not evidence:
        raise ValueError("Une preuve explicite du Créateur est obligatoire pour corriger cette propriété.")

    row = db.execute(
        """SELECT id, source_type, confidence, evidence
           FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (user_id, object_id, key, previous),
    ).fetchone()
    if row is None:
        raise ValueError("La propriété à corriger est introuvable pour cet utilisateur.")
    duplicate = db.execute(
        """SELECT 1 FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (user_id, object_id, key, corrected),
    ).fetchone()
    if duplicate is not None:
        raise ValueError("La nouvelle valeur existe déjà pour cette propriété.")

    now = utc_now()
    # Compare-and-swap the exact value that was read. The UPDATE acquires
    # SQLite's write lock; a concurrent correction of the same old value
    # therefore cannot be silently overwritten by this stale request.
    db.execute("SAVEPOINT object_property_correction")
    try:
        updated = db.execute(
            """UPDATE object_properties
               SET property_value=?, source_type='confirmed', confidence=1.0,
                   evidence=?, updated_at=?
               WHERE id=? AND user_id=? AND property_value=?
                 AND source_type=? AND confidence=? AND evidence=?""",
            (corrected, evidence, now, row["id"], user_id, previous,
             row["source_type"], row["confidence"], row["evidence"]),
        )
        if updated.rowcount != 1:
            raise ValueError(
                "Cette propriété a été corrigée entre-temps ; recharge son état avant une nouvelle correction."
            )
        history = db.execute(
            """INSERT INTO object_property_history
               (user_id, object_id, property_key, previous_value, corrected_value,
                previous_source_type, previous_confidence, previous_evidence,
                correction_evidence, corrected_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, object_id, key, previous, corrected, row["source_type"],
             row["confidence"], row["evidence"], evidence, now),
        )
        db.execute("RELEASE SAVEPOINT object_property_correction")
    except Exception:
        db.execute("ROLLBACK TO SAVEPOINT object_property_correction")
        db.execute("RELEASE SAVEPOINT object_property_correction")
        raise
    return {
        "word": word, "property_key": key, "previous_value": previous,
        "property_value": corrected, "source_type": "confirmed",
        "confidence": 1.0, "history_id": history.lastrowid,
        "history_preserved": True,
    }


def confirm_object_property(
    db: sqlite3.Connection,
    user_id: str,
    word: str,
    property_key: str,
    property_value: str,
    evidence: str,
) -> dict[str, Any]:
    """Mark an existing object property as explicitly confirmed by its owner."""
    user_id = _normalize_user_id(user_id)
    word, object_id = _require_known_object(db, user_id, word)
    key = _clean(property_key, "Propriété", 40).casefold()
    if key not in ALLOWED_PROPERTY_KEYS:
        raise ValueError("Type de propriété non autorisé.")
    value = _clean(property_value, "Valeur", MAX_VALUE_LENGTH)
    evidence = _clean_optional_evidence(evidence)
    if not evidence:
        raise ValueError("Une preuve explicite est obligatoire pour confirmer cette propriété.")

    existing = db.execute(
        """SELECT 1 FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (user_id, object_id, key, value),
    ).fetchone()
    if existing is None:
        raise ValueError("Cette propriété n'existe pas encore ; elle ne peut pas être confirmée.")

    now = utc_now()
    db.execute(
        """UPDATE object_properties
           SET source_type='confirmed', confidence=1.0, evidence=?, updated_at=?
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (evidence, now, user_id, object_id, key, value),
    )
    row = db.execute(
        """SELECT property_key, property_value, source_type, confidence,
                  evidence, created_at, updated_at
           FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? AND property_value=?""",
        (user_id, object_id, key, value),
    ).fetchone()
    if row is None:
        raise RuntimeError("La confirmation de la propriété n'a pas pu être vérifiée.")
    return {"word": word, **dict(row)}


def list_known_objects(db: sqlite3.Connection, user_id: str) -> list[dict[str, Any]]:
    user_id = _normalize_user_id(user_id)
    objects = db.execute(
        """SELECT e.id, e.properties_json
           FROM world_entities e
           WHERE e.user_id=? AND e.entity_type='object'
           ORDER BY COALESCE(julianday(e.last_observed_at), -1.0) DESC, e.id DESC""",
        (user_id,),
    ).fetchall()
    result = []
    for entity in objects:
        word = entity["id"].removeprefix("object:")
        vocab = db.execute(
            "SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
            (user_id, word),
        ).fetchone()
        if vocab is None or vocab["state"] not in (
            "recognized", "understood", "usable"
        ):
            continue
        properties = db.execute(
            """SELECT property_key, property_value, source_type, confidence, evidence
               FROM object_properties WHERE user_id=? AND object_id=?
               ORDER BY property_key, property_value""",
            (user_id, entity["id"]),
        ).fetchall()
        experiences = db.execute(
            """SELECT action, outcome, evidence, source_type, confidence,
                      autobiographical_event_id, created_at
               FROM object_experiences WHERE user_id=? AND object_id=?
               ORDER BY COALESCE(julianday(created_at), -1.0) DESC, id DESC LIMIT 20""",
            (user_id, entity["id"]),
        ).fetchall()
        property_values: dict[str, set[str]] = {}
        for row in properties:
            property_values.setdefault(row["property_key"], set()).add(
                row["property_value"]
            )
        property_conflicts = {
            key: sorted(values)
            for key, values in property_values.items()
            if len(values) > 1
        }
        property_details = [dict(row) for row in properties]
        result.append({
            "word": word,
            "vocabulary_state": vocab["state"],
            "properties": property_details,
            "property_conflicts": property_conflicts,
            "experiences": [dict(row) for row in experiences],
        })
    return result


def compare_known_objects(
    db: sqlite3.Connection, user_id: str, first_word: str, second_word: str
) -> dict[str, Any]:
    user_id = _normalize_user_id(user_id)
    first_word, first_id = _require_known_object(db, user_id, first_word)
    second_word, second_id = _require_known_object(db, user_id, second_word)
    if first_id == second_id:
        raise ValueError("Choisis deux objets différents.")
    def load(object_id: str) -> dict[str, list[dict[str, Any]]]:
        rows = db.execute(
            """SELECT property_key, property_value, source_type, confidence, evidence
               FROM object_properties
               WHERE user_id=? AND object_id=?
               ORDER BY property_key, property_value""",
            (user_id, object_id),
        ).fetchall()
        result: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            result.setdefault(row["property_key"], []).append({
                "value": row["property_value"],
                "source_type": row["source_type"],
                "confidence": row["confidence"],
                "evidence": row["evidence"],
            })
        return result
    first, second = load(first_id), load(second_id)
    first_values = {key: {item["value"] for item in items} for key, items in first.items()}
    second_values = {key: {item["value"] for item in items} for key, items in second.items()}
    shared = {}
    differences = {}
    property_details = {}
    for key in sorted(set(first) | set(second)):
        a, b = first_values.get(key, set()), second_values.get(key, set())
        property_details[key] = {
            first_word: first.get(key, []),
            second_word: second.get(key, []),
        }
        common = sorted(a & b)
        only_a, only_b = sorted(a - b), sorted(b - a)
        if common:
            shared[key] = common
        if only_a or only_b:
            differences[key] = {
                first_word: only_a,
                second_word: only_b,
            }
    property_conflicts = {
        first_word: {
            key: sorted(values) for key, values in first_values.items()
            if len(values) > 1
        },
        second_word: {
            key: sorted(values) for key, values in second_values.items()
            if len(values) > 1
        },
    }
    return {
        "first": first_word,
        "second": second_word,
        "shared_properties": shared,
        "differences": differences,
        "property_details": property_details,
        "property_conflicts": property_conflicts,
        "compared_property_count": len(set(first_values) | set(second_values)),
        "warning": "Une propriété absente signifie inconnue, pas opposée. Plusieurs valeurs pour une même propriété signalent un conflit non résolu.",
    }


def record_object_experience(
    db: sqlite3.Connection,
    user_id: str,
    word: str,
    action: str,
    outcome: str,
    evidence: str = "",
    confidence: float = 0.6,
    source_type: str = "observed",
    autobiographical_event_id: int | None = None,
) -> dict[str, Any]:
    user_id = _normalize_user_id(user_id)
    word, object_id = _require_known_object(db, user_id, word)
    if autobiographical_event_id is not None:
        if (
            isinstance(autobiographical_event_id, bool)
            or not isinstance(autobiographical_event_id, int)
            or autobiographical_event_id < 1
        ):
            raise ValueError("L'identifiant d'épisode doit être un entier positif.")
        try:
            episode = db.execute(
                """SELECT 1 FROM autobiographical_events
                   WHERE id=? AND user_id=?""",
                (autobiographical_event_id, user_id),
            ).fetchone()
        except sqlite3.OperationalError as exc:
            if "no such table" in str(exc).casefold():
                raise ValueError("La mémoire autobiographique n'est pas initialisée.") from exc
            raise
        if episode is None:
            raise ValueError("Cet épisode autobiographique n'existe pas pour cet utilisateur.")
    action = _clean(action, "Action", 300)
    outcome = _clean(outcome, "Résultat", 1000)
    evidence = _clean_optional_evidence(evidence)
    if not isinstance(source_type, str) or source_type not in {"taught", "observed", "confirmed"}:
        raise ValueError("Provenance invalide.")
    confidence = _validated_confidence(confidence)
    now = utc_now()
    cursor = db.execute(
        """INSERT INTO object_experiences
           (user_id, object_id, action, outcome, evidence, source_type,
            confidence, created_at, autobiographical_event_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, object_id, action, outcome, evidence, source_type, confidence,
         now, autobiographical_event_id),
    )
    return {
        "id": cursor.lastrowid, "word": word, "action": action,
        "outcome": outcome, "evidence": evidence,
        "source_type": source_type, "confidence": confidence,
        "autobiographical_event_id": autobiographical_event_id,
        "created_at": now,
        "promoted_to_property": False,
    }
