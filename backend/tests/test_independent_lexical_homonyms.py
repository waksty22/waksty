"""Independent lexical transfer cases; no provider or production data."""
import sqlite3

import pytest

from learning.language import WORD_STATES, advance_word, init_language_tables, record_heard_word
from learning.sentences import practice_sentence
from world.world_model import init_world_tables, add_world_relation, upsert_world_entity


@pytest.mark.parametrize("query,expected,reason", [
    ("La grue soulève ?", "La grue soulève la caisse.", None),
    ("La grue mange ?", "La grue mange le poisson.", None),
    ("La grue observe ?", None, "ambiguous"),
    ("La grue transporte ?", None, "unverified_relation"),
    ("Le poisson mange la grue.", None, "unverified_relation"),
])
def test_homonym_context_and_abstention(tmp_path, query, expected, reason):
    db = sqlite3.connect(tmp_path / "lexical.sqlite")
    db.row_factory = sqlite3.Row
    try:
        init_language_tables(db)
        init_world_tables(db)
        for key, label in [
            ("machine", "La grue"), ("bird", "La grue"),
            ("box", "la caisse"), ("fish", "le poisson"),
        ]:
            upsert_world_entity(db, "owner", key, "object", {"label": label}, "confirmed")
        for word in "la grue soulève caisse mange le poisson observe transporte".split():
            record_heard_word(db, "owner", word)
            for state in WORD_STATES[1:]:
                advance_word(db, "owner", word, state, "sens enseigné", "Corpus supervisé")
        for subject, target, predicate in [
            ("machine", "box", "soulève"), ("bird", "fish", "mange"),
            ("machine", "box", "observe"), ("bird", "fish", "observe"),
        ]:
            add_world_relation(db, "owner", subject, target, predicate, source_type="confirmed")
        db.commit()
        before = db.total_changes
        result = practice_sentence(db, "owner", query)
        assert result["sentence"] == expected
        assert result.get("reason") == reason
        assert result["read_only"] and not result["learned"]
        assert db.total_changes == before
    finally:
        db.close()
