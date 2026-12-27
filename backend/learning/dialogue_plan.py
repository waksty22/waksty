"""Plan conservative French dialogue acts. No implicit consent or profile data."""

from dataclasses import dataclass
import re
from .ordered_concepts import clean, collections
from .conversation_intents import RANK


@dataclass(frozen=True)
class Clause:
    surface: str
    question: bool


# Repairs are restricted to question grammar. Never correct a label, name or fact.
_PREFIX = re.compile(
    r"^(?:(?:dis[- ]moi|rappelle[- ]moi|j'aimerais savoir|je voudrais savoir|"
    r"(?:est[- ]ce que )?(?:tu (?:peux|pourrais|saurais|veux bien)|peux-tu|pourrais-tu|saurais-tu|voudrais-tu) (?:me )?(?:dire|rappeler|redire))"
    r"[, ]+)",
    re.I,
)
_QUESTION = re.compile(
    r"^(?:qui|quoi|quand|comment|quel(?:le)?s?|qu'est[- ]ce|est[- ]ce|où|pourquoi|que|lequel|laquelle)\b"
)


_FILLERS = re.compile(
    r"^(?:(?:euh+|heu+|bah|ben|alors|du coup|au fait|bon|dis donc|s'il te plaît)[, ]+){1,5}"
)
_RESTART = re.compile(r"[, ]+(?:enfin|pardon|je veux dire|plutôt)[, ]+")


def question_core(raw):
    """Repair only a question frame. Never complete a declaration or alter a fact."""
    text = _FILLERS.sub("", clean(raw).rstrip(" ?!."))
    if raw.rstrip().endswith("?"):
        parts = _RESTART.split(text)
        if len(parts) == 2 and _QUESTION.match(parts[0]) and _QUESTION.match(parts[1]):
            text = parts[1]
    for _ in range(2):
        text = _FILLERS.sub("", _PREFIX.sub("", text))
    text = re.sub(r"[, ]+(?:s'il te plaît|stp|si tu veux bien)$", "", text)
    if _QUESTION.match(text):
        text = re.sub(
            r"^(comment|qui|où|quel(?:le)?s?) (?:euh+|heu+)\s*,?\s+", r"\1 ", text
        )
        text = re.sub(r"^(comment|où|quand) est[- ]ce (?:que |qu')", r"\1 ", text)
        text = re.sub(
            r"^(quel(?:le)?s?) (?:est|sont) (?:déjà|donc) ",
            lambda m: m[0].replace("déjà ", "").replace("donc ", ""),
            text,
        )
    return text


def resume_reference(raw):
    """A topic change must name its scope. The caller must revalidate the cursor."""
    text = clean(raw).strip(" .?!")
    match = re.fullmatch(
        r"(?:revenons|retournons|pour revenir) (?:aux|au|à la|à l') ?([^,;?!]+)[,;] (.+)",
        text,
    )
    if not match:
        return None
    return match[1], match[2]


def question_form(raw):
    text = clean(raw).rstrip(" ?!.")
    unwrapped = question_core(raw)
    if (
        unwrapped != text
        and re.fullmatch(r"(?:mon|ton) (?:prénom|prenom|surnom|nom)", unwrapped)
        and _PREFIX.match(_FILLERS.sub("", text))
    ):
        return "quel est " + unwrapped.replace("prenom", "prénom") + "?"
    if (
        unwrapped != text
        and re.fullmatch(r"(?:les .+|la liste (?:de |des ).+)", unwrapped)
        and _PREFIX.match(_FILLERS.sub("", text))
    ):
        return "rappelle-moi " + unwrapped + "?"
    # Convert indirect possessive questions without interpreting the complement as a fact.
    indirect = re.fullmatch(
        r"(?:tu (?:te souviens|connais)|(?:tu peux |pourrais-tu )?me (?:redire|rappeler)|rappelle-moi|dis-moi) (?:de )?(mon|ton) (prénom|prenom|surnom|nom)(?:[, ]+s'il te plaît)?",
        text,
    )
    if indirect:
        return (
            "quel est "
            + indirect[1]
            + " "
            + indirect[2].replace("prenom", "prénom")
            + "?"
        )
    if raw.rstrip().endswith("?"):
        # Repair interrogative inversion only, leaving learned labels intact.
        unwrapped = re.sub(
            r"^(?:tu sais|tu te rappelles|tu te souviens|t'as retenu) (?:de )?(?=(?:comment|qui|quel|où|que) )",
            "",
            unwrapped,
        )
    if raw.rstrip().endswith("?"):
        # Apply after removing indirect question wrappers, including ASR spaces.
        unwrapped = re.sub(r"^comment m[' ](?:appelle[- ]je|appelle[- ]t[- ]on)$", "comment je m'appelle", unwrapped)
        unwrapped = re.sub(r"^comment t[' ]appelles[- ]tu$", "comment tu t'appelles", unwrapped)
    if not (_QUESTION.match(unwrapped) or raw.endswith("?")):
        return raw
    if unwrapped != text and not (
        _QUESTION.match(unwrapped)
        or unwrapped.startswith(("ça veut dire quoi ", "c'est quoi "))
    ):
        return raw
    text = re.sub(r"^(?:ben|alors|du coup|au fait)[, ]+", "", unwrapped)
    text = re.sub(r"\s+(?:s'il te plaît|stp)$", "", text).rstrip(",")
    text = re.sub(
        r"^(comment (?:je m|tu t))[' ]app?ell?es?$",
        lambda m: m[1] + ("'appelles" if "tu " in m[1] else "'appelle"),
        text,
    )
    text = re.sub(
        r"^(quel(?:le)? (?:est )?)(?:donc )?(?:mon|ton) ",
        lambda m: m[0].replace("donc ", ""),
        text,
    )
    text = re.sub(
        r"^(?:c'est quoi|quel est) (mon|ton) prenom$", r"quel est \1 prénom", text
    )
    text = re.sub(
        r"^(?:quel(?:le)? (?:est|serait)|c'est quoi) (le|la) (\w+) (?:élément|terme|membre) (?:de la liste |de |des |du )(.+)$",
        r"quel est \1 \2 \3",
        text,
    )
    text = re.sub(
        r"^(?:ça veut dire quoi|c'est quoi la définition de) (.+)$",
        r"que signifie \1",
        text,
    )
    text = re.sub(
        r"^(?:c'est quoi|quel est) (mon|ton) (?:petit nom|blaze)$",
        r"quel est \1 nom",
        text,
    )
    text = re.sub(
        r"^comment (?:on me nomme|on m'appelle|je me nomme)$",
        "comment je m'appelle",
        text,
    )
    text = re.sub(
        r"^comment (?:on te nomme|on t'appelle|tu te nommes)$",
        "comment tu t'appelles",
        text,
    )
    text = re.sub(
        r"^(?:quel est le sens de|quelle est la signification de|qu'est-ce que (?:veut dire|signifie)) ([^?.,!]+)$",
        r"que signifie \1",
        text,
    )
    if text == clean(raw).rstrip(" ?!."):
        return raw
    return text + "?"


def plan(message):
    """Split only explicit boundaries. Never transform a subordinate clause into a lesson."""
    value = message.replace("’", "'").strip()
    if any(c in value for c in ('"', "«", "»", "…", "\n")) or ".." in value:
        return (Clause(message, "?" in message),)
    if re.search(
        r"^(?:n['’]|ne |si |imagine |suppose |peut-être |il a dit |elle a dit )",
        clean(value),
    ) and re.search(r"[;.!?]\s+\w", value):
        return ()
    if ":" not in value:
        value = re.sub(r"\s*;\s*", ". ", value)
    parts = re.split(
        r"(?<=[?!.])\s+|,?\s+(?:et|puis)\s+(?=(?:comment|qui|quels?|quelle|pourquoi|peux-tu|est-ce|rappelle-moi)\b)",
        value,
        flags=re.I,
    )
    if len(parts) > 6 or any(not part for part in parts):
        return ()
    return tuple(
        Clause(question_form(part), "?" in part or bool(_QUESTION.match(clean(part))))
        for part in parts
    )


def order_answer(db, owner, first, second, relation):
    """Only compare members of a single unambiguous taught order."""
    matches = [
        s for s in collections(db, owner) if first in s.members and second in s.members
    ]
    if first == second or len(matches) != 1:
        return None
    seq = matches[0]
    a, b = seq.members.index(first), seq.members.index(second)
    return seq, a, b, (a < b if relation == "avant" else a > b)


def trace_cause(db, owner, event, limit=6, *, proofs=None):
    """Taught rules only. Branches, cycles and depth limits block a conclusion."""
    chain = [event]
    for _ in range(limit):
        from .grounded_conditions import resolve

        effect, support, conflict = resolve(db, owner, chain[-1])
        if conflict or effect in chain:
            return tuple(chain), True
        if not effect:
            return tuple(chain), False
        if proofs is not None:
            proofs.extend(support)
        chain.append(effect)
    return tuple(chain), True


def focus_intent(text):
    """Return a cursor operation, not a resolved personal reference."""
    text = clean(text).strip(" .?!")
    bare = text.removeprefix("et ")
    if bare in {"l'autre", "l autre", "l'autre élément"}:
        return "other"
    if bare in {
        "tu es sûr",
        "tu es sûre",
        "t'es sûr",
        "comment tu le sais",
        "comment le sais-tu",
        "d'où tu sais ça",
        "pourquoi",
        "quelle est ta source",
    }:
        return "source"
    if bare in {
        "c'était quand",
        "quand l'as-tu appris",
        "quand est-ce que je te l'ai dit",
    }:
        return "date"
    if bare in {
        "celui-ci",
        "celle-ci",
        "celui-là",
        "celle-là",
        "ça",
        "ceci",
        "cela",
        "il",
        "elle",
    }:
        return "repeat"
    if bare.startswith(("le ", "la ")) and bare[3:] in RANK:
        return RANK[bare[3:]]
    return None


def infer(db, owner, text):
    """Read-only order and causal reasoning, limited to facts of the requesting owner."""
    query = clean(question_form(text)).strip(" .?!")
    cause = re.fullmatch(
        r"(?:que se passe-t-il ensuite|quelles sont les conséquences) (?:quand|lorsque) (.+)",
        query,
    )
    if cause:
        proofs = []
        path, ambiguous = trace_cause(db, owner, cause[1], proofs=proofs)
        return {
            "kind": "cause",
            **({"premises": proofs} if proofs and not ambiguous else {}),
            "status": "ambiguous"
            if ambiguous
            else "inferred"
            if len(path) > 1
            else "unknown",
            "path": list(path) if not ambiguous and len(path) > 1 else [],
        }
    from .sequence_questions import navigate
    navigation = navigate(db, owner, query)
    if navigation:
        return navigation
    pair = re.fullmatch(
        r"(?:est-ce que )?(.+?) (?:est|vient|passe) (avant|après) (.+)", query
    )
    if (
        pair
        and ("?" in text or query.startswith("est-ce que "))
        and not _QUESTION.match(pair[1])
    ):
        order = order_answer(db, owner, pair[1], pair[3], pair[2])
        if not order:
            return {"kind": "order", "status": "unknown"}
        seq, a, b, agrees = order
        return {
            "kind": "order",
            "status": "inferred",
            "agrees": agrees,
            "title": seq.title,
            "positions": [a, b],
            "members": [pair[1], pair[3]],
        }
    return None
