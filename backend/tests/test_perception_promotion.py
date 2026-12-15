from __future__ import annotations

import sqlite3

import pytest

from learning.sensory import init_sensory_tables, record_observation
from learning.perception_fusion import (
    init_perception_fusion_tables,
    link_temporally_cooccurring_observation,
    review_perception_fusion,
)
from learning.perception_promotion import (
    _stable_entity_id,
    promote_confirmed_perception_fusion,
)
from world.world_model import init_world_tables, upsert_world_entity


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    init_sensory_tables(connection)
    init_perception_fusion_tables(connection)
    init_world_tables(connection)
    yield connection
    connection.close()


def make_confirmed_candidate(db, user_id="creator"):
    audio = record_observation(db, user_id, "audio", "J'entends le mot tasse.", "microphone")
    vision = record_observation(db, user_id, "vision", "Une tasse blanche sur la table.", "camera")
    link_temporally_cooccurring_observation(db, user_id, vision["observation_id"])
    candidate_id = db.execute(
        "SELECT id FROM perception_fusion_candidates WHERE user_id=?",
        (user_id,),
    ).fetchone()["id"]
    review_perception_fusion(
        db, user_id, candidate_id, "confirm",
        "Le créateur confirme explicitement que le mot entendu désigne la tasse visible.",
    )
    return candidate_id, audio, vision


def test_explicitly_confirmed_fusion_promotes_named_object_and_both_senses(db):
    candidate_id, audio, vision = make_confirmed_candidate(db)

    result = promote_confirmed_perception_fusion(
        db, "creator", candidate_id, "tasse",
        "J'ai confirmé que le son « tasse » désigne l'objet visible.",
    )

    assert result["semantic_identity_proven"] is True
    assert result["world_knowledge_promoted"] is True
    assert len(result["relation_ids"]) == 2
    entity = db.execute(
        "SELECT * FROM world_entities WHERE id=? AND user_id='creator'",
        (result["object_entity_id"],),
    ).fetchone()
    assert entity["source_type"] == "confirmed"
    assert entity["confidence"] == 1.0
    relations = db.execute(
        "SELECT predicate, source_type, confidence FROM world_relations "
        "WHERE user_id='creator' AND subject_id=?",
        (result["object_entity_id"],),
    ).fetchall()
    assert {row["predicate"] for row in relations} == {
        "confirmed_by_audio_observation",
        "confirmed_by_vision_observation",
    }
    assert all(row["source_type"] == "confirmed" and row["confidence"] == 1.0 for row in relations)
    stored = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()
    assert '"promoted": true' in stored["evidence_json"]
    assert audio["observation_id"] in stored["evidence_json"]
    assert vision["observation_id"] in stored["evidence_json"]


def test_temporal_candidate_cannot_be_promoted_without_human_confirmation(db):
    audio = record_observation(db, "creator", "audio", "tasse", "microphone")
    vision = record_observation(db, "creator", "vision", "une tasse", "camera")
    result = link_temporally_cooccurring_observation(db, "creator", vision["observation_id"])
    with pytest.raises(ValueError, match="confirmé explicitement"):
        promote_confirmed_perception_fusion(db, "creator", result[0]["id"], "tasse", "preuve")
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0


def test_rejected_fusion_cannot_be_promoted(db):
    audio = record_observation(db, "creator", "audio", "tasse", "microphone")
    vision = record_observation(db, "creator", "vision", "une tasse", "camera")
    result = link_temporally_cooccurring_observation(db, "creator", vision["observation_id"])
    review_perception_fusion(db, "creator", result[0]["id"], "reject", "Ce n'est pas le même objet.")
    with pytest.raises(ValueError, match="confirmé explicitement"):
        promote_confirmed_perception_fusion(db, "creator", result[0]["id"], "tasse", "preuve")


def test_promotion_is_user_scoped_and_does_not_expose_another_users_candidate(db):
    candidate_id, _, _ = make_confirmed_candidate(db, "alice")
    with pytest.raises(ValueError, match="introuvable"):
        promote_confirmed_perception_fusion(db, "bob", candidate_id, "tasse", "preuve")
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("label", "proof"),
    [("", "preuve"), ("x" * 121, "preuve"), ("tasse", ""), ("tasse", "x" * 1001)],
)
def test_promotion_rejects_invalid_label_or_evidence(db, label, proof):
    candidate_id, _, _ = make_confirmed_candidate(db)
    with pytest.raises(ValueError):
        promote_confirmed_perception_fusion(db, "creator", candidate_id, label, proof)
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0

def test_promoted_fusion_cannot_be_relabelled_or_promoted_twice(db):
    candidate_id, _, _ = make_confirmed_candidate(db)
    first = promote_confirmed_perception_fusion(
        db, "creator", candidate_id, "tasse", "Confirmation initiale."
    )
    with pytest.raises(ValueError, match="déjà été transformé"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "bol", "Autre interprétation."
        )
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 3
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 2
    assert first["object_label"] == "tasse"


def test_concurrent_promotion_conflict_rolls_back_all_semantic_writes(db):
    candidate_id, _, _ = make_confirmed_candidate(db)
    before = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["evidence_json"]

    class MissedUpdate:
        rowcount = 0

    class CompetingPromotionConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, sql, parameters=()):
            normalized = " ".join(sql.split()).casefold()
            if normalized.startswith(
                "update perception_fusion_candidates set evidence_json=?"
            ):
                return MissedUpdate()
            return self.connection.execute(sql, parameters)

    with pytest.raises(ValueError, match="modifié entre-temps"):
        promote_confirmed_perception_fusion(
            CompetingPromotionConnection(db),
            "creator",
            candidate_id,
            "bol",
            "Une autre requête a gagné la course.",
        )

    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0
    after = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["evidence_json"]
    assert after == before
    # The savepoint was released after rollback and the connection remains usable.
    db.execute("SELECT 1").fetchone()


@pytest.mark.parametrize("unanalysed_modality", ["audio", "vision"])
def test_promotion_rechecks_semantic_analysis_before_world_writes(
    db, unanalysed_modality
):
    candidate_id, audio, vision = make_confirmed_candidate(db)
    target = audio if unanalysed_modality == "audio" else vision
    db.execute(
        """UPDATE sensory_observations
           SET metadata_json=?
           WHERE observation_id=? AND user_id=?""",
        ('{"semantic_analysis_performed": false}', target["observation_id"], "creator"),
    )

    with pytest.raises(ValueError, match="non analysée"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "preuve explicite"
        )

    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0


@pytest.mark.parametrize("unanalysed_modality", ["audio", "vision"])
@pytest.mark.parametrize("invalid_metadata", ["", "{broken", "[]", "null", '"not-an-object"'])
def test_promotion_fails_closed_on_invalid_sensory_metadata(
    db, unanalysed_modality, invalid_metadata
):
    candidate_id, audio, vision = make_confirmed_candidate(db)
    target = audio if unanalysed_modality == "audio" else vision
    db.execute(
        """UPDATE sensory_observations
           SET metadata_json=?
           WHERE observation_id=? AND user_id=?""",
        (invalid_metadata, target["observation_id"], "creator"),
    )

    with pytest.raises(ValueError, match="métadonnées sensorielles"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "preuve explicite"
        )

    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0


@pytest.mark.parametrize(
    "corrupt_evidence",
    ["", "{broken", "[]", "null", '"not-an-object"'],
)
def test_promotion_rejects_corrupt_candidate_evidence_without_world_writes(
    db, corrupt_evidence
):
    candidate_id, _, _ = make_confirmed_candidate(db)
    db.execute(
        "UPDATE perception_fusion_candidates SET evidence_json=? WHERE id=?",
        (corrupt_evidence, candidate_id),
    )

    with pytest.raises(ValueError, match="preuves du rapprochement sont corrompues"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "preuve explicite"
        )

    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0
    stored = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["evidence_json"]
    assert stored == corrupt_evidence


def test_promotion_preserves_corrupt_existing_world_entity_without_partial_writes(db):
    candidate_id, _, _ = make_confirmed_candidate(db)
    object_id = _stable_entity_id("creator", "object", "tasse")
    upsert_world_entity(
        db, "creator", object_id, "object", {"label": "tasse"},
        source_type="observed", confidence=0.4,
    )
    corrupt_properties = "{broken"
    db.execute(
        "UPDATE world_entities SET properties_json=? WHERE id=? AND user_id=?",
        (corrupt_properties, object_id, "creator"),
    )
    evidence_before = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["evidence_json"]

    with pytest.raises(ValueError, match="propriétés existantes.*corrompues"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "Confirmation explicite."
        )

    stored_entity = db.execute(
        "SELECT properties_json FROM world_entities WHERE id=? AND user_id=?",
        (object_id, "creator"),
    ).fetchone()
    assert stored_entity["properties_json"] == corrupt_properties
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0
    evidence_after = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["evidence_json"]
    assert evidence_after == evidence_before


def test_perception_promotion_normalizes_user_identity(db):
    candidate_id, _, _ = make_confirmed_candidate(db)
    result = promote_confirmed_perception_fusion(
        db, " creator ", candidate_id, "tasse",
        "Le créateur confirme que le son désigne la tasse visible.",
    )
    assert result["world_knowledge_promoted"] is True
    assert result["object_entity_id"] == _stable_entity_id("creator", "object", "tasse")


@pytest.mark.parametrize(
    "invalid_metadata",
    ['{"semantic_analysis_performed": NaN}', '{"semantic_analysis_performed": Infinity}', '{"nested":{"overflow":1e999}}', '{"nested":' * 12000 + '0' + '}' * 12000],
)
@pytest.mark.parametrize("unanalysed_modality", ["audio", "vision"])
def test_promotion_rejects_non_strict_or_deep_sensory_metadata(
    db, unanalysed_modality, invalid_metadata
):
    candidate_id, audio, vision = make_confirmed_candidate(db)
    target = audio if unanalysed_modality == "audio" else vision
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, target["observation_id"]),
    )
    with pytest.raises(ValueError, match="métadonnées sensorielles"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "preuve explicite"
        )
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0


@pytest.mark.parametrize(
    "corrupt_evidence",
    ['{"human_review":{"decision":"confirm"},"extra":NaN}', '{"human_review":{"decision":"confirm"},"extra":Infinity}', '{"human_review":{"decision":"confirm"},"extra":1e999}', '{"nested":' * 12000 + '0' + '}' * 12000],
)
def test_promotion_rejects_non_strict_or_deep_candidate_evidence(db, corrupt_evidence):
    candidate_id, _, _ = make_confirmed_candidate(db)
    db.execute(
        "UPDATE perception_fusion_candidates SET evidence_json=? WHERE id=?",
        (corrupt_evidence, candidate_id),
    )
    with pytest.raises(ValueError, match="preuves du rapprochement sont corrompues"):
        promote_confirmed_perception_fusion(
            db, "creator", candidate_id, "tasse", "preuve explicite"
        )
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0


def test_user_identity_helper_rejects_oversized_identifier():
    from learning.perception_promotion import _require_user_id
    with pytest.raises(ValueError):
        _require_user_id("u" * 81)


@pytest.mark.parametrize("damage", ["session", "content", "swap", "confidence", "ambiguous", "flag", "review"])
def test_confirmation_does_not_authorize_changed_or_ambiguous_sources(db, damage):
    candidate_id, audio, vision = make_confirmed_candidate(db)
    if damage == "swap":
        db.execute("""UPDATE perception_fusion_candidates SET
            audio_observation_id=vision_observation_id, vision_observation_id=audio_observation_id""")
    elif damage == "confidence":
        db.execute("UPDATE sensory_observations SET confidence=0.1 WHERE modality='audio'")
    elif damage == "content":
        db.execute("UPDATE sensory_observations SET content='autre son' WHERE modality='audio'")
    elif damage == "review":
        db.execute("""UPDATE perception_fusion_candidates
            SET evidence_json=json_remove(evidence_json, '$.human_review.evidence')""")
    else:
        raw = {
            "session": '{"session_id":"unrelated"}',
            "ambiguous": '{"semantic_analysis_performed":false,"semantic_analysis_performed":true}',
            "flag": '{"semantic_analysis_performed":0}',
        }[damage]
        db.execute("UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
                   (raw, vision["observation_id"]))
    before = db.total_changes
    with pytest.raises(ValueError):
        promote_confirmed_perception_fusion(db, "creator", candidate_id, "tasse", "preuve")
    assert db.total_changes == before
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0


def test_promotion_rejects_changes_beyond_the_displayed_excerpt(db):
    audio = record_observation(db, "creator", "audio", "a" * 500 + "original", "micro")
    record_observation(db, "creator", "vision", "Une tasse", "camera")
    pair, = link_temporally_cooccurring_observation(db, "creator", audio["observation_id"])
    review_perception_fusion(db, "creator", pair["id"], "confirm", "vérifié")
    db.execute("UPDATE sensory_observations SET content=? WHERE modality='audio'",
               ("a" * 500 + "modifié",))
    with pytest.raises(ValueError):
        promote_confirmed_perception_fusion(db, "creator", pair["id"], "tasse", "preuve")
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0


def test_legacy_confirmation_without_digests_keeps_its_original_evidence(db):
    candidate_id, _, _ = make_confirmed_candidate(db)
    db.execute("""UPDATE perception_fusion_candidates
        SET evidence_json=json_remove(evidence_json, '$.source_sha256') WHERE id=?""",
        (candidate_id,))
    result = promote_confirmed_perception_fusion(db, "creator", candidate_id, "tasse", "preuve")
    assert result["world_knowledge_promoted"] is True


def test_reject_out_of_range_ids_before_sql_binding(db):
    with pytest.raises(ValueError):
        review_perception_fusion(db, "creator", 2**63, "confirm", "preuve")
    with pytest.raises(ValueError):
        promote_confirmed_perception_fusion(db, "creator", 2**63, "tasse", "preuve")


def test_libsql_promotion_retries_after_interrupted_final_write(tmp_path):
    from contextlib import closing

    import libsql
    from storage.libsql_adapter import adapt_libsql_connection

    path = str(tmp_path / "promotion.db")
    with closing(adapt_libsql_connection(libsql.connect(path))) as connection:
        init_sensory_tables(connection)
        init_perception_fusion_tables(connection)
        init_world_tables(connection)
        candidate_id, _, _ = make_confirmed_candidate(connection)
        connection.execute("""CREATE TRIGGER stop_promotion BEFORE UPDATE ON perception_fusion_candidates
                            BEGIN SELECT RAISE(ABORT, 'interruption'); END""")
        connection.commit()

        class NoRemoteSavepoints:
            def __getattr__(self, name):
                return getattr(connection, name)

            def execute(self, query, args=()):
                assert "SAVEPOINT" not in query.upper()
                return connection.execute(query, args)

        with pytest.raises(Exception, match="interruption"):
            promote_confirmed_perception_fusion(
                NoRemoteSavepoints(), "creator", candidate_id, "tasse", "preuve"
            )
        assert not connection.in_transaction

    with closing(adapt_libsql_connection(libsql.connect(path))) as connection:
        assert connection.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 0
        connection.execute("DROP TRIGGER stop_promotion")
        connection.commit()
        promote_confirmed_perception_fusion(connection, "creator", candidate_id, "tasse", "preuve")

    with closing(adapt_libsql_connection(libsql.connect(path))) as connection:
        assert connection.execute("SELECT COUNT(*) FROM world_relations").fetchone()[0] == 2
        with pytest.raises(ValueError, match="déjà été transformé"):
            promote_confirmed_perception_fusion(connection, "creator", candidate_id, "bol", "preuve")


@pytest.mark.parametrize("invalid", ["null", "0", '{"promoted":1}', '{"promoted":false}'])
def test_invalid_promotion_record_is_not_permission_to_promote_again(db, invalid):
    candidate_id, _, _ = make_confirmed_candidate(db)
    db.execute("""UPDATE perception_fusion_candidates
                  SET evidence_json=json_set(evidence_json, '$.semantic_promotion', json(?))""",
               (invalid,))
    with pytest.raises(ValueError):
        promote_confirmed_perception_fusion(db, "creator", candidate_id, "tasse", "preuve")
    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
