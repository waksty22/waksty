"""Annotated synthetic observations. No device coordinates or user data."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from world.spatial_memory import (
    init_spatial_tables, record_place_observation, start_location_session,
)


@pytest.fixture(params=["sqlite", "libsql"])
def db(request, tmp_path):
    path = str(tmp_path / "places.db")
    if request.param == "sqlite":
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
    else:
        from storage.libsql_adapter import adapt_libsql_connection
        conn = adapt_libsql_connection(pytest.importorskip("libsql").connect(path))
    init_spatial_tables(conn)
    yield conn
    conn.close()


# Fixed labels describe whether these observations should be consolidated.
# They are test scenarios, not a population sample or independent field data.
PAIRS = [
    ("église façade dorée", "eglise facade doree", "", "", True),
    ("marché couvert", "marche couvert", "Marché", "MARCHE", True),
    ("portail 12 vert", "vert portail 12", "", "", True),
    ("bibliothèque briques", "Bibliothèque briques", "", "", True),
    ("cadre bleu et fontaine", "fontaine avec cadre bleu", "", "", True),
    ("tour ronde en pierre", "grande tour ronde en pierre", "", "Centre", True),
    ("salle A murs jaunes", "murs jaunes salle A", "", "", True),
    ("banc en chêne", "un banc en chêne", "Parc", "parc", True),
    ("porte rouge étage 1", "porte rouge étage 2", "", "", False),
    ("salle A murs jaunes", "salle B murs jaunes", "", "", False),
    ("maison en pierre 22 bis", "maison en pierre 23 bis", "", "", False),
    ("quai 4 sous la verrière", "quai 5 sous la verrière", "", "", False),
    ("entrée nord du stade", "entrée sud du stade", "", "", False),
    ("pont de métal gris", "pont de métal gris", "Est", "Ouest", False),
    ("boutique vitrine verte", "boutique vitrine verte", "Paris", "Lyon", False),
    ("plage de galets", "gare centrale", "", "", False),
    ("image visible", "photo visible", "", "", False),
    ("cuisine sol rouge", "cuisine sol rouge", "Maison", "Bureau", False),
]


@pytest.mark.parametrize("first,second,name,new_name,merge", PAIRS)
def test_labelled_consolidation(db, first, second, name, new_name, merge):
    prior = record_place_observation(db, "user", first, label=name)
    later = record_place_observation(db, "user", second, label=new_name)
    assert (later["place_id"] == prior["place_id"]) == merge
    if not merge:
        assert later["candidate_place_id"] is None
    assert later["identity_status"] != "confirmed"


def test_recall_outside_first_page_and_persist_new_label(db):
    first = record_place_observation(db, "user", "jetée bois océan")
    for number in range(260):
        db.execute("""INSERT INTO place_memories
            (place_id,user_id,description,visual_signature,first_seen_at,last_seen_at,created_at,updated_at)
            VALUES(?, 'user', 'sans rapport', 'boîte lettres', '', '2099-12-01', '', '')""",
                   (f"extra-{number}",))
    db.commit()
    again = record_place_observation(db, "user", "jetée bois océan", label="Port")
    assert again["place_id"] == first["place_id"]
    row = db.execute("SELECT label FROM place_memories WHERE place_id=?", (first["place_id"],)).fetchone()
    assert row["label"] == again["label"] == "Port"


def test_ambiguous_match_never_picks_an_arbitrary_place(db):
    for name in ("Est", "Ouest"):
        record_place_observation(db, "user", "grand arbre", label=name)
    third = record_place_observation(db, "user", "grand arbre")
    assert third["candidate_place_id"] is None
    assert third["observations_count"] == 1


def test_increment_does_not_drop_text_that_exceeds_description_budget(db):
    first = record_place_observation(db, "user", "x" * 4000, visual_signature="arc bleu")
    second = record_place_observation(db, "user", "nouveau détail", visual_signature="arc bleu")
    assert second["place_id"] != first["place_id"]
    assert second["candidate_place_id"] == first["place_id"]
    assert second["description"] == "nouveau détail"


def test_coordinates_reflect_durable_record_and_ignore_corrupt_candidates(db):
    sid = start_location_session(db, "user", True)["session_id"]
    def observe(lat):
        return record_place_observation(db, "user", "arc bleu", lat, 2, session_id=sid)

    first = observe(48)
    nearby = observe(48.0001)
    assert nearby["place_id"] == first["place_id"]
    assert nearby["latitude"] == first["latitude"]
    far = observe(49)
    assert far["candidate_place_id"] is None
    db.execute("UPDATE place_memories SET latitude='invalide' WHERE place_id=?", (first["place_id"],))
    db.commit()
    assert observe(48)["candidate_place_id"] is None


def test_concurrent_append_cannot_overwrite_an_observation(db):
    record_place_observation(db, "user", "avant", visual_signature="arc bleu")

    class Concurrent:
        def execute(self, sql, params=()):
            if sql.lstrip().startswith("UPDATE place_memories"):
                record_place_observation(db, "user", "autre visite", visual_signature="arc bleu")
            return db.execute(sql, params)

        def commit(self):
            db.commit()

    with pytest.raises(ValueError):
        record_place_observation(Concurrent(), "user", "dernière", visual_signature="arc bleu")
    db.rollback()
    saved = record_place_observation(db, "user", "dernière", visual_signature="arc bleu")
    assert "autre visite" in saved["description"] and "dernière" in saved["description"]
    assert saved["observations_count"] == 3


def test_revoking_original_session_during_lookup_blocks_cross_session_link(db):
    sid = start_location_session(db, "user", True)["session_id"]
    record_place_observation(db, "user", "école bleue", 48, 2, session_id=sid)

    class Revocation:
        def execute(self, sql, params=()):
            if sql.lstrip().startswith("INSERT INTO place_memories"):
                db.execute("UPDATE spatial_sessions SET consented=0 WHERE session_id=?", (sid,))
                db.commit()
            return db.execute(sql, params)

        def commit(self):
            db.commit()

    with pytest.raises(ValueError):
        record_place_observation(Revocation(), "user", "école bleue")
    assert db.execute("SELECT COUNT(*) FROM place_memories").fetchone()[0] == 1
