import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from world.spatial_memory import (
    init_spatial_tables,
    start_location_session,
    stop_location_session,
    record_location,
    record_place_observation,
    confirm_place_identity,
    get_map_state,
)


@pytest.fixture
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    init_spatial_tables(conn)
    yield conn
    conn.close()


def test_location_requires_explicit_session_consent(db):
    with pytest.raises(ValueError):
        start_location_session(db, "creator", False)


def test_location_requires_active_session(db):
    with pytest.raises(ValueError):
        record_location(db, "creator", "missing", 48.1, -2.8)


def test_location_is_scoped_to_user_and_stops(db):
    session = start_location_session(db, "creator", True, "mobile")
    saved = record_location(
        db, "creator", session["session_id"], 48.1, -2.8,
        accuracy_m=12, recorded_at="2026-11-05T17:00:00+01:00",
    )
    assert saved["stored"] is True
    with pytest.raises(ValueError):
        record_location(db, "other", session["session_id"], 48.1, -2.8)
    stop_location_session(db, "creator", session["session_id"])
    with pytest.raises(ValueError):
        record_location(db, "creator", session["session_id"], 48.1, -2.8)
    state = get_map_state(db, "creator")
    assert state["statistics"]["location_samples"] == 1
    assert len(state["visits"]) == 1


def test_bad_coordinates_and_low_accuracy_are_rejected(db):
    session = start_location_session(db, "creator", True)
    sid = session["session_id"]
    with pytest.raises(ValueError):
        record_location(db, "creator", sid, 91, 0)
    with pytest.raises(ValueError):
        record_location(db, "creator", sid, 48, -2, accuracy_m=900)


def test_visual_place_is_stored_as_unconfirmed_observation(db):
    session = start_location_session(db, "creator", True)
    place = record_place_observation(
        db, "creator", "Un chemin bordé d'arbres et un banc bleu.",
        48.1, -2.8, confidence=0.4, session_id=session["session_id"],
    )
    assert place["identity_status"] == "unconfirmed"
    revisit = record_place_observation(
        db, "creator", "Un chemin bordé d'arbres et un banc bleu.",
        48.10001, -2.80001, confidence=0.4, session_id=session["session_id"],
    )
    assert revisit["identity_status"] == "candidate"
    assert revisit["candidate_place_id"] == place["place_id"]
    assert revisit["place_id"] == place["place_id"]
    assert revisit["observations_count"] == 2
    state = get_map_state(db, "creator")
    assert len(state["places"]) == 1
    assert state["places"][0]["place_id"] == revisit["place_id"]
    assert state["places"][0]["observations_count"] == 2
    assert state["visual_identity_is_not_automatically_confirmed"] is True
    confirmed = confirm_place_identity(
        db, "creator", revisit["place_id"], "Parc du quartier",
        "J'ai vérifié visuellement et confirmé manuellement ce lieu.",
    )
    assert confirmed["identity_status"] == "confirmed"
    confirmed_state = get_map_state(db, "creator")
    assert "vérifié" in confirmed_state["places"][0]["confirmation_evidence"]



def test_confirmed_place_is_not_silently_reidentified_on_similarity(db):
    first = record_place_observation(
        db, "creator", "Un grand bâtiment en pierre avec une tour.",
    )
    confirm_place_identity(
        db, "creator", first["place_id"], "Mairie",
        "Nom vérifié par le créateur.",
    )
    revisit = record_place_observation(
        db, "creator", "Un grand bâtiment en pierre avec une tour.",
    )
    assert revisit["place_id"] != first["place_id"]
    assert revisit["identity_status"] == "candidate"
    assert revisit["candidate_place_id"] == first["place_id"]


def test_place_observation_cannot_attach_another_users_or_closed_session(db):
    owner_session = start_location_session(db, "creator", True)
    other_session = start_location_session(db, "other", True)
    with pytest.raises(ValueError, match="appartenir à cet utilisateur"):
        record_place_observation(
            db, "creator", "Un bâtiment en pierre.",
            session_id=other_session["session_id"],
        )

    stop_location_session(db, "creator", owner_session["session_id"])
    with pytest.raises(ValueError, match="active, autorisée"):
        record_place_observation(
            db, "creator", "Un bâtiment en pierre.",
            session_id=owner_session["session_id"],
        )

    # Sans session, une simple observation visuelle reste possible,
    # mais elle ne peut pas être géolocalisée.
    observation = record_place_observation(
        db, "creator", "Un bâtiment en pierre.",
    )
    assert observation["identity_status"] == "unconfirmed"
    with pytest.raises(ValueError, match="session de localisation"):
        record_place_observation(
            db, "creator", "Un autre bâtiment.",
            48.1, -2.8,
        )


def test_spatial_text_fields_reject_implicit_string_coercion(db):
    for bad in (7, True, [], {}):
        with pytest.raises(ValueError, match="texte"):
            start_location_session(db, "creator", True, bad)
    session = start_location_session(db, "creator", True)
    with pytest.raises(ValueError, match="Description visuelle doit être du texte"):
        record_place_observation(db, "creator", 123, session_id=session["session_id"])
    with pytest.raises(ValueError, match="Nom du lieu doit être du texte"):
        record_place_observation(db, "creator", "Une place", label=123)
    with pytest.raises(ValueError, match="Signature visuelle doit être du texte"):
        record_place_observation(db, "creator", "Une place", visual_signature=123)


def test_spatial_numeric_fields_reject_numeric_strings(db):
    session = start_location_session(db, "creator", True)
    sid = session["session_id"]
    with pytest.raises(ValueError, match="Latitude invalide"):
        record_location(db, "creator", sid, "48.1", -2.8)
    with pytest.raises(ValueError, match="Confiance invalide"):
        record_place_observation(db, "creator", "Un lieu", confidence="0.9")


def test_missing_place_confidence_defaults_to_unrated_zero(db):
    place = record_place_observation(db, "creator", "Description sans score")
    assert place["confidence"] == 0.0


def test_locationless_observation_does_not_merge_into_geolocated_place(db):
    session = start_location_session(db, "creator", True)
    first = record_place_observation(
        db, "creator", "Une façade en pierre avec trois fenêtres et un clocher.",
        48.1, -2.8, session_id=session["session_id"],
    )

    second = record_place_observation(
        db, "creator", "Une façade en pierre avec trois fenêtres et un clocher.",
    )

    assert second["place_id"] != first["place_id"]
    assert second["identity_status"] == "candidate"
    assert second["candidate_place_id"] == first["place_id"]
    places = get_map_state(db, "creator")["places"]
    assert len(places) == 2
    original = next(place for place in places if place["place_id"] == first["place_id"])
    assert original["observations_count"] == 1


def test_geolocated_observation_does_not_merge_into_locationless_place(db):
    first = record_place_observation(
        db, "creator", "Un pont en pierre au-dessus d'une rivière.",
    )
    session = start_location_session(db, "creator", True)

    second = record_place_observation(
        db, "creator", "Un pont en pierre au-dessus d'une rivière.",
        48.1, -2.8, session_id=session["session_id"],
    )

    assert second["place_id"] != first["place_id"]
    assert second["identity_status"] == "candidate"
    assert second["candidate_place_id"] == first["place_id"]
    places = get_map_state(db, "creator")["places"]
    assert len(places) == 2
    original = next(place for place in places if place["place_id"] == first["place_id"])
    assert original["observations_count"] == 1


def test_map_visits_are_ordered_by_absolute_time_across_offsets(db):
    session = start_location_session(db, "creator", True)
    sid = session["session_id"]
    record_location(
        db, "creator", sid, 48.1000, -2.8000,
        recorded_at="2026-11-26T11:00:00+02:00",
    )
    record_location(
        db, "creator", sid, 48.1001, -2.8001,
        recorded_at="2026-11-26T10:00:00+00:00",
    )

    visits = get_map_state(db, "creator")["visits"]

    assert [item["recorded_at"] for item in visits] == [
        "2026-11-26T11:00:00+02:00",
        "2026-11-26T10:00:00+00:00",
    ]


def test_map_places_are_ordered_by_absolute_last_seen_time(db):
    first = record_place_observation(db, "creator", "Un pont en pierre.")
    second = record_place_observation(db, "creator", "Une tour en bois.")
    db.execute(
        "UPDATE place_memories SET last_seen_at=? WHERE place_id=?",
        ("2026-11-26T12:00:00+02:00", first["place_id"]),
    )
    db.execute(
        "UPDATE place_memories SET last_seen_at=? WHERE place_id=?",
        ("2026-11-26T09:30:00+00:00", second["place_id"]),
    )

    places = get_map_state(db, "creator")["places"]

    assert [item["place_id"] for item in places] == [
        first["place_id"], second["place_id"]
    ]


def test_revoked_place_cannot_be_confirmed_or_reused_under_new_consent(db):
    sid = start_location_session(db, "creator", True)["session_id"]
    description = "Une fontaine en pierre sur la place"
    first = record_place_observation(db, "creator", description, 48, 2, session_id=sid)
    db.execute("UPDATE spatial_sessions SET consented=0 WHERE session_id=?", (sid,))
    db.commit()
    with pytest.raises(ValueError):
        confirm_place_identity(db, "creator", first["place_id"], "Place", "Validation")
    other = start_location_session(db, "creator", True)["session_id"]
    second = record_place_observation(db, "creator", description, 48, 2, session_id=other)
    assert second["place_id"] != first["place_id"]
    assert second["candidate_place_id"] is None
    original = db.execute("SELECT session_id, observations_count FROM place_memories WHERE place_id=?",
                          (first["place_id"],)).fetchone()
    assert tuple(original) == (sid, 1)


def test_two_consented_sessions_do_not_overwrite_place_provenance(db):
    sid = start_location_session(db, "creator", True)["session_id"]
    description = "Une fontaine en pierre sur la place"
    first = record_place_observation(db, "creator", description, 48, 2, session_id=sid)
    stop_location_session(db, "creator", sid)
    other = start_location_session(db, "creator", True)["session_id"]
    second = record_place_observation(db, "creator", description, 48, 2, session_id=other)
    assert second["place_id"] != first["place_id"]
    assert second["candidate_place_id"] == first["place_id"]
    assert {p["session_id"] for p in get_map_state(db, "creator")["places"]} == {sid, other}


@pytest.mark.parametrize("operation", ["sample", "insert", "merge"])
def test_session_ending_between_read_and_write_blocks_location_data(db, operation):
    sid = start_location_session(db, "creator", True)["session_id"]
    description = "Un clocher sur une grande place"
    if operation == "merge":
        record_place_observation(db, "creator", description, 48, 2, session_id=sid)

    class ClosingSession:
        def execute(self, sql, params=()):
            if sql.lstrip().startswith(("INSERT INTO spatial_visits", "INSERT INTO place_memories",
                                        "UPDATE place_memories")):
                stop_location_session(db, "creator", sid)
            return db.execute(sql, params)

        def commit(self):
            db.commit()

    with pytest.raises(ValueError):
        if operation == "sample":
            record_location(ClosingSession(), "creator", sid, 48, 2)
        else:
            record_place_observation(ClosingSession(), "creator", description, 48, 2, session_id=sid)
    assert db.execute("SELECT COUNT(*) FROM spatial_visits").fetchone()[0] == 0
    assert db.execute("SELECT COALESCE(SUM(observations_count), 0) FROM place_memories").fetchone()[0] == int(operation == "merge")
