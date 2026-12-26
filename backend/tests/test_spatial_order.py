import sqlite3

import pytest

from learning.language import init_language_tables
from learning.sensory import init_sensory_tables
from learning.spatial_order import relative_position
from tests.test_shape_memory import teach_object
from world.world_model import init_world_tables, add_world_relation


def test_order_requires_a_grounded_chain_after_restart(tmp_path):
    path = tmp_path / "spatial.sqlite"

    def edge(db, a, relation, b):
        add_world_relation(
            db,
            "creator",
            "object:" + a,
            "object:" + b,
            relation_type=relation,
            source_type="taught",
        )

    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        for init in (init_world_tables, init_language_tables, init_sensory_tables):
            init(db)
        for word in ("deran", "veku", "ofalo"):
            teach_object(db, word)
        edge(db, "deran", "devant", "veku")
        edge(db, "ofalo", "derrière", "veku")
    db.close()
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row

        def ask():
            return relative_position(db, "creator", "ofalo", "deran", "devant")

        assert ask() == {"relation": "derrière", "steps": 2, "uncertain": False}
        assert (
            relative_position(db, "creator", "ofalo", "deran", "à gauche de")[
                "relation"
            ]
            is None
        )
        with pytest.raises(ValueError):
            relative_position(db, "other", "ofalo", "deran", "devant")
        db.execute("SAVEPOINT missing")
        db.execute("DELETE FROM word_visual_associations WHERE word='veku'")
        assert ask()["uncertain"]
        db.execute("ROLLBACK TO missing")
        edge(db, "ofalo", "devant", "deran")
        assert ask()["uncertain"] and ask()["relation"] is None


def test_vertical_inverse_and_nontransitive_distances(tmp_path):
    path = tmp_path / "vertical.sqlite"
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        for init in (init_world_tables, init_language_tables, init_sensory_tables):
            init(db)
        for word in ("deran", "veku", "ofalo"):
            teach_object(db, word)
        for first, second in [("deran", "veku"), ("veku", "ofalo")]:
            for direction in ("au-dessus de", "près de"):
                add_world_relation(db, "creator", "object:" + first, "object:" + second,
                                   relation_type=direction, source_type="taught")
    db.close()
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row

        def ask(second, direction):
            return relative_position(db, "creator", "ofalo", second, direction)

        assert ask("deran", "au-dessus de") == {
            "relation": "au-dessous de", "steps": 2, "uncertain": False
        }
        assert ask("deran", "près de")["relation"] is None
        assert ask("veku", "loin de")["relation"] == "près de"
        with pytest.raises(ValueError):
            relative_position(db, "other", "ofalo", "veku", "près de")
        add_world_relation(db, "creator", "object:ofalo", "object:veku",
                           relation_type="loin de", source_type="confirmed")
        assert ask("veku", "près de") == {
            "relation": None, "steps": None, "uncertain": True
        }
