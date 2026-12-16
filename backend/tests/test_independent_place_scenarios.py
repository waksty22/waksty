"""Independent synthetic place labels; no real GPS or production access."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from world.spatial_memory import (
    init_spatial_tables, start_location_session, record_place_observation,
    confirm_place_identity,
)

@pytest.mark.parametrize("description,lat,lon,same_place", [
    ("Fontaine ronde en pierre devant une mairie", 48.00001, 2.0, True),
    ("Fontaine ronde en pierre devant une mairie", 48.02, 2.0, False),
    ("Hangar métallique avec porte rouge", 48.0, 2.0, False),
    ("Fontaine ronde en pierre devant une mairie", 48.0, 2.02, False),
])
def test_annotated_place_matching(tmp_path, description, lat, lon, same_place):
    path = tmp_path / "places.sqlite3"
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        init_spatial_tables(db)
        sid = start_location_session(db, "creator", True)["session_id"]
        known = record_place_observation(
            db, "creator", "Fontaine ronde en pierre devant une mairie",
            48.0, 2.0, session_id=sid,
        )
        confirm_place_identity(db, "creator", known["place_id"], "Place A", "Annotation de référence")
    finally:
        db.close()
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        observed = record_place_observation(db, "creator", description, lat, lon, session_id=sid)
        assert observed["identity_status"] != "confirmed"
        assert observed["place_id"] != known["place_id"]
        assert (observed["candidate_place_id"] == known["place_id"]) == same_place
    finally:
        db.close()
