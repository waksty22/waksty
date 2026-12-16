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
    assert server.api_sentence_exercise(server.SentenceExercise(text="Lina aime?"), auth=owner) == result
    assert result["relation"]["source_type"] == "confirmed"
    assert result["roles"]["predicate"][0]["meaning"] == "apprécie"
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


def test_multiword_transfer_preserves_roles_and_rejects_conflicting_labels(tmp_path):
    import sqlite3
    path = tmp_path / "transfer.sqlite"
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    init_language_tables(db)
    init_world_tables(db)
    labels = {"asset:1": "Le train bleu", "asset:2": "La voiture", "area:1": "la gare"}
    for key, label in labels.items():
        upsert_world_entity(db, "owner", key, "object", {"label": label}, "confirmed")
    for word in "le train bleu la voiture passe devant gare".split():
        record_heard_word(db, "owner", word)
        for state in WORD_STATES[1:]:
            advance_word(db, "owner", word, state, "sens initial", "Enseignement supervisé")
    add_world_relation(db, "owner", "asset:1", "area:1", "passe devant", source_type="taught")
    assert practice_sentence(db, "owner", "Le train bleu passe devant ?")["sentence"] == (
        "Le train bleu passe devant la gare."
    )
    correct_word_definition(db, "owner", "devant", "à l’avant", "Position revue par le superviseur")
    add_world_relation(db, "owner", "asset:2", "area:1", "passe devant", source_type="confirmed")
    db.commit()
    db.close()
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        result = practice_sentence(db, "owner", "LA VOITURE passe devant ?")
        assert result["sentence"] == "La voiture passe devant la gare."
        assert result["roles"]["predicate"][1]["meaning"] == "à l’avant"
        assert not practice_sentence(db, "owner", "La gare passe devant la voiture.")["sentence"]
        upsert_world_entity(db, "owner", "asset:3", "object", {"label": "La voiture"}, "taught")
        add_world_relation(db, "owner", "asset:3", "area:1", "passe devant", source_type="taught")
        assert practice_sentence(db, "owner", "La voiture passe devant ?")["reason"] == "ambiguous"
        db.execute("""UPDATE world_entities SET properties_json='{"label":"A","label":"La voiture"}'
                      WHERE id='asset:3'""")
        assert practice_sentence(db, "owner", "La voiture passe devant ?") == result
    finally:
        db.close()
