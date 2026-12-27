"""French adapter over the shared supervised object and world stores."""
import re

from accelerated_visual_recipe import COLOURS, _COMPOUND, object_label

from learning.object_learning import (
    _require_known_object, compare_known_objects, correct_object_property, teach_object_property,
)
from learning.spatial_order import DISTANCES, INVERSE as _DIRECTIONS, relative_position
from world.world_model import add_world_relation, get_entity_relations

OWNER = "creator"
_WORD = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_OBJECT = rf"(?:(?:le|la|les|mon|ma|ce|cette) |l')?({_WORD})"
CURRENT_OBJECT = r"(?:cet objet|ce dernier|cette dernière|ceci|cela)"
PREVIOUS_OBJECT = r"(?:le précédent|la précédente|l'objet précédent)"
REFERENCE = re.compile(rf"\b(?:{PREVIOUS_OBJECT}|{CURRENT_OBJECT})\b", re.I)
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
    seen = set()
    for row in get_entity_relations(db, OWNER, entity):
        direction = row["predicate"]
        if direction not in _DIRECTIONS:
            continue
        direct = row["subject_id"] == entity
        other = row["object_id"] if direct else row["subject_id"]
        if other.startswith("object:") and _known(db, other[7:]):
            resolved = relative_position(db, OWNER, word, other[7:], direction)
            pair = (resolved["relation"], other[7:])
            if resolved["steps"] == 1 and pair not in seen:
                seen.add(pair)
                yield pair


def _normalize_objects(db, text):
    # Resolve only attested compounds. "couleur de ..." is normally grammar.
    if len(text) <= 500:
        for label in re.findall(rf"(?=\b({_COMPOUND})\b)", text):
            if len(label)<=80 and _known(db, object_label(label)):
                text = re.sub(rf"\b{re.escape(label)}\b", object_label(label), text)
    return re.sub(r"\bdu (?=" + _WORD + r"(?: est |$))", "de le ", text) if " sert à " not in text else text


_SPATIAL = rf"{_OBJECT} (?:est|se trouve|est situé|est située) (?:maintenant |désormais )?({'|'.join(_DIRECTIONS)}) {_OBJECT}"


def _spatial_text(text):
    text = re.sub(r"\b(au|en) (dessus|dessous)\b", r"au-\2", text)
    text = re.sub(r"\b(?:proche|à proximité|à côté) (de|du|des)\b", r"près \1", text)
    text = re.sub(r"\b(?:éloigné|éloignée) (de|du|des)\b", r"loin \1", text)
    return text


def _place(db, first, direction, second, *, moved):
    if first == second:
        return "Précise deux objets différents.", False
    predicates = tuple(sorted(DISTANCES)) if direction in DISTANCES else (direction, _DIRECTIONS[direction])
    a, b = "object:" + first, "object:" + second
    order = relative_position(db, OWNER, first, second, direction)
    if order["relation"] == direction and order["steps"] == 1:
        return "J’ai déjà retenu cette position.", False
    # Keep the original episodes. Replace only this pair's taught placement
    # on the named axis and only on an explicit movement.
    db.execute("SAVEPOINT change_position")
    try:
        if moved:
            db.execute("""DELETE FROM world_relations
                WHERE user_id=? AND source_type='taught' AND predicate IN (?,?)
                AND ((subject_id=? AND object_id=?) OR (subject_id=? AND object_id=?))""",
                (OWNER, *predicates, a, b, b, a))
            order = relative_position(db, OWNER, first, second, direction)
        if order["uncertain"] or order["relation"] not in (None, direction):
            db.execute("ROLLBACK TO change_position")
            return "Cette position est contradictoire. Peux-tu préciser quels objets ont changé de place ?", False
        add_world_relation(db, OWNER, a, b, relation_type=direction, source_type="taught")
    except Exception:
        db.execute("ROLLBACK TO change_position")
        raise
    finally:
        db.execute("RELEASE change_position")
    return f"J’ai retenu que « {first} » est {direction} « {second} ».", True


def _side_reference(db, side):
    # A previous explicit, committed placement is evidence. A guessed label isn't.
    last = db.execute("""
        SELECT c.content FROM recipe_turns t JOIN conversations c ON c.id=t.first_id
        WHERE t.last_id=(SELECT MAX(last_id) FROM recipe_turns) AND t.learned=1 AND c.user_id=?
        AND (julianday('now')-julianday(c.created_at))*86400 BETWEEN -1 AND 120
    """,(OWNER,)).fetchone()
    if not last:
        return None
    text=" ".join(last[0].casefold().replace("’","'").split()).rstrip(" .!")
    pair=re.fullmatch(_SPATIAL,_normalize_objects(db,text))
    if not pair or pair[2] not in ("à gauche de","à droite de") or not _known(db,pair[1],pair[3]):
        return None
    resolved=relative_position(db,OWNER,pair[1],pair[3],pair[2])
    if resolved["relation"]==pair[2]:
        return pair[1] if side in pair[2] else pair[3]


def object_turn(db, message, *, can_teach, referent=None, accepted_properties=None):
    """Only take lessons from the user's literal words about grounded objects."""
    text = " ".join(message.casefold().replace("’", "'").split()).rstrip(" .!?")
    if referent and re.match(r"^(?:il|elle|ça) (?:sert|permet|est|fait|produit) ", text):
        text = "cet objet " + text.split(" ", 1)[1]
    text = _normalize_objects(db,text)
    side = re.search(r"\b(?:celui|celle) de (gauche|droite)\b",text)
    if side:
        item=_side_reference(db,side[1])
        if not item:
            return "De quels objets parles-tu ? Précise leurs positions ou utilise leurs noms.",False
        text=text[:side.start()]+item+text[side.end():]
    unknown = "Je ne reconnais pas encore cet objet. Montre-le-moi en me donnant son nom."
    if REFERENCE.search(text):
        if not referent:
            return "De quel objet parles-tu ? Donne-moi son nom pour éviter une confusion.", False
        text = REFERENCE.sub(referent, text, count=1)
    describe = re.fullmatch(rf"(?:que sais-tu (?:de|sur)|parle-moi de|décris(?:-moi)?|que connais-tu de) {_OBJECT}",text)
    if describe:
        word=describe[1]
        if not _known(db,word):
            return None
        facts=db.execute("""
            SELECT property_key, MIN(property_value) FROM object_properties
            WHERE user_id=? AND object_id=? AND source_type IN ('taught','confirmed')
            GROUP BY property_key HAVING COUNT(DISTINCT property_value)=1
            ORDER BY property_key LIMIT 8""",(OWNER,"object:"+word)).fetchall()
        if facts:
            return f"Tu m’as montré « {word} ». " + ". ".join(
                f"{key.capitalize()} — {value}" for key,value in facts) + ".",False
        return f"Tu m’as montré « {word} ». Quelle est sa particularité ?",False
    lookup = re.fullmatch(rf"(?:à quoi sert|à quoi sert-il|quelle est la fonction de) {_OBJECT}", text)
    if not lookup:
        lookup = re.fullmatch(rf"{_OBJECT} sert à quoi", text)
    key = "fonction"
    if not lookup:
        lookup = re.fullmatch(rf"quel est l'usage de {_OBJECT}", text)
        key = "usage"
    if not lookup:
        lookup = re.fullmatch(rf"quelle est la ({_KEYS}) de {_OBJECT}", text)
        if lookup:
            key = lookup[1].replace("è", "e").replace("é", "e")
    if not lookup:
        lookup = re.fullmatch(rf"(?:de quelle couleur est {_OBJECT})", text) or re.fullmatch(rf"{_OBJECT} est de quelle couleur", text)
        key = "couleur"
    if lookup:
        word = lookup.groups()[-1]
        if not _known(db, word):
            return unknown, False
        values = _properties(db, word, key)
        if not values and key in ("usage", "fonction"):
            values = _properties(db, word, "fonction" if key == "usage" else "usage")
        if len(values) != 1:
            return f"Je ne suis pas sûr de sa {key}. Peux-tu préciser ?", False
        return f"Tu m’as appris ceci pour « {word} » ({key}) — {values[0]}.", False
    category = re.fullmatch(rf"(?:est-ce que )?{_OBJECT} (?:est|fait partie de) (?:un|une|la catégorie) ({_WORD})", text)
    sound = re.fullmatch(rf"(?:quel (?:bruit|son) (?:fait|produit)|quel est le (?:bruit|son) de) {_OBJECT}", text)
    if sound:
        if not _known(db, sound[1]):
            return unknown, False
        sounds = _properties(db, sound[1], "son")
        if len(sounds) == 1:
            return f"Tu as associé le son « {sounds[0]} » à « {sound[1]} ».", False
        return "Je n’ai pas de lien certain avec un son.", False
    if category and ("?" in message or text.startswith("est-ce que ")):
        word, proposed = category.groups()
        if not _known(db, word):
            return unknown, False
        categories = _properties(db, word, "categorie")
        if len(categories) != 1:
            return "Je ne connais pas encore sa catégorie.", False
        if categories[0] == proposed:
            return f"Oui, tu as classé « {word} » dans la catégorie « {proposed} ».", False
        return f"Je connais seulement sa catégorie « {categories[0]} ». Je ne peux pas confirmer l’autre.", False
    group = re.fullmatch(rf"quels (?:objets|exemples) (?:sont|font partie) (?:de |dans )?la catégorie ({_WORD})", text)
    if group:
        members = []
        for row in db.execute("""SELECT object_id FROM object_properties
            WHERE user_id=? AND property_key='categorie' AND property_value=?
            AND object_id LIKE 'object:%' ORDER BY object_id""",(OWNER,group[1])):
            word = row[0][7:]
            if _known(db,word) and _properties(db, word, "categorie") == [group[1]]:
                members.append(word)
            if len(members) == 10:
                break
        if members:
            return "Parmi les objets que tu m’as montrés, je retrouve " + ", ".join(members) + ".", False
        return "Je ne retrouve pas d’exemple confirmé de cette catégorie.", False
    where = re.fullmatch(rf"où (?:est|se trouve) {_OBJECT}", text)
    if where:
        word = where[1]
        if not _known(db, word):
            return unknown, False
        places = [f"{direction} « {other} »" for direction, other in _locations(db, word)]
        if not places:
            return "Je ne connais pas sa position.", False
        return f"D’après ton indication, « {word} » est " + " et ".join(places[:3]) + ".", False
    if "?" in message or text.startswith("est-ce que "):
        asked=re.fullmatch(rf"(?:est-ce que )?{_SPATIAL}",_spatial_text(text))
        if asked:
            first, direction, second=asked.groups()
            if not _known(db,first,second):
                return unknown,False
            result=relative_position(db,OWNER,first,second,direction)
            if not result["relation"]:
                return "Je ne peux pas établir cette position avec les indications disponibles.",False
            source="Je le déduis de tes indications" if result["steps"]>1 else "Tu m’as indiqué cette position"
            return f"{source}. « {first} » est {result['relation']} « {second} ».",False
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
    if (not can_teach or re.search(r"[?…]|\.\.", message) or len(message) > 500 or
            re.search(r"\b(?:pas|peut-être|jamais|ou|si|non|plus|probablement|peut)\b", text)):
        return None
    spatial = re.fullmatch(_SPATIAL, re.sub(r"^maintenant,? ", "", _spatial_text(text)))
    if spatial:
        first, direction, second = spatial.groups()
        if not _known(db, first, second):
            return unknown, False
        return _place(db, first, direction, second,
                      moved=text.startswith(("maintenant ", "maintenant,")) or bool(re.search(r" (?:est|se trouve|située?) (?:maintenant|désormais) ", text)))
    colour = re.fullmatch(rf"{_OBJECT} est ({COLOURS})", text)
    if colour:
        text = f"la couleur de {colour[1]} est {colour[2]}"
    usage = re.fullmatch(rf"{_OBJECT} (?:sert à|sert de|permet de|est utilisé[e]? pour) ({_VALUE}?)(?: au lieu de ({_VALUE}))?", text)
    old = None
    noise = re.fullmatch(rf"(?:le (?:son|bruit) de {_OBJECT} est|{_OBJECT} (?:fait|produit) le (?:son|bruit)) ({_VALUE}?)(?: au lieu de ({_VALUE}))?", text)
    if noise:
        from learning.sound_events import examples
        from accelerated_tones import known_tones

        word, value, old = noise[1] or noise[2], noise[3], noise[4]
        if not (any(row["content"].casefold() == value for row, _ in examples(db,OWNER))
                or any(name.casefold() == value for name in known_tones(db,OWNER))):
            return "Je n’ai pas entendu ce son sous ce nom. Fais-le-moi écouter d’abord.", False
        key = "son"
    elif category and not text.startswith("est-ce que ") and _known(db, category[1]):
        word, value = category.groups()
        key = "categorie"
    elif usage:
        word, value, old = usage.groups()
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
    if re.search(r"\b(?:et|de|du|des|pour|à|au|la|le|les|une?|que|est|lieu|en|sur|avec|quoi)$", value):
        return "La description semble incomplète. Peux-tu la terminer ?", False
    prior = _properties(db, word, key)
    if prior == [value]:
        if accepted_properties is not None:
            accepted_properties.append((word,key,value))
        return f"J’ai déjà retenu « {value} » pour « {word} ».", False
    if prior:
        if not old or prior != [old]:
            return f"J’ai déjà retenu « {prior[0]} ». Pour corriger, précise la nouvelle valeur au lieu de l’ancienne.", False
        correct_object_property(db, OWNER, word, key, old, value, message)
    elif old:
        return "Je ne retrouve pas cette ancienne valeur. Je ne change rien.", False
    else:
        teach_object_property(db, OWNER, word, key, value, evidence=message)
    return f"J’ai retenu pour « {word} » ({key}) — {value}.", True
