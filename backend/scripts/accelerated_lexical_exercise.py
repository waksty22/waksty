"""Offline lexical exercise only; never called by the production server."""
import sqlite3
from pathlib import Path

def acquire_definition(workspace: Path, word: str, meaning: str, *, confirmed: bool):
    from accelerated_recipe_environment import build_environment
    from learning.language import init_language_tables, record_heard_word, advance_word, normalize_word
    if confirmed is not True or not isinstance(meaning, str) or not meaning.strip():
        raise ValueError("Explicit confirmed definition required")
    env = build_environment(workspace, {})
    database = env["CHAPPIE_SQLITE_PATH"]
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        init_language_tables(connection)
        connection.commit()
        with connection:
            clean = normalize_word(word)
            existing = connection.execute(
                "SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
                ("creator", clean),
            ).fetchone()
            if existing is not None:
                raise ValueError("Exercise requires a previously unknown word")
            record_heard_word(connection, "creator", clean)
            for state in ("imitated", "recognized", "understood", "usable"):
                result = advance_word(connection, "creator", clean, state,
                                      meaning=meaning.strip(),
                                      evidence="confirmed synthetic one-shot lexical exercise")
            return result
    finally:
        connection.close()
