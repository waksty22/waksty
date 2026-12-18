"""One-shot conversational associations, with arbitrary user-supplied terms."""
import re
import unicodedata

from accelerated_teaching_memory import learn_once

_ATOM = r"[^\W\d_]+(?:[-'][^\W\d_]+)*"
_TERM = rf"{_ATOM}(?:\s+{_ATOM}){{0,3}}"
_END = r"\s*[.!]*$"


def _key(text):
    return " ".join(unicodedata.normalize("NFC", text).replace("’", "'").casefold().split())


def interpret(text):
    """Use grammatical relations, never a vocabulary list or a guessed fact."""
    text = " ".join(text.strip().replace("’", "'").split())
    if not text or len(text) > 500 or "?" in text:
        return None
    role = re.fullmatch(rf"je suis (?:ton|ta) (?P<term>{_TERM}){_END}", text, re.I)
    if role:
        return "relationship", "", role["term"]
    alias = re.fullmatch(
        rf"(?:(?:pour toi|entre nous|chez nous)[ ,]+)?[«\"“]?(?P<term>{_TERM})[»\"”]?\s*,?\s+"
        rf"(?:équivaut à|est un autre mot pour|c'est un autre mot pour|est synonyme de|"
        rf"veut dire la même chose que|est le même mot que)\s+[«\"“]?(?P<meaning>{_TERM})[»\"”]?{_END}",
        text, re.I,
    )
    if alias:
        return "equivalent", alias["term"], alias["meaning"]
    definition = re.fullmatch(
        rf"[«\"“]?(?P<term>{_ATOM})[»\"”]?[,]?\s+"
        r"(?:c'est|est|ça veut dire)\s+(?P<meaning>(?:celui|celle|ce|quelqu'un|quelque chose|la personne|l'objet)\s+qui\s+[^?!.]+)[.!]*",
        text, re.I,
    )
    if definition:
        return "definition", definition["term"], definition["meaning"]
    return None


def init_associations(db):
    db.execute("""CREATE TABLE IF NOT EXISTS recipe_associations (
        kind TEXT NOT NULL, term TEXT NOT NULL, value TEXT NOT NULL,
        value_text TEXT NOT NULL, source TEXT NOT NULL,
        PRIMARY KEY(kind,term,value))""")


def store(db, message, relation, channel):
    kind, term, value = relation
    learn_once(db, user_message=message, literal_excerpt=message, channel=channel, teaching_intent=True)
    db.execute("INSERT OR IGNORE INTO recipe_associations VALUES(?,?,?,?,?)",
               (kind, _key(term), _key(value), value, message))


def acknowledgement(relation):
    kind, term, value = relation
    if kind == "relationship":
        return f"J’ai retenu que tu es « {value} » pour moi."
    if kind == "definition":
        return f"J’ai retenu ton sens de « {term} » : {value}."
    return f"J’ai retenu que « {term} » et « {value} » veulent dire la même chose entre nous."


def recall_identity(db):
    roles = db.execute(
        "SELECT value,value_text FROM recipe_associations WHERE kind='relationship' ORDER BY value LIMIT 2"
    ).fetchall()
    if not roles:
        return None
    name = db.execute(
        "SELECT name FROM recipe_conversational_names WHERE role='user'"
    ).fetchone()
    result = []
    for key, original in roles:
        matches = db.execute(
            "SELECT term FROM recipe_associations WHERE kind='equivalent' AND value=? "
            "UNION SELECT value FROM recipe_associations WHERE kind='equivalent' AND term=? "
            "ORDER BY 1 LIMIT 2", (key, key)
        ).fetchall()
        label = matches[0][0] if len(matches) == 1 else original
        result.append(f"tu m’as dit que tu es mon « {label} »")
    joined = " et ".join(result)
    return (f"Tu es {name[0]}, et {joined}." if name else joined[0].upper() + joined[1:] + ".")


def recall_meaning(db, word):
    values = db.execute(
        "SELECT value_text FROM recipe_associations WHERE term=? AND kind IN ('equivalent', 'definition') "
        "ORDER BY value_text LIMIT 2", (_key(word),)
    ).fetchall()
    if len(values) == 1:
        return f"Tu m’as appris que « {word} » veut dire « {values[0][0]} » entre nous."
    if values:
        return f"Tu m’as appris plusieurs sens pour « {word} ». Lequel veux-tu dire ?"
    return None
