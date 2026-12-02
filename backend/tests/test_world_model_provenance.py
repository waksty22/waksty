import sqlite3
import sys

import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from world.world_model import (
    add_world_relation,
    get_world_entity,
    search_world_entities,
    init_world_tables,
    upsert_world_entity,
)


def make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_world_tables(db)
    return db


def test_confirmed_world_relation_cannot_be_downgraded_by_observation():
    db = make_db()
    upsert_world_entity(
        db, "creator", "person:creator", "person",
        {"label": "Créateur"}, source_type="taught", confidence=0.7,
    )
    upsert_world_entity(
        db, "creator", "place:home", "place",
        {"label": "Maison"}, source_type="taught", confidence=0.7,
    )

    confirmed = add_world_relation(
        db, "creator", "person:creator", "place:home",
        relation_type="lives_at", source_type="confirmed", confidence=0.75,
    )
    observed = add_world_relation(
        db, "creator", "person:creator", "place:home",
        relation_type="lives_at", source_type="observed", confidence=0.99,
    )

    assert confirmed["source_type"] == "confirmed"
    assert observed["source_type"] == "confirmed"
    assert observed["confidence"] == 0.99

    stored = db.execute(
        """SELECT source_type, confidence FROM world_relations
           WHERE user_id=? AND subject_id=? AND predicate=? AND object_id=?""",
        ("creator", "person:creator", "lives_at", "place:home"),
    ).fetchone()
    assert stored["source_type"] == "confirmed"
    assert stored["confidence"] == 0.99
    db.close()


def test_world_relations_remain_user_scoped():
    db = make_db()
    upsert_world_entity(
        db, "alice", "person:alice", "person", {"label": "Alice"},
        source_type="taught", confidence=0.8,
    )
    upsert_world_entity(
        db, "alice", "place:home", "place", {"label": "Maison"},
        source_type="taught", confidence=0.8,
    )
    relation = add_world_relation(
        db, "alice", "person:alice", "place:home",
        relation_type="visits", source_type="observed", confidence=0.5,
    )
    assert relation["user_id"] == "alice"
    assert db.execute(
        "SELECT COUNT(*) FROM world_relations WHERE user_id='bob'"
    ).fetchone()[0] == 0
    db.close()


def test_world_entity_search_orders_by_absolute_timestamp():
    from world.world_model import search_world_entities

    db = make_db()
    upsert_world_entity(
        db, "creator", "object:first", "object", {"label": "clock"},
        source_type="observed", confidence=0.5,
    )
    upsert_world_entity(
        db, "creator", "object:second", "object", {"label": "clock"},
        source_type="observed", confidence=0.5,
    )
    db.execute(
        "UPDATE world_entities SET last_observed_at=? WHERE id=?",
        ("2026-11-26T09:00:00+02:00", "object:first"),
    )
    db.execute(
        "UPDATE world_entities SET last_observed_at=? WHERE id=?",
        ("2026-11-26T08:30:00Z", "object:second"),
    )
    results = search_world_entities(db, "creator", "clock")
    assert [item["id"] for item in results] == ["object:second", "object:first"]
    db.close()


def test_entity_relations_order_by_absolute_timestamp():
    from world.world_model import get_entity_relations

    db = make_db()
    for entity_id, entity_type in (
        ("person:creator", "person"),
        ("place:home", "place"),
        ("place:work", "place"),
    ):
        upsert_world_entity(
            db, "creator", entity_id, entity_type, {"label": entity_id},
            source_type="taught", confidence=0.8,
        )
    add_world_relation(
        db, "creator", "person:creator", "place:home",
        relation_type="lives_at", source_type="observed", confidence=0.7,
    )
    add_world_relation(
        db, "creator", "person:creator", "place:work",
        relation_type="works_at", source_type="observed", confidence=0.7,
    )
    db.execute(
        "UPDATE world_relations SET updated_at=? WHERE predicate=?",
        ("2026-11-26T09:00:00+02:00", "lives_at"),
    )
    db.execute(
        "UPDATE world_relations SET updated_at=? WHERE predicate=?",
        ("2026-11-26T08:30:00Z", "works_at"),
    )
    results = get_entity_relations(db, "creator", "person:creator")
    assert [item["predicate"] for item in results] == ["works_at", "lives_at"]
    db.close()


@pytest.mark.parametrize("raw_properties", ["", "{broken", "[]", "null", '"scalar"', '{"value": NaN}', '{"value": Infinity}'])
def test_world_entity_reads_mark_corrupt_properties_instead_of_fabricating_empty_object(
    raw_properties,
):
    db = make_db()
    upsert_world_entity(
        db, "creator", "object:clock", "object", {"label": "horloge"},
        source_type="observed", confidence=0.8,
    )
    db.execute(
        "UPDATE world_entities SET properties_json=? WHERE id=? AND user_id=?",
        (raw_properties, "object:clock", "creator"),
    )

    item = get_world_entity(db, "creator", "object:clock")
    assert item is not None
    assert item["properties"] is None
    assert item["properties_valid"] is False

    results = search_world_entities(db, "creator", "object")
    found = next(entry for entry in results if entry["id"] == "object:clock")
    assert found["properties"] is None
    assert found["properties_valid"] is False

    stored = db.execute(
        "SELECT properties_json FROM world_entities WHERE id=? AND user_id=?",
        ("object:clock", "creator"),
    ).fetchone()["properties_json"]
    assert stored == raw_properties
    db.close()


@pytest.mark.parametrize("raw_properties", ["", "{broken", "[]", "null", '"scalar"', '{"value": NaN}', '{"value": Infinity}'])
def test_upsert_refuses_to_replace_corrupt_world_properties(raw_properties):
    db = make_db()
    upsert_world_entity(
        db, "creator", "object:clock", "object", {"label": "horloge"},
        source_type="observed", confidence=0.4,
    )
    db.execute(
        "UPDATE world_entities SET properties_json=? WHERE id=? AND user_id=?",
        (raw_properties, "object:clock", "creator"),
    )
    before = dict(db.execute(
        "SELECT * FROM world_entities WHERE id=? AND user_id=?",
        ("object:clock", "creator"),
    ).fetchone())

    with pytest.raises(ValueError, match="propriétés existantes.*corrompues"):
        upsert_world_entity(
            db, "creator", "object:clock", "object", {"label": "nouvelle horloge"},
            source_type="confirmed", confidence=1.0,
        )

    after = dict(db.execute(
        "SELECT * FROM world_entities WHERE id=? AND user_id=?",
        ("object:clock", "creator"),
    ).fetchone())
    assert after == before
    assert after["properties_json"] == raw_properties
    db.close()


def test_upsert_still_updates_valid_world_properties_with_stronger_evidence():
    db = make_db()
    upsert_world_entity(
        db, "creator", "object:clock", "object", {"label": "horloge"},
        source_type="observed", confidence=0.4,
    )

    updated = upsert_world_entity(
        db, "creator", "object:clock", "object", {"label": "pendule"},
        source_type="confirmed", confidence=1.0,
    )

    assert updated["properties"] == {"label": "pendule"}
    assert updated["properties_valid"] is True
    assert updated["source_type"] == "confirmed"
    db.close()


def test_world_entity_reads_and_upserts_fail_closed_on_excessive_json_nesting():
    db = make_db()
    upsert_world_entity(
        db, "creator", "object:clock", "object", {"label": "horloge"},
        source_type="observed", confidence=0.4,
    )
    raw_properties = '{"nested":' * 12000 + '0' + '}' * 12000
    db.execute(
        "UPDATE world_entities SET properties_json=? WHERE id=? AND user_id=?",
        (raw_properties, "object:clock", "creator"),
    )

    item = get_world_entity(db, "creator", "object:clock")
    assert item is not None
    assert item["properties"] is None
    assert item["properties_valid"] is False
    found = next(
        entry for entry in search_world_entities(db, "creator", "object")
        if entry["id"] == "object:clock"
    )
    assert found["properties"] is None
    assert found["properties_valid"] is False

    with pytest.raises(ValueError, match="propriétés existantes.*corrompues"):
        upsert_world_entity(
            db, "creator", "object:clock", "object", {"label": "nouvelle horloge"},
            source_type="confirmed", confidence=1.0,
        )
    stored = db.execute(
        "SELECT properties_json FROM world_entities WHERE id=? AND user_id=?",
        ("object:clock", "creator"),
    ).fetchone()["properties_json"]
    assert stored == raw_properties
    db.close()


def test_upsert_converts_excessive_new_property_nesting_to_validation_error():
    db = make_db()
    properties = {}
    for _ in range(12000):
        properties = {"nested": properties}

    with pytest.raises(ValueError, match="non compatible JSON"):
        upsert_world_entity(
            db, "creator", "object:deep", "object", properties,
            source_type="taught", confidence=0.8,
        )

    assert db.execute("SELECT COUNT(*) FROM world_entities").fetchone()[0] == 0
    db.close()
