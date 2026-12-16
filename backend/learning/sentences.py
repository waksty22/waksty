"""Read-only subject–predicate–object exercises using personal knowledge."""
import re

from .language import _require_user_id, MAX_WORD_LENGTH


def _word(text):
    return (isinstance(text, str) and 0 < len(text) <= MAX_WORD_LENGTH
            and re.fullmatch(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*", text) is not None)


def practice_sentence(db, user_id, text):
    """Match or complete a three-word clause. Never save a guess as a fact."""
    owner = _require_user_id(user_id)
    if not isinstance(text, str) or not 1 <= len(text) <= 256:
        raise ValueError("Phrase invalide.")
    terms = text.strip().removesuffix(".").strip().split()
    if len(terms) != 3 or not all(_word(t) for t in terms[:2]) or not (
        terms[2] == "?" or _word(terms[2])
    ):
        raise ValueError("Indique un sujet, une relation puis un complément ou un point d’interrogation.")
    subject, predicate, target = terms
    empty = {"sentence": None, "learned": False, "read_only": True}
    # IDs must themselves be lexical names. Never verbalize opaque IDs,
    # inferred relations, arbitrary JSON labels or pieces of provider output.
    rows = db.execute(
        """SELECT r.id, r.subject_id, r.predicate, r.object_id, r.source_type, r.confidence
           FROM world_relations r
           JOIN world_entities s ON s.id=r.subject_id AND s.user_id=r.user_id
           JOIN world_entities o ON o.id=r.object_id AND o.user_id=r.user_id
           WHERE r.user_id=? AND r.subject_id=? COLLATE NOCASE AND r.predicate=?
             AND r.source_type IN ('taught','confirmed') AND r.confidence>0 AND r.confidence<=1
             AND s.source_type IN ('confirmed','taught') AND o.source_type IN ('confirmed','taught')
             AND s.confidence>0 AND o.confidence>0
             AND (?='?' OR r.object_id=? COLLATE NOCASE)
           LIMIT 2""", (owner, subject, predicate.casefold(), target, target),
    ).fetchall()
    if len(rows) != 1:
        return dict(empty, reason="ambiguous" if rows else "unverified_relation")
    row = rows[0]
    parts = [row[key] for key in ("subject_id", "predicate", "object_id")]
    if not all(_word(part) for part in parts):
        return dict(empty, reason="unverbalized_identifier")
    words = [part.casefold() for part in parts]
    known = {item["word"]: dict(item) for item in db.execute(
        """SELECT word, meaning, evidence, updated_at FROM personal_vocabulary
           WHERE user_id=? AND word IN (?,?,?) AND state='usable'""",
        (owner, *words),
    ).fetchall() if all(isinstance(item[k], str) and item[k].strip() for k in ("meaning", "evidence"))}
    missing = list(dict.fromkeys(word for word in words if word not in known))
    if missing:
        return dict(empty, reason="insufficient_vocabulary", missing=missing)
    return dict(empty, sentence=" ".join(parts) + ".", relation=dict(row),
                roles=dict(zip(("subject", "predicate", "object"), [known[w] for w in words])))
