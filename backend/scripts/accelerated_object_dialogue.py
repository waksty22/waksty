"""French adapter over the shared supervised object and world stores."""
import re

from learning.object_learning import (
    _require_known_object, compare_known_objects, correct_object_property, teach_object_property,
)
from world.world_model import add_world_relation, get_entity_relations

OWNER = "creator"
_WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_OBJECT = rf"(?:(?:le|la|les|mon|ma|ce|cette) |l')?({_WORD})"
_DIRECTIONS = {"à gauche de": "à droite de", "à droite de": "à gauche de",
               "devant": "derrière", "derrière": "devant"}
_KEYS = "couleur|texture|taille|forme|fonction|usage|matière|catégorie"
_VALUE = rf"{_WORD}(?: {_WORD}){{0,6}}"


def _known(db, *words):
    try:
        for word in words:
            _require_known_object(db, OWNER, word)
        return True
    except ValueError:
        return False


def _properties(db, word, key):
    return [row[0] for row in db.execute(
        """SELECT property_value FROM object_properties
           WHERE user_id=? AND object_id=? AND property_key=? ORDER BY property_value""",
        (OWNER, "object:" + word, key),
    )]


def _locations(db, word):
    entity = "object:" + word
    for row in get_entity_relations(db, OWNER, entity):
        direction = row["predicate"]
        if direction not in _DIRECTIONS:
            continue
        direct = row["subject_id"] == entity
        other = row["object_id"] if direct else row["subject_id"]
        if other.startswith("object:"):
            yield (direction if direct else _DIRECTIONS[direction]), other[7:]


def object_turn(db, message, *, can_teach, referent=None):
    """Only take lessons from the user's literal words about grounded objects."""
    text = " ".join(message.casefold().replace("’", "'").split()).rstrip(" .!?")
    text = re.sub(r"\bdu (?=" + _WORD + r"(?: est |$))", "de le ", text) if " sert à " not in text else text
    unknown = "Je ne reconnais pas encore cet objet. Montre-le-moi en me donnant son nom."
    if re.search(r"\b(?:cet objet|ce dernier|cette dernière)\b", text):
        if not referent:
            return "De quel objet parles-tu ? Donne-moi son nom pour éviter une confusion.", False
        text = re.sub(r"\b(?:cet objet|ce dernier|cette dernière)\b", referent, text, count=1)
    lookup = re.fullmatch(rf"(?:à quoi sert|quel est l'usage de) {_OBJECT}", text)
    key = "fonction"
    if not lookup:
        lookup = re.fullmatch(rf"quelle est la ({_KEYS}) de {_OBJECT}", text)
        if lookup:
            key = lookup[1].replace("è", "e").replace("é", "e")
    if not lookup:
        lookup = re.fullmatch(rf"de quelle couleur est {_OBJECT}", text)
        key = "couleur"
    if lookup:
        word = lookup.groups()[-1]
        if not _known(db, word):
            return unknown, False
        values = _properties(db, word, key)
        if len(values) != 1:
            return f"Je ne suis pas sûr de sa {key}. Peux-tu préciser ?", False
        return f"Tu m’as appris ceci pour « {word} » ({key}) — {values[0]}.", False
    where = re.fullmatch(rf"où (?:est|se trouve) {_OBJECT}", text)
    if where:
        word = where[1]
        if not _known(db, word):
            return unknown, False
        places = [f"{direction} « {other} »" for direction, other in _locations(db, word)]
        if not places:
            return "Je ne connais pas sa position.", False
        return f"D’après ton indication, « {word} » est " + " et ".join(places[:3]) + ".", False
    comparison = re.fullmatch(
        rf"(?:compare|quelle est la différence entre) {_OBJECT} (?:avec|et) {_OBJECT}", text)
    if comparison:
        first, second = comparison.groups()
        if first == second or not _known(db, first, second):
            return "Montre-moi deux objets distincts et nomme-les pour que je puisse comparer.", False
        result = compare_known_objects(db, OWNER, first, second)
        facts = []
        for prop, detail in result["property_details"].items():
            if len(detail[first]) == len(detail[second]) == 1:
                a, b = detail[first][0]["value"], detail[second][0]["value"]
                facts.append(f"{prop} — {first} et {second} ont en commun « {a} »" if a == b else
                             f"{prop} — {first} « {a} », {second} « {b} »")
        return (". ".join(facts[:4]) + "." if facts else
                "Je n’ai pas encore de propriété comparable pour les deux objets."), False
    if (not can_teach or "?" in message or len(message) > 500 or
            re.search(r"\b(?:pas|peut-être|jamais|ou|si|non|plus|probablement|peut)\b", text)):
        return None
    spatial = re.fullmatch(rf"{_OBJECT} est ({'|'.join(_DIRECTIONS)}) {_OBJECT}", text)
    if spatial:
        first, direction, second = spatial.groups()
        if not _known(db, first, second):
            return unknown, False
        if first == second or (_DIRECTIONS[direction], second) in set(_locations(db, first)):
            return "Cette position est contradictoire. Peux-tu préciser ?", False
        add_world_relation(db, OWNER, "object:" + first, "object:" + second,
                           relation_type=direction, source_type="taught")
        return f"J’ai retenu que « {first} » est {direction} « {second} ».", True
    colour = re.fullmatch(
        rf"{_OBJECT} est (rouge|bleu|bleue|vert|verte|jaune|orange|violet|violette|rose|"
        r"blanc|blanche|noir|noire|gris|grise|brun|brune|marron|beige|turquoise)", text)
    if colour:
        text = f"la couleur de {colour[1]} est {colour[2]}"
    usage = re.fullmatch(rf"{_OBJECT} (?:sert à|permet de) ({_VALUE})", text)
    old = None
    if usage:
        word, value = usage.groups()
        key = "fonction"
    else:
        fact = re.fullmatch(
            rf"(?:la |l')({_KEYS}) de {_OBJECT} est ({_VALUE}?)(?: au lieu de ({_VALUE}))?", text)
        if not fact:
            return None
        key, word, value, old = fact.groups()
        key = key.replace("è", "e").replace("é", "e")
    if not _known(db, word):
        return unknown, False
    prior = _properties(db, word, key)
    if prior and prior != [value]:
        if not old or prior != [old]:
            return f"J’ai déjà retenu « {prior[0]} ». Pour corriger, précise la nouvelle valeur au lieu de l’ancienne.", False
        correct_object_property(db, OWNER, word, key, old, value, message)
    elif old:
        return "Je ne retrouve pas cette ancienne valeur. Je ne change rien.", False
    else:
        teach_object_property(db, OWNER, word, key, value, evidence=message)
    return f"J’ai retenu pour « {word} » ({key}) — {value}.", True
