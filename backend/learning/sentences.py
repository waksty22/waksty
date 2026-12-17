"""Read-only subject–predicate–object exercises using personal knowledge."""
import re

from .language import _require_user_id, MAX_WORD_LENGTH
from .sensory import _load_strict_metadata


def _word(text):
    return (isinstance(text, str) and 0 < len(text) <= MAX_WORD_LENGTH
            and re.fullmatch(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", text) is not None)


def _phrase(text, limit):
    if not isinstance(text, str) or len(text) > 200:
        return None
    words = text.split()
    if not 1 <= len(words) <= limit or not all(_word(word) for word in words):
        return None
    return " ".join(words)


def _entity_name(row, role):
    # Reject duplicate keys and corrupted labels instead of silently turning
    # an implementation ID into a purportedly learned name.
    try:
        properties = _load_strict_metadata(row[role + "_properties"])
    except ValueError:
        return None
    return _phrase(properties.get("label", row[role + "_id"]), 5)


def _matching_relations(db, owner, terms):
    # A predicate may contain up to three words. Enumerate only those that
    # leave room for both arguments. Keep queries bounded on large archives.
    keys = sorted({" ".join(terms[start:end]).casefold()
                   for start in range(1, min(6, len(terms) - 1))
                   for end in range(start + 1, min(len(terms), start + 4))})
    slots = ",".join("?" for _ in keys)
    normalized_query = " ".join(terms).casefold()
    cursor = 0
    while True:
        rows = db.execute(
            f"""SELECT r.id, r.subject_id, r.predicate, r.object_id, r.source_type, r.confidence,
                       s.properties_json AS subject_properties, o.properties_json AS object_properties
                FROM world_relations r
                JOIN world_entities s ON s.id=r.subject_id AND s.user_id=r.user_id
                JOIN world_entities o ON o.id=r.object_id AND o.user_id=r.user_id
                WHERE r.user_id=? AND r.id>? AND r.predicate IN ({slots})
                  AND r.source_type IN ('taught','confirmed') AND r.confidence>0 AND r.confidence<=1
                  AND s.source_type IN ('confirmed','taught') AND o.source_type IN ('confirmed','taught')
                  AND s.confidence>0 AND s.confidence<=1 AND o.confidence>0 AND o.confidence<=1
                ORDER BY r.id LIMIT 50""", (owner, cursor, *keys),
        ).fetchall()
        for row in rows:
            subject, predicate, target = (
                _entity_name(row, "subject"), _phrase(row["predicate"], 3), _entity_name(row, "object")
            )
            if not (subject and predicate and target):
                continue
            comparison = " ".join((subject, predicate, "?" if terms[-1] == "?" else target))
            if comparison.casefold() == normalized_query:
                yield (subject, predicate, target), {
                    k: row[k] for k in ("id", "subject_id", "predicate", "object_id", "source_type", "confidence")
                }
        if len(rows) < 50:
            return
        cursor = rows[-1]["id"]


def practice_sentence(db, user_id, text):
    """Match or complete a bounded clause. Never save a guess as a fact."""
    owner = _require_user_id(user_id)
    if not isinstance(text, str) or not 1 <= len(text) <= 256:
        raise ValueError("Phrase invalide.")
    normalized = text.strip().removesuffix(".").strip()
    # Accept a completion marker attached to the predicate as well as a spaced marker.
    if normalized.endswith("?"):
        normalized = normalized[:-1].rstrip() + " ?"
    terms = normalized.split()
    if (not 3 <= len(terms) <= 13 or not all(_word(t) for t in terms[:-1])
            or not (terms[-1] == "?" or _word(terms[-1]))):
        raise ValueError("Indique un sujet, une relation puis un complément ou un point d’interrogation.")
    empty = {"sentence": None, "learned": False, "read_only": True}
    matches = _matching_relations(db, owner, terms)
    match = next(matches, None)
    if not match:
        return dict(empty, reason="unverified_relation")
    if next(matches, None):
        return dict(empty, reason="ambiguous")
    parts, relation = match
    groups = [part.casefold().split() for part in parts]
    words = list(dict.fromkeys(word for group in groups for word in group))
    slots = ",".join("?" for _ in words)
    known = {item["word"]: dict(item) for item in db.execute(
        f"""SELECT word, meaning, evidence, updated_at FROM personal_vocabulary
            WHERE user_id=? AND word IN ({slots}) AND state='usable'""",
        (owner, *words),
    ).fetchall() if all(isinstance(item[k], str) and item[k].strip() for k in ("meaning", "evidence"))}
    missing = [word for word in words if word not in known]
    if missing:
        return dict(empty, reason="insufficient_vocabulary", missing=missing)
    roles = {role: [known[w] for w in group]
             for role, group in zip(("subject", "predicate", "object"), groups)}
    return dict(empty, sentence=" ".join(parts) + ".", relation=relation, roles=roles)
