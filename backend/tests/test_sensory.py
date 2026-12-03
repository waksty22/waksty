import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.language import init_language_tables, record_heard_word, advance_word
from learning.sensory import (
    init_sensory_tables,
    record_observation,
    associate_word_with_observation,
    list_observations,
)


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_language_tables(connection)
    init_sensory_tables(connection)
    yield connection
    connection.close()



@pytest.mark.parametrize(
    "invalid_confidence",
    [float("nan"), float("inf"), float("-inf"), "nan", "inf", "-inf", "0.7"],
)
def test_observation_rejects_non_finite_confidence_without_writing(
    db, invalid_confidence
):
    with pytest.raises(ValueError, match="confiance|Confiance"):
        record_observation(
            db, "creator", "vision", "Objet", "camera",
            confidence=invalid_confidence,
        )
    assert db.execute(
        "SELECT COUNT(*) FROM sensory_observations"
    ).fetchone()[0] == 0

def test_audio_observation_is_persisted_without_claiming_understanding(db):
    from learning.language import record_heard_text

    heard_text = "Regarde la montre"
    record_heard_text(db, "creator", heard_text)
    record_observation(
        db, "creator", "audio", heard_text,
        "gemini_live_transcription", confidence=0.7,
    )
    observations = list_observations(db, "creator")
    assert {item["modality"] for item in observations} == {"audio"}
    rows = db.execute(
        "SELECT word, state FROM personal_vocabulary ORDER BY word"
    ).fetchall()
    assert {row["word"]: row["state"] for row in rows} == {
        "regarde": "heard",
        "la": "heard",
        "montre": "heard",
    }


def test_technical_camera_receipt_cannot_recognize_or_associate_a_word(db):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    receipt = record_observation(
        db,
        "creator",
        "vision",
        "Le serveur a reçu une trame caméra.",
        "live_camera_frame_received_by_server",
        confidence=0.0,
        metadata={
            "image_bytes_persisted": False,
            "semantic_analysis_performed": False,
        },
    )

    with pytest.raises(ValueError, match="réception de trame caméra"):
        associate_word_with_observation(
            db,
            "creator",
            "coq",
            receipt["observation_id"],
            "Le créateur confirme que le coq est visible.",
        )

    vocabulary = db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
        ("creator", "coq"),
    ).fetchone()
    assert vocabulary["state"] == "imitated"
    assert db.execute(
        "SELECT COUNT(*) FROM word_visual_associations"
    ).fetchone()[0] == 0


def test_visual_observation_marked_not_analyzed_cannot_recognize_word(db):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    receipt = record_observation(
        db,
        "creator",
        "vision",
        "Trame reçue sans analyse.",
        "camera_snapshot",
        metadata={"semantic_analysis_performed": False},
    )

    with pytest.raises(ValueError, match="non analysée"):
        associate_word_with_observation(
            db,
            "creator",
            "coq",
            receipt["observation_id"],
            "Le créateur confirme que le coq est visible.",
        )

    assert db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
        ("creator", "coq"),
    ).fetchone()["state"] == "imitated"
    assert db.execute(
        "SELECT COUNT(*) FROM word_visual_associations"
    ).fetchone()[0] == 0


def test_visual_association_requires_imitation_then_recognizes_word(db):
    record_heard_word(db, "creator", "coq")
    observation = record_observation(
        db, "creator", "vision", "Un animal à plumes dans l'image.",
        "camera_snapshot", confidence=0.45,
    )
    with pytest.raises(ValueError):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"], "Test de validation visuelle explicite"
        )

    advance_word(db, "creator", "coq", "imitated")
    result = associate_word_with_observation(
        db, "creator", "coq", observation["observation_id"],
        "Le créateur confirme que le mot coq correspond à l’observation visuelle.",
    )
    assert result["vocabulary_state"] == "recognized"
    row = db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
        ("creator", "coq"),
    ).fetchone()
    assert row["state"] == "recognized"


@pytest.mark.parametrize("invalid_evidence", [None, 7, True, {}, [], "   ", "x" * 501])
def test_visual_association_rejects_non_text_or_blank_evidence(db, invalid_evidence):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un animal à plumes.", "camera_snapshot"
    )
    with pytest.raises(ValueError, match="preuve|validation visuelle"):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"], invalid_evidence
        )


def test_visual_recognition_preserves_imitation_evidence_and_stores_visual_proof(db):
    record_heard_word(db, "creator", "coq", "Exposition initiale")
    advance_word(
        db, "creator", "coq", "imitated",
        evidence="Chappie a imité le mot coq à voix haute.",
    )
    observation = record_observation(
        db, "creator", "vision", "Un coq dans le jardin.",
        "camera_snapshot", confidence=0.45,
    )

    result = associate_word_with_observation(
        db, "creator", "coq", observation["observation_id"],
        "Le créateur confirme que l'image représente un coq.",
    )

    vocabulary = db.execute(
        "SELECT state, evidence FROM personal_vocabulary WHERE user_id=? AND word=?",
        ("creator", "coq"),
    ).fetchone()
    association = db.execute(
        """SELECT evidence FROM word_visual_associations
           WHERE user_id=? AND word=? AND observation_id=?""",
        ("creator", "coq", observation["observation_id"]),
    ).fetchone()

    assert result["vocabulary_state"] == "recognized"
    assert vocabulary["state"] == "recognized"
    assert vocabulary["evidence"] == "Chappie a imité le mot coq à voix haute."
    assert association["evidence"] == "Le créateur confirme que l'image représente un coq."


def test_observations_are_isolated_by_user(db):
    observation = record_observation(
        db, "creator", "vision", "Objet rouge", "camera_snapshot"
    )
    with pytest.raises(ValueError):
        associate_word_with_observation(
            db, "other", "objet", observation["observation_id"], "Test d’isolation utilisateur"
        )


@pytest.mark.parametrize("invalid_modality", [None, 7, True, {}, []])
def test_observation_rejects_invalid_modality_without_writing(db, invalid_modality):
    with pytest.raises(ValueError, match="Modalité"):
        record_observation(
            db, "creator", invalid_modality, "Un son", "microphone"
        )
    assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 0


@pytest.mark.parametrize("invalid_source", [None, 7, True, {}, [], "", "x" * 81])
def test_observation_rejects_invalid_source_without_writing(db, invalid_source):
    with pytest.raises(ValueError, match="source"):
        record_observation(
            db, "creator", "audio", "Un son", invalid_source
        )
    assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 0


@pytest.mark.parametrize("invalid_metadata", [[], "texte", 7, True, float("nan"), {"x": float("inf")}])
def test_observation_rejects_invalid_metadata_without_writing(db, invalid_metadata):
    with pytest.raises(ValueError, match="métadonnées"):
        record_observation(
            db, "creator", "vision", "Objet", "camera", metadata=invalid_metadata
        )
    assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 0


@pytest.mark.parametrize("invalid_user_id", [None, 7, True, {}, [], "   "])
def test_list_observations_rejects_invalid_user_identity(db, invalid_user_id):
    with pytest.raises(ValueError, match="Identifiant utilisateur"):
        list_observations(db, invalid_user_id)


def test_sensory_user_identity_is_normalized_consistently(db):
    observation = record_observation(
        db, " creator ", "vision", "Un coq rouge", "camera_analysis"
    )
    assert observation["user_id"] == "creator"
    assert list_observations(db, " creator ")[0]["observation_id"] == observation["observation_id"]

    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated", evidence="Imitation validée")
    result = associate_word_with_observation(
        db, " creator ", "coq", observation["observation_id"],
        "Association confirmée par le créateur",
    )
    assert result["association_saved"] is True
    stored = db.execute(
        "SELECT user_id FROM word_visual_associations WHERE observation_id=?",
        (observation["observation_id"],),
    ).fetchone()
    assert stored["user_id"] == "creator"


@pytest.mark.parametrize("invalid_limit", [None, "10", 1.5, True, False, 0, -1, {}])
def test_list_observations_rejects_invalid_limit(db, invalid_limit):
    with pytest.raises(ValueError, match="limite"):
        list_observations(db, "creator", invalid_limit)


@pytest.mark.parametrize("invalid_metadata", ["", "{broken", "[]", "null", '"not-an-object"'])
def test_list_observations_marks_corrupt_metadata_without_fabricating_empty_object(
    db, invalid_metadata
):
    observation = record_observation(
        db, "creator", "vision", "Objet", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    item = list_observations(db, "creator")[0]

    assert item["metadata"] is None
    assert item["metadata_valid"] is False
    stored = db.execute(
        "SELECT metadata_json FROM sensory_observations WHERE observation_id=?",
        (observation["observation_id"],),
    ).fetchone()["metadata_json"]
    assert stored == invalid_metadata


def test_list_observations_marks_valid_metadata_explicitly(db):
    record_observation(
        db, "creator", "vision", "Objet", "camera",
        metadata={"session_id": "session-1"},
    )
    item = list_observations(db, "creator")[0]
    assert item["metadata"] == {"session_id": "session-1"}
    assert item["metadata_valid"] is True


@pytest.mark.parametrize("invalid_word", [None, 7, True, {}, []])
def test_visual_association_rejects_non_text_word_without_writing(db, invalid_word):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un animal", "camera"
    )
    with pytest.raises(ValueError, match="mot"):
        associate_word_with_observation(
            db, "creator", invalid_word, observation["observation_id"],
            "Validation explicite du mot"
        )
    assert db.execute("SELECT COUNT(*) FROM word_visual_associations").fetchone()[0] == 0


def test_list_observations_orders_mixed_timezone_timestamps_by_instant(db):
    audio = record_observation(
        db, "creator", "audio", "Son récent", "microphone"
    )
    vision = record_observation(
        db, "creator", "vision", "Image légèrement plus ancienne", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T10:01:00+00:00", audio["observation_id"]),
    )
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T12:00:00+02:00", vision["observation_id"]),
    )

    observations = list_observations(db, "creator")

    assert [item["observation_id"] for item in observations] == [
        audio["observation_id"],
        vision["observation_id"],
    ]


def test_observation_history_orders_subsecond_instants_before_id_tiebreak(db):
    db.executemany(
        """INSERT INTO sensory_observations
           (observation_id, user_id, modality, content, source,
            confidence, metadata_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            ("z-older", "creator", "vision", "older", "test", 0.5, "{}",
             "2026-11-26T08:00:00.100Z"),
            ("a-newer", "creator", "vision", "newer", "test", 0.5, "{}",
             "2026-11-26T08:00:00.900Z"),
        ],
    )
    observations = list_observations(db, "creator")
    assert [item["observation_id"] for item in observations] == [
        "a-newer", "z-older"
    ]


@pytest.mark.parametrize("invalid_metadata", ["", "{broken", "[]", '"not-an-object"'])
def test_visual_association_fails_closed_on_invalid_metadata(db, invalid_metadata):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un animal", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    with pytest.raises(ValueError, match="métadonnées"):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"],
            "Validation explicite du mot"
        )

    assert db.execute("SELECT state FROM personal_vocabulary WHERE user_id='creator' AND word='coq'").fetchone()["state"] == "imitated"
    assert db.execute("SELECT COUNT(*) FROM word_visual_associations").fetchone()[0] == 0


@pytest.mark.parametrize(
    "invalid_metadata",
    ['{"confidence": NaN}', '{"confidence": Infinity}', "[" * 1200 + "]" * 1200],
)
def test_list_observations_rejects_nonstandard_and_deep_json_metadata(
    db, invalid_metadata
):
    observation = record_observation(
        db, "creator", "vision", "Objet", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    item = list_observations(db, "creator")[0]

    assert item["metadata"] is None
    assert item["metadata_valid"] is False
    stored = db.execute(
        "SELECT metadata_json FROM sensory_observations WHERE observation_id=?",
        (observation["observation_id"],),
    ).fetchone()["metadata_json"]
    assert stored == invalid_metadata


@pytest.mark.parametrize(
    "invalid_metadata",
    ['{"semantic_analysis_performed": NaN}', '{"semantic_analysis_performed": Infinity}',
     "[" * 1200 + "]" * 1200],
)
def test_visual_association_rejects_nonstandard_and_deep_json_metadata(
    db, invalid_metadata
):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un animal", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    with pytest.raises(ValueError, match="métadonnées"):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"],
            "Validation explicite du mot"
        )

    assert db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id='creator' AND word='coq'"
    ).fetchone()["state"] == "imitated"
    assert db.execute("SELECT COUNT(*) FROM word_visual_associations").fetchone()[0] == 0


def test_visual_association_failure_does_not_advance_vocabulary(db):
    import sqlite3

    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un coq dans le jardin.", "camera_snapshot"
    )
    db.execute(
        """CREATE TRIGGER reject_visual_association
           BEFORE INSERT ON word_visual_associations
           BEGIN
               SELECT RAISE(ABORT, 'simulated association write failure');
           END"""
    )

    with pytest.raises(sqlite3.IntegrityError, match="simulated association write failure"):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"],
            "Le créateur confirme que cette image représente un coq."
        )

    assert db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id='creator' AND word='coq'"
    ).fetchone()["state"] == "imitated"
    assert db.execute(
        "SELECT COUNT(*) FROM word_visual_associations"
    ).fetchone()[0] == 0
    # The savepoint must not commit or roll back the caller's outer transaction.
    assert db.in_transaction


def test_user_identity_helper_rejects_oversized_identifier():
    from learning.sensory import _require_user_id
    with pytest.raises(ValueError):
        _require_user_id("u" * 81)


@pytest.mark.parametrize(
    "invalid_metadata",
    ['{"label": "\\ud800"}', "x" * 65537, "é" * 32769],
)
def test_list_observations_rejects_oversized_or_invalid_utf8_metadata(
    db, invalid_metadata
):
    observation = record_observation(
        db, "creator", "vision", "Objet", "camera"
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    item = list_observations(db, "creator")[0]

    assert item["metadata"] is None
    assert item["metadata_valid"] is False
    stored = db.execute(
        "SELECT metadata_json FROM sensory_observations WHERE observation_id=?",
        (observation["observation_id"],),
    ).fetchone()["metadata_json"]
    assert stored == invalid_metadata


def test_visual_association_rejects_escaped_lone_surrogate_without_learning(db):
    record_heard_word(db, "creator", "coq")
    advance_word(db, "creator", "coq", "imitated")
    observation = record_observation(
        db, "creator", "vision", "Un coq", "camera"
    )
    invalid_metadata = '{"label": "\\ud800"}'
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (invalid_metadata, observation["observation_id"]),
    )

    with pytest.raises(ValueError, match="métadonnées"):
        associate_word_with_observation(
            db, "creator", "coq", observation["observation_id"],
            "Validation explicite du mot",
        )

    assert db.execute(
        "SELECT state FROM personal_vocabulary WHERE user_id='creator' AND word='coq'"
    ).fetchone()["state"] == "imitated"
    assert db.execute(
        "SELECT COUNT(*) FROM word_visual_associations"
    ).fetchone()[0] == 0
