from __future__ import annotations

import sqlite3

import pytest

from learning.sensory import init_sensory_tables, record_observation
from learning.perception_fusion import (
    init_perception_fusion_tables,
    link_temporally_cooccurring_observation,
    list_perception_fusions,
    review_perception_fusion,
)

_DEEP_NESTED_JSON = '{"nested":' * 1100 + '0' + '}' * 1100


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    init_sensory_tables(connection)
    init_perception_fusion_tables(connection)
    yield connection
    connection.close()


def make_audio_and_vision(db):
    audio = record_observation(
        db, "creator", "audio", "J'entends un bruit.", "microphone"
    )
    vision = record_observation(
        db, "creator", "vision", "Je vois un objet.", "camera"
    )
    return audio, vision



@pytest.mark.parametrize("window_seconds", [0, -1, -300])
def test_temporal_fusion_rejects_non_positive_window(db, window_seconds):
    _, vision = make_audio_and_vision(db)
    with pytest.raises(ValueError, match="fenêtre temporelle"):
        link_temporally_cooccurring_observation(
            db, "creator", vision["observation_id"],
            window_seconds=window_seconds,
        )
    assert db.execute(
        "SELECT COUNT(*) FROM perception_fusion_candidates"
    ).fetchone()[0] == 0


@pytest.mark.parametrize("limit", [0, -1, -100])
def test_listing_fusions_rejects_non_positive_limit(db, limit):
    with pytest.raises(ValueError, match="limite"):
        list_perception_fusions(db, "creator", limit=limit)


def test_temporal_fusion_is_only_a_candidate_and_reports_persisted_state(db):
    audio, vision = make_audio_and_vision(db)

    result = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )

    assert len(result) == 1
    assert result[0]["audio_observation_id"] == audio["observation_id"]
    assert result[0]["vision_observation_id"] == vision["observation_id"]
    assert result[0]["status"] == "candidate"
    assert result[0]["created"] is True
    assert result[0]["requires_validation"] is True
    assert list_perception_fusions(db, "creator")[0]["status"] == "candidate"


def test_reprocessing_does_not_resurrect_a_rejected_fusion(db):
    _, vision = make_audio_and_vision(db)
    first = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )
    assert first[0]["status"] == "candidate"

    db.execute(
        "UPDATE perception_fusion_candidates SET status='rejected' WHERE id=?",
        (first[0]["id"],),
    )

    replay = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )

    assert len(replay) == 1
    assert replay[0]["id"] == first[0]["id"]
    assert replay[0]["status"] == "rejected"
    assert replay[0]["created"] is False
    assert replay[0]["requires_validation"] is False
    assert list_perception_fusions(db, "creator")[0]["status"] == "rejected"


def test_replayed_fusion_reports_original_persisted_time_delta(db):
    _, vision = make_audio_and_vision(db)
    first = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )
    fusion_id = first[0]["id"]
    db.execute(
        "UPDATE perception_fusion_candidates SET time_delta_seconds=42.125 WHERE id=?",
        (fusion_id,),
    )

    replay = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )

    assert replay[0]["id"] == fusion_id
    assert replay[0]["created"] is False
    assert replay[0]["time_delta_seconds"] == 42.125


def test_temporal_fusion_compares_instants_across_timezone_offsets(db):
    audio, vision = make_audio_and_vision(db)
    # These values describe instants one minute apart, despite different
    # textual offsets. Lexicographic ISO comparison incorrectly excludes audio.
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T10:01:00+00:00", audio["observation_id"]),
    )
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T12:00:00+02:00", vision["observation_id"]),
    )

    result = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"], window_seconds=120
    )

    assert len(result) == 1
    assert result[0]["audio_observation_id"] == audio["observation_id"]
    assert result[0]["vision_observation_id"] == vision["observation_id"]
    assert result[0]["time_delta_seconds"] == 60.0


def test_temporal_fusion_never_links_observations_across_users(db):
    record_observation(
        db, "alice", "audio", "Son privé.", "microphone"
    )
    vision = record_observation(
        db, "bob", "vision", "Image privée.", "camera"
    )

    result = link_temporally_cooccurring_observation(
        db, "bob", vision["observation_id"]
    )

    assert result == []
    assert list_perception_fusions(db, "bob") == []


def test_technical_camera_receipt_never_creates_a_semantic_fusion_candidate(db):
    audio = record_observation(
        db, "creator", "audio", "Que vois-tu ?", "microphone"
    )
    receipt = record_observation(
        db,
        "creator",
        "vision",
        "Le serveur a reçu une trame caméra.",
        "live_camera_frame_received_by_server",
        confidence=0.0,
        metadata={"image_bytes_persisted": False, "semantic_analysis_performed": False},
    )

    assert link_temporally_cooccurring_observation(
        db, "creator", audio["observation_id"]
    ) == []
    assert link_temporally_cooccurring_observation(
        db, "creator", receipt["observation_id"]
    ) == []
    assert list_perception_fusions(db, "creator") == []


def test_temporal_fusion_preserves_subsecond_window_and_timezone_order(db):
    audio, vision = make_audio_and_vision(db)
    # The observations are 0.8 seconds apart, but their textual offsets differ.
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T09:00:00.100+02:00", audio["observation_id"]),
    )
    db.execute(
        "UPDATE sensory_observations SET created_at=? WHERE observation_id=?",
        ("2026-11-26T07:00:00.900Z", vision["observation_id"]),
    )

    result = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"], window_seconds=1
    )

    assert len(result) == 1
    assert result[0]["audio_observation_id"] == audio["observation_id"]
    assert result[0]["vision_observation_id"] == vision["observation_id"]
    assert result[0]["time_delta_seconds"] == pytest.approx(0.8)


def test_fusion_listing_orders_mixed_timezone_timestamps_by_instant(db):
    audio, vision = make_audio_and_vision(db)
    db.execute(
        "INSERT INTO perception_fusion_candidates "
        "(user_id,audio_observation_id,vision_observation_id,time_delta_seconds,status,evidence_json,created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        ("creator", audio["observation_id"], vision["observation_id"], 0.1, "candidate", "{}", "2026-11-26T09:00:00.100+02:00"),
    )
    db.execute(
        "INSERT INTO sensory_observations "
        "(observation_id,user_id,modality,content,source,confidence,metadata_json,created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("audio-later", "creator", "audio", "Son ultérieur", "microphone", 0.9, "{}", "2026-11-26T07:00:00.900Z"),
    )
    db.execute(
        "INSERT INTO sensory_observations "
        "(observation_id,user_id,modality,content,source,confidence,metadata_json,created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("vision-later", "creator", "vision", "Image ultérieure", "camera", 0.9, "{}", "2026-11-26T07:00:00.900Z"),
    )
    db.execute(
        "INSERT INTO perception_fusion_candidates "
        "(user_id,audio_observation_id,vision_observation_id,time_delta_seconds,status,evidence_json,created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        ("creator", "audio-later", "vision-later", 0.1, "candidate", "{}", "2026-11-26T07:00:00.900Z"),
    )

    listed = list_perception_fusions(db, "creator")

    assert listed[0]["audio_observation_id"] == "audio-later"
    assert listed[1]["audio_observation_id"] == audio["observation_id"]



def test_live_perception_fusion_requires_matching_session_provenance(db):
    audio = record_observation(
        db, "creator", "audio", "J'entends une clochette.",
        "gemini_live_transcription", metadata={"session_id": "live-session-A"},
    )
    vision = record_observation(
        db, "creator", "vision", "Une clochette est visible.",
        "gemini_live_visual_analysis", metadata={"session_id": "live-session-A"},
    )

    result = link_temporally_cooccurring_observation(
        db, "creator", audio["observation_id"]
    )

    assert len(result) == 1
    assert result[0]["audio_observation_id"] == audio["observation_id"]
    assert result[0]["vision_observation_id"] == vision["observation_id"]


def test_live_perception_fusion_never_bridges_distinct_sessions(db):
    audio = record_observation(
        db, "creator", "audio", "J'entends une clochette.",
        "gemini_live_transcription", metadata={"session_id": "live-session-A"},
    )
    vision = record_observation(
        db, "creator", "vision", "Une clochette est visible.",
        "gemini_live_visual_analysis", metadata={"session_id": "live-session-B"},
    )

    result = link_temporally_cooccurring_observation(
        db, "creator", audio["observation_id"]
    )

    assert result == []
    assert list_perception_fusions(db, "creator") == []


def test_live_perception_fusion_rejects_partial_session_provenance(db):
    audio = record_observation(
        db, "creator", "audio", "J'entends une clochette.",
        "gemini_live_transcription", metadata={"session_id": "live-session-A"},
    )
    vision = record_observation(
        db, "creator", "vision", "Une clochette est visible.",
        "camera_snapshot",
    )

    result = link_temporally_cooccurring_observation(
        db, "creator", audio["observation_id"]
    )

    assert result == []
    assert list_perception_fusions(db, "creator") == []


@pytest.mark.parametrize("unanalysed_modality", ["audio", "vision"])
def test_temporal_fusion_rejects_explicitly_unanalysed_observations(
    db, unanalysed_modality
):
    audio = record_observation(
        db, "creator", "audio", "J'entends une clochette.",
        "gemini_live_transcription",
        metadata={
            "session_id": "live-session-unanalysed",
            "semantic_analysis_performed": unanalysed_modality != "audio",
        },
    )
    vision = record_observation(
        db, "creator", "vision", "Une clochette est visible.",
        "gemini_live_visual_analysis",
        metadata={
            "session_id": "live-session-unanalysed",
            "semantic_analysis_performed": unanalysed_modality != "vision",
        },
    )

    assert link_temporally_cooccurring_observation(
        db, "creator", audio["observation_id"]
    ) == []
    assert link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    ) == []
    assert list_perception_fusions(db, "creator") == []


@pytest.mark.parametrize(
    "corrupt_evidence",
    ["", "{broken", "[]", "null", '"unexpected"', '{"score":NaN}', '{"score":Infinity}', _DEEP_NESTED_JSON],
)
def test_review_rejects_corrupt_candidate_evidence_without_confirming(
    db, corrupt_evidence
):
    _, vision = make_audio_and_vision(db)
    candidates = link_temporally_cooccurring_observation(
        db, "creator", vision["observation_id"]
    )
    candidate_id = candidates[0]["id"]
    db.execute(
        "UPDATE perception_fusion_candidates SET evidence_json=? WHERE id=?",
        (corrupt_evidence, candidate_id),
    )

    with pytest.raises(ValueError, match="preuves du rapprochement sont corrompues"):
        review_perception_fusion(
            db, "creator", candidate_id, "confirm",
            "Le créateur confirme explicitement ce rapprochement.",
        )

    row = db.execute(
        "SELECT status, evidence_json FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()
    assert row["status"] == "candidate"
    assert row["evidence_json"] == corrupt_evidence


@pytest.mark.parametrize(
    "corrupt_metadata",
    ["", "{broken", "[]", "null", '"not-an-object"', '{"score":NaN}', '{"score":Infinity}', _DEEP_NESTED_JSON],
)
@pytest.mark.parametrize("corrupt_side", ["current", "other"])
def test_temporal_fusion_rejects_corrupt_observation_metadata(
    db, corrupt_metadata, corrupt_side
):
    audio, vision = make_audio_and_vision(db)
    corrupt_observation = (
        vision if corrupt_side == "current" else audio
    )
    db.execute(
        "UPDATE sensory_observations SET metadata_json=? WHERE observation_id=?",
        (corrupt_metadata, corrupt_observation["observation_id"]),
    )

    result = link_temporally_cooccurring_observation(
        db, "creator",
        vision["observation_id"] if corrupt_side == "current"
        else audio["observation_id"],
    )

    assert result == []
    assert list_perception_fusions(db, "creator") == []


@pytest.mark.parametrize(
    "corrupt_evidence",
    ["", "{broken", "[]", "null", '"not-an-object"', '{"score":NaN}', '{"score":Infinity}', _DEEP_NESTED_JSON],
)
def test_fusion_history_marks_corrupt_evidence_without_fabricating_empty_object(
    db, corrupt_evidence
):
    audio, vision = make_audio_and_vision(db)
    cursor = db.execute(
        """INSERT INTO perception_fusion_candidates
           (user_id,audio_observation_id,vision_observation_id,time_delta_seconds,status,evidence_json,created_at)
           VALUES (?,?,?,?,?,?,?)""",
        ("creator", audio["observation_id"], vision["observation_id"], 0.1,
         "candidate", corrupt_evidence, "2026-12-02T00:00:00+00:00"),
    )

    item = next(
        entry for entry in list_perception_fusions(db, "creator")
        if entry["id"] == cursor.lastrowid
    )

    assert item["evidence"] is None
    assert item["evidence_valid"] is False
    stored = db.execute(
        "SELECT evidence_json FROM perception_fusion_candidates WHERE id=?",
        (cursor.lastrowid,),
    ).fetchone()["evidence_json"]
    assert stored == corrupt_evidence


def test_fusion_history_marks_valid_evidence_explicitly(db):
    audio, vision = make_audio_and_vision(db)
    cursor = db.execute(
        """INSERT INTO perception_fusion_candidates
           (user_id,audio_observation_id,vision_observation_id,time_delta_seconds,status,evidence_json,created_at)
           VALUES (?,?,?,?,?,?,?)""",
        ("creator", audio["observation_id"], vision["observation_id"], 0.1,
         "candidate", '{"source":"test"}', "2026-12-02T00:00:00+00:00"),
    )

    item = next(
        entry for entry in list_perception_fusions(db, "creator")
        if entry["id"] == cursor.lastrowid
    )
    assert item["evidence"] == {"source": "test"}
    assert item["evidence_valid"] is True


def test_perception_fusion_normalizes_user_identity_across_operations(db):
    audio, vision = make_audio_and_vision(db)
    candidates = link_temporally_cooccurring_observation(
        db, " creator ", vision["observation_id"]
    )
    assert len(candidates) == 1
    candidate_id = candidates[0]["id"]
    assert list_perception_fusions(db, " creator ")[0]["id"] == candidate_id
    reviewed = review_perception_fusion(
        db, " creator ", candidate_id, "confirm",
        "Le créateur confirme explicitement ce rapprochement audio-visuel.",
    )
    assert reviewed["status"] == "confirmed"
    assert db.execute(
        "SELECT user_id FROM perception_fusion_candidates WHERE id=?",
        (candidate_id,),
    ).fetchone()["user_id"] == "creator"


def test_user_identity_helper_rejects_oversized_identifier():
    from learning.perception_fusion import _require_user_id
    with pytest.raises(ValueError):
        _require_user_id("u" * 81)



def test_temporal_fusion_uses_user_modality_and_time_expression_index(db):
    plan = db.execute(
        """EXPLAIN QUERY PLAN
           SELECT observation_id, modality, content, source, created_at,
                  metadata_json
           FROM sensory_observations
           WHERE user_id=? AND modality=?
             AND julianday(created_at) BETWEEN julianday(?) - (1.0 / 86400.0)
                                           AND julianday(?) + (1.0 / 86400.0)
             AND observation_id<>?
           ORDER BY julianday(created_at) DESC LIMIT 20""",
        (
            "creator", "audio",
            "2026-12-08T14:30:00+00:00",
            "2026-12-08T14:30:00+00:00",
            "current-observation",
        ),
    ).fetchall()

    details = " ".join(str(row[3]) for row in plan)
    assert "idx_sensory_user_modality_time" in details
    assert "julianday(created_at)" not in details
    assert "USE TEMP B-TREE FOR ORDER BY" not in details


def test_recent_technical_receipts_do_not_hide_same_session_semantic_frame(db):
    metadata = {"session_id": "session-a"}
    vision = record_observation(db, "creator", "vision", "Une pomme", "camera", metadata=metadata)
    for i in range(42):
        record_observation(db, "creator", "vision", f"Trame {i}",
                           "live_camera_frame_received_by_server", metadata=metadata)
    audio = record_observation(db, "creator", "audio", "Pomme", "micro", metadata=metadata)
    db.execute("UPDATE sensory_observations SET created_at='2026-01-01T10:00:00Z'")
    db.execute("UPDATE sensory_observations SET created_at='2026-01-01T09:59:59Z' WHERE observation_id=?",
               (vision["observation_id"],))
    hits = link_temporally_cooccurring_observation(db, "creator", audio["observation_id"])
    assert [item["vision_observation_id"] for item in hits] == [vision["observation_id"]]


@pytest.mark.parametrize("raw", [
    '{"session_id":"a","session_id":"b"}',
    '{"semantic_analysis_performed":0}',
    '{"semantic_analysis_performed":"false"}',
    '{"semantic_analysis_performed":false,"semantic_analysis_performed":true}',
])
def test_ambiguous_provenance_never_forms_a_candidate(db, raw):
    audio, _ = make_audio_and_vision(db)
    db.execute("UPDATE sensory_observations SET metadata_json=?", (raw,))
    assert link_temporally_cooccurring_observation(db, "creator", audio["observation_id"]) == []


def test_native_libsql_pages_past_tied_other_sessions_after_restart(tmp_path):
    from contextlib import closing

    import libsql
    from storage.libsql_adapter import adapt_libsql_connection

    path = str(tmp_path / "perception.db")
    with closing(adapt_libsql_connection(libsql.connect(path))) as connection:
        init_sensory_tables(connection)
        init_perception_fusion_tables(connection)
        vision = record_observation(connection, "creator", "vision", "tasse", "camera",
                                    metadata={"session_id": "A"})
        for _ in range(42):
            record_observation(connection, "creator", "vision", "bol", "camera",
                               metadata={"session_id": "B"})
        audio_a, audio_b = [
            record_observation(connection, "creator", "audio", "mot", "micro",
                               metadata={"session_id": session})
            for session in ("A", "B")
        ]
        connection.execute("UPDATE sensory_observations SET created_at='2026-01-01T10:00:00Z'")
        connection.commit()

    with closing(adapt_libsql_connection(libsql.connect(path))) as connection:
        pair, = link_temporally_cooccurring_observation(
            connection, "creator", audio_a["observation_id"]
        )
        assert pair["vision_observation_id"] == vision["observation_id"]
        matches = link_temporally_cooccurring_observation(
            connection, "creator", audio_b["observation_id"]
        )
        assert len({match["vision_observation_id"] for match in matches}) == 20
