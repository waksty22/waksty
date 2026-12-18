"""Shared write boundary for deliberately taught recipe memories.

The interpreter may select a literal span, never confer authority or write.
All callers supply a user-authored record and explicit teaching intent.
"""
from typing import Literal

from memory.episodic_memory import (
    init_memory_tables,
    save_episodic_memory,
    search_episodic_memories,
)

Channel = Literal["text", "camera", "live"]
CHANNELS = frozenset({"text", "camera", "live"})
CATEGORY = "recipe_teaching"
OWNER = "creator"


def initialize_teaching_memory(db):
    init_memory_tables(db)


def _literal_source(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 4000 or "\x00" in value:
        raise ValueError("Invalid teaching source")
    return " ".join(value.split())


def learn_once(db, *, user_message: str, literal_excerpt: str, channel: Channel, teaching_intent: bool):
    """Store the user's words as taught, not the interpreter's deductions.

    The caller owns the transaction. This helper neither commits nor calls
    a provider. The same literal fact remains one record across channels.
    """
    if teaching_intent is not True or channel not in CHANNELS:
        raise ValueError("An explicit recipe teaching action is required")
    source = _literal_source(user_message)
    quote = _literal_source(literal_excerpt)
    if len(quote) > 1000 or quote not in source:
        raise ValueError("A lesson must be grounded in the user's own words")
    return save_episodic_memory(
        db, OWNER, quote, category=CATEGORY, source_type="taught",
        confidence=1.0, tags=["recipe_teaching"],
    )


def recall_taught(db, question: str, *, limit=6):
    """Retrieve personal evidence, without asserting an interpreted claim."""
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError("Invalid recall limit")
    candidates = search_episodic_memories(db, OWNER, _literal_source(question), limit=30)
    return [entry for entry in candidates if entry["category"] == CATEGORY
            and entry["source_type"] == "taught"][:limit]


def recent_taught(db, limit=6):
    """Bounded read-only context; no notes from unrelated memory categories."""
    return [r[0] for r in db.execute(
        """SELECT content FROM memories_v19 WHERE user_id=? AND category=?
           AND source_type='taught' ORDER BY updated_at DESC,id DESC LIMIT ?""",
        (OWNER, CATEGORY, limit),
    )]
