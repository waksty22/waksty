"""Offline recipe adapter for explicitly confirmed lexical lessons."""
import sqlite3
from pathlib import Path
from accelerated_recipe_environment import build_environment
from learning.language import (
    init_language_tables, record_confirmed_turn_learning, advance_word,
    normalize_word, WORD_STATES,
)

def teach_confirmed_turn(workspace: Path, text: str, word: str, meaning: str, *, confirmed: bool):
    if confirmed is not True or not isinstance(meaning, str) or not meaning.strip():
        raise ValueError("Explicit confirmation required")
    word = normalize_word(word)
    meaning = meaning.strip()
    env = build_environment(workspace, {})
    db = sqlite3.connect(env["CHAPPIE_SQLITE_PATH"])
    db.row_factory = sqlite3.Row
    try:
        init_language_tables(db)
        db.commit()
        with db:
            db.execute("BEGIN IMMEDIATE")
            return teach_in_transaction(db, text, word, meaning)
    finally:
        db.close()


def teach_in_transaction(db, text, word, meaning):
    """Apply a confirmed lesson inside the caller's transaction."""
    existing = db.execute("SELECT meaning FROM personal_vocabulary WHERE user_id=? AND word=?", ("creator", word)).fetchone()
    if existing and existing["meaning"]:
        raise ValueError("Existing definition requires the correction mechanism")
    result = record_confirmed_turn_learning(db, "creator", text, evidence="Confirmed isolated recipe turn")
    matches = [row for row in result["taught"] if row["word"] == word and row["meaning"] == meaning]
    if len(matches) != 1 or len(result["taught"]) != 1:
        raise ValueError("Exactly one matching explicit lesson required")
    row = matches[0]
    for state in WORD_STATES[WORD_STATES.index(row["state"]) + 1:]:
        row = advance_word(db, "creator", word, state, meaning=meaning,
                           evidence="Confirmed isolated accelerated lexical lesson")
    return row
