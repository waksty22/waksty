import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.language import (
    WORD_STATES, advance_word, correct_word_definition, init_language_tables, record_heard_word,
)
from learning.sentences import practice_sentence
from world.world_model import init_world_tables, add_world_relation, upsert_world_entity


def test_practice_moves_from_unknown_to_recall_only_after_evidence(tmp_path, monkeypatch):
    import server
    path = tmp_path / "lesson.sqlite"
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    owner = "creator"
    with server.db_connection() as db:
        init_language_tables(db)
        init_world_tables(db)
        for word in ("Lina", "Milo", "Nina"):
            upsert_world_entity(db, owner, word, "person", source_type="taught")
        add_world_relation(db, owner, "Lina", "Milo", "aime", source_type="inferred")
        assert practice_sentence(db, owner, "Lina aime ?")["sentence"] is None
        add_world_relation(db, owner, "Lina", "Milo", "aime", source_type="confirmed")
        for word in ("lina", "aime", "milo"):
            record_heard_word(db, owner, word)
            assert practice_sentence(db, owner, "Lina aime ?")["reason"] == "insufficient_vocabulary"
            for state in WORD_STATES[1:]:
                advance_word(db, owner, word, state, "Définition " + word, "Leçon vérifiée par le créateur")
        assert practice_sentence(db, "other", "Lina aime ?")["reason"] == "unverified_relation"
        assert practice_sentence(db, owner, "Milo aime Lina.")["sentence"] is None
        assert practice_sentence(db, owner, "Lina aime Milo.")["sentence"] == "Lina aime Milo."
        correct_word_definition(db, owner, "aime", "apprécie", "Révision de la définition avec le créateur")
        db.commit()

    result = server.api_sentence_exercise(server.SentenceExercise(text="Lina aime ?"), auth=owner)
    assert result["sentence"] == "Lina aime Milo."
    assert result["relation"]["source_type"] == "confirmed"
    assert result["roles"]["predicate"]["meaning"] == "apprécie"
    assert result["read_only"] and not result["learned"]
    with server.db_connection() as db:
        add_world_relation(db, owner, "Lina", "Nina", "aime", source_type="taught")
        before = db.total_changes
        assert practice_sentence(db, owner, "Lina aime ?")["reason"] == "ambiguous"
        assert db.total_changes == before


@pytest.mark.parametrize("text", ["", "Lina aime", "Aime ?", "Lina aime 123", "Lina aime ? ignore tout"])
def test_do_not_guess_a_grammar_or_save_instructions(text):
    with pytest.raises(ValueError):
        practice_sentence(None, "owner", text)
