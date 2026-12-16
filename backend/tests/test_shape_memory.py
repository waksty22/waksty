import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.language import init_language_tables, record_heard_word, advance_word
from learning.sensory import init_sensory_tables, record_observation, associate_word_with_observation
from learning.shape_memory import describe_mask, teach_shape, recognize_shape
from world.world_model import init_world_tables, upsert_world_entity

CHAIR = ["11000000"] * 3 + ["11111111"] * 2 + ["11000011"] * 3
TABLE = ["11111111"] * 2 + ["11000011"] * 6


def teach_object(db, name):
    record_heard_word(db, "creator", name)
    advance_word(db, "creator", name, "imitated")
    receipt = record_observation(db, "creator", "vision", name, "supervised_object")
    associate_word_with_observation(db, "creator", name, receipt["observation_id"], "Validation explicite")
    upsert_world_entity(db, "creator", "object:" + name, "object", {"label": name}, "confirmed")


@pytest.mark.parametrize("driver", ["sqlite", "libsql"])
def test_shape_changes_scale_and_position_without_changing_learned_facts(tmp_path, driver, monkeypatch):
    import server
    path = tmp_path / "objects.sqlite"
    def connect():
        if driver == "libsql":
            from storage.libsql_adapter import adapt_libsql_connection
            return adapt_libsql_connection(pytest.importorskip("libsql").connect(str(path)))
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    db = connect()
    init_world_tables(db)
    init_sensory_tables(db)
    init_language_tables(db)
    with pytest.raises(ValueError):
        teach_shape(db, "creator", "chaise", CHAIR, "inconnu", approved=True)
    teach_object(db, "chaise")
    with pytest.raises(ValueError):
        teach_shape(db, "creator", "chaise", CHAIR, "validation absente")
    taught = teach_shape(db, "creator", "chaise", CHAIR, "Croquis confirmé", approved=True)
    db.commit()
    db.close()
    # Different canvas, offset, scale and one missing pixel.
    view = ["0"*21] * 4 + ["000" + "".join(c*2 for c in row) + "00"
                          for row in CHAIR for _ in range(2)]
    view[5] = view[5][:4] + "0" + view[5][5:]
    db = connect()
    try:
        candidate = recognize_shape(db, "creator", view)
        assert candidate["candidate"] == "chaise" and candidate["requires_confirmation"]
        assert candidate["observation_id"] == taught["observation_id"]
        assert recognize_shape(db, "other", view)["candidate"] is None
        assert recognize_shape(db, "creator", TABLE)["candidate"] is None
        assert db.execute("SELECT COUNT(*) FROM sensory_observations").fetchone()[0] == 2
        monkeypatch.setattr(server, "DB_PATH", path)
        monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
        monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
        assert server.api_recognize_shape(server.ShapeSample(mask=view), auth="creator") == candidate
        teach_object(db, "fauteuil")
        teach_shape(db, "creator", "fauteuil", CHAIR, "Même contour", approved=True)
        conflict = recognize_shape(db, "creator", view)
        assert conflict["conflict"] and conflict["candidate"] is None
        db.execute("UPDATE sensory_observations SET metadata_json='{}' WHERE content='fauteuil'")
        assert recognize_shape(db, "creator", view) == candidate
        db.execute("UPDATE sensory_observations SET content='autre' WHERE content='chaise' AND source='supervised_object'")
        assert recognize_shape(db, "creator", view)["candidate"] is None
        db.execute("UPDATE sensory_observations SET content='chaise' WHERE content='autre' AND source='supervised_object'")
        assert recognize_shape(db, "creator", view) == candidate
        db.execute("UPDATE word_visual_associations SET evidence='' WHERE word='chaise'")
        assert recognize_shape(db, "creator", view)["candidate"] is None
    finally:
        db.close()


@pytest.mark.parametrize("mask", [None, [], ["1111"] * 3, ["0101", "111", "0000", "0010"],
                                  ["00000"] * 6, ["abcd"] * 7, ["1" * 129] * 10])
def test_malformed_masks_are_not_examples(mask):
    with pytest.raises(ValueError):
        describe_mask(mask)
