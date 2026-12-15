"""Explicitly promote owner-confirmed audio/vision links into world knowledge."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from .perception_fusion import observation_digest, observation_session
from .sensory import _load_strict_metadata
from world.world_model import (
    add_world_relation,
    upsert_world_entity,
)


def _require_user_id(user_id: str) -> str:
    if not isinstance(user_id, str):
        raise ValueError("Identifiant utilisateur invalide.")
    user_id = user_id.strip()
    if not user_id or len(user_id) > 80:
        raise ValueError("Identifiant utilisateur invalide.")
    return user_id

def _load_strict_object(raw: Any, error_message: str) -> dict[str, Any]:
    """Decode persisted evidence/metadata as strict, bounded JSON objects."""
    try:
        return _load_strict_metadata(raw)
    except ValueError as exc:
        raise ValueError(error_message) from exc


def _stable_entity_id(user_id: str, kind: str, value: str) -> str:
    digest = hashlib.sha256(
        (user_id + "\\0" + value).encode("utf-8")
    ).hexdigest()[:32]
    return f"{kind}:{digest}"


def promote_confirmed_perception_fusion(
    db: sqlite3.Connection,
    user_id: str,
    candidate_id: int,
    object_label: str,
    evidence: str,
) -> dict[str, Any]:
    """Create durable semantic links only after explicit review and naming."""
    user_id = _require_user_id(user_id)
    if isinstance(candidate_id, bool) or not isinstance(candidate_id, int) or not 1 <= candidate_id <= 2**63 - 1:
        raise ValueError("Identifiant de rapprochement invalide.")
    if not isinstance(object_label, str):
        raise ValueError("Le nom de l'objet est obligatoire.")
    object_label = object_label.strip()
    if not object_label or len(object_label) > 120:
        raise ValueError("Le nom de l'objet doit contenir entre 1 et 120 caractères.")
    if not isinstance(evidence, str):
        raise ValueError("Une preuve explicite est obligatoire.")
    evidence = evidence.strip()
    if not evidence or len(evidence) > 1000:
        raise ValueError("La preuve doit contenir entre 1 et 1000 caractères.")

    candidate = db.execute(
        """SELECT id, status, audio_observation_id, vision_observation_id, evidence_json
           FROM perception_fusion_candidates WHERE id=? AND user_id=?""",
        (candidate_id, user_id),
    ).fetchone()
    if candidate is None:
        raise ValueError("Candidat de rapprochement introuvable.")
    if candidate["status"] != "confirmed":
        raise ValueError("Le rapprochement doit d'abord être confirmé explicitement.")
    stored_evidence = _load_strict_object(
        candidate["evidence_json"], "Les preuves du rapprochement sont corrompues."
    )
    review = stored_evidence.get("human_review")
    if (
        not isinstance(review, dict) or review.get("decision") != "confirm"
        or not isinstance(review.get("evidence"), str) or not review["evidence"].strip()
        or not isinstance(review.get("reviewed_at"), str) or not review["reviewed_at"].strip()
    ):
        raise ValueError("La confirmation humaine est absente ou invalide.")
    existing_promotion = stored_evidence.get("semantic_promotion")
    if isinstance(existing_promotion, dict) and existing_promotion.get("promoted") is True:
        raise ValueError("Ce rapprochement a déjà été transformé en apprentissage.")

    original_evidence_json = candidate["evidence_json"]
    object_id = _stable_entity_id(user_id, "object", object_label.casefold())
    db.execute("SAVEPOINT perception_fusion_promotion")
    try:
        # Read both originals inside the write savepoint. Recheck legacy
        # excerpts and the complete source digest when recorded by newer builds.
        observations = db.execute(
            """SELECT observation_id, modality, content, source, confidence, metadata_json, created_at
               FROM sensory_observations
               WHERE user_id=? AND observation_id IN (?, ?)""",
            (user_id, candidate["audio_observation_id"], candidate["vision_observation_id"]),
        ).fetchall()
        by_modality = {row["modality"]: row for row in observations}
        if set(by_modality) != {"audio", "vision"} or len(observations) != 2:
            raise ValueError("Les deux observations audio et vision ne sont plus disponibles.")
        if observation_session(by_modality["audio"]) != observation_session(by_modality["vision"]):
            raise ValueError("Sessions audio et vision incompatibles.")
        if stored_evidence.get("rule") != "temporal_cooccurrence_only":
            raise ValueError("Provenance du rapprochement invalide.")
        for modality, row in by_modality.items():
            if (
                row["observation_id"] != candidate[f"{modality}_observation_id"]
                or row["content"][:500] != stored_evidence.get(f"{modality}_excerpt")
            ):
                raise ValueError("La source sensorielle ne correspond plus au rapprochement.")
        if "source_sha256" in stored_evidence and stored_evidence["source_sha256"] != {
            modality: observation_digest(row) for modality, row in by_modality.items()
        }:
            raise ValueError("La source sensorielle a changé depuis le rapprochement.")

        upsert_world_entity(
            db, user_id, object_id, "object",
            {
                "label": object_label,
                "learned_from_perception_fusion": candidate_id,
                "audio_observation_id": candidate["audio_observation_id"],
                "vision_observation_id": candidate["vision_observation_id"],
                "confirmation_evidence": evidence,
            },
            source_type="confirmed", confidence=1.0,
        )

        relation_ids = []
        for modality in ("audio", "vision"):
            observation = by_modality[modality]
            observation_id = observation["observation_id"]
            observation_entity_id = _stable_entity_id(
                user_id, "sensory-observation", observation_id
            )
            upsert_world_entity(
                db, user_id, observation_entity_id, "sensory_observation",
                {
                    "observation_id": observation_id,
                    "modality": modality,
                    "excerpt": str(observation["content"] or "")[:500],
                    "source": str(observation["source"] or "")[:100],
                },
                source_type="observed", confidence=0.8,
            )
            relation = add_world_relation(
                db, user_id, object_id, observation_entity_id,
                relation_type=f"confirmed_by_{modality}_observation",
                source_type="confirmed", confidence=1.0,
            )
            relation_ids.append(relation["id"])

        stored_evidence["semantic_promotion"] = {
            "object_label": object_label,
            "object_entity_id": object_id,
            "audio_observation_id": candidate["audio_observation_id"],
            "vision_observation_id": candidate["vision_observation_id"],
            "relation_ids": relation_ids,
            "evidence": evidence,
            "promoted": True,
        }
        updated_evidence_json = json.dumps(
            stored_evidence, ensure_ascii=False, allow_nan=False
        )
        # Compare-and-swap the candidate record. If another request promoted
        # or relabelled it after our initial read, roll back every entity and
        # relation written in this savepoint instead of leaving orphaned facts.
        finalized = db.execute(
            """UPDATE perception_fusion_candidates SET evidence_json=?
               WHERE id=? AND user_id=? AND status='confirmed'
                 AND evidence_json=? AND audio_observation_id=? AND vision_observation_id=?""",
            (updated_evidence_json, candidate_id, user_id, original_evidence_json,
             candidate["audio_observation_id"], candidate["vision_observation_id"]),
        )
        if finalized.rowcount != 1:
            raise ValueError(
                "Ce rapprochement a été transformé ou modifié entre-temps ; recharge son état."
            )
        db.execute("RELEASE SAVEPOINT perception_fusion_promotion")
    except Exception:
        db.execute("ROLLBACK TO SAVEPOINT perception_fusion_promotion")
        db.execute("RELEASE SAVEPOINT perception_fusion_promotion")
        raise

    return {
        "candidate_id": candidate_id,
        "object_label": object_label,
        "object_entity_id": object_id,
        "relation_ids": relation_ids,
        "semantic_identity_proven": True,
        "world_knowledge_promoted": True,
    }
