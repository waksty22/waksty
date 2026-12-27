"""Small French intent grammar. No domain inventory or inferred personal facts."""

from dataclasses import dataclass
import re
from .ordered_concepts import clean


@dataclass(frozen=True)
class Act:
    kind: str
    subject: str = ""
    values: tuple[str, ...] = ()
    index: int = 0


ORDINALS = (
    "premier",
    "deuxième",
    "troisième",
    "quatrième",
    "cinquième",
    "sixième",
    "septième",
    "huitième",
    "neuvième",
    "dixième",
)
RANK = {word: i + 1 for i, word in enumerate(ORDINALS)}
RANK.update(première=1, second=2, seconde=2, dernier=-1, dernière=-1)
GRAMMAR = set(
    "ça ceci cela qui quoi que ou peut-être probablement si pas non jamais et je il elle on nous tu vous ils elles mais donc est sont dans aussi puis un une des les de la le pour mon ma toi moi mes oui merci bien avec".split()
)


def elements(text, *, bare=False):
    if any(c in text for c in "?!…:") or text.endswith((",", ";", " et", " puis")):
        return ()
    if re.search(r"[,;]|\b(?:puis|et)\b", text):
        parts = re.split(r"\s*[,;]\s*(?:(?:puis|et) )?| (?:puis|et) ", text)
    elif bare:
        parts = text.split()
    else:
        return ()
    if not 2 <= len(parts) <= 32 or len(set(parts)) != len(parts):
        return ()
    for part in parts:
        if (
            len(part) > 60
            or not re.fullmatch(r"[^\W\d_]+(?:[ '-][^\W\d_]+)*", part)
            or part.split()[-1] in GRAMMAR
            or set(part.split())
            & {"ou", "peut-être", "pas", "je", "tu", "si", "probablement"}
        ):
            return ()
    return tuple(parts)


def lesson_and_question(message):
    """Only combine an explicit lesson and a question about its own subject."""
    from .ordered_concepts import topic_key

    clauses = re.split(r"[.!]\s+|\s+puis\s+(?=quel)", clean(message), flags=re.I)
    if len(clauses) != 2 or not message.strip().endswith("?"):
        return None
    lesson, query = map(parse, clauses)
    if (
        lesson
        and lesson.kind == "teach"
        and lesson.values
        and query
        and query.kind in {"rank", "list"}
        and topic_key(lesson.subject) == topic_key(query.subject)
    ):
        return lesson, query
    return None


def split_name_turn(message):
    pieces = re.split(
        r"[,!. ]+et\s+(?:toi|vous)(?:\s*[, ]\s*comment (?:tu t'appelles|t'appelles-tu))?\s*[?!.]*$",
        message.strip().replace("’", "'"),
        flags=re.I,
    )
    return pieces[0] if len(pieces) == 2 and "?" not in pieces[0] else None


def parse(message):
    text = clean(message).rstrip(" .!?")
    tokens = text.split()
    if not tokens or len(text) > 600:
        return None
    rank = re.fullmatch(r"et (?:le|la) (\w+)", text)
    if rank and rank[1] in RANK:
        return Act("rank_again", index=RANK[rank[1]])
    numeric = re.fullmatch(r"quel(?:le)? (.+?) (?:est|se trouve) (?:en|à la) position ([1-9]|[12]\d|3[0-2])", text)
    if numeric:
        return Act("rank", numeric[1], index=int(numeric[2]))
    implicit_numeric = re.fullmatch(r"(?:et )?(?:en|à la) position ([1-9]|[12]\d|3[0-2])", text)
    if implicit_numeric and "?" in message:
        return Act("rank_again", index=int(implicit_numeric[1]))
    if text in (
        "et après",
        "et juste après",
        "et juste avant",
        "juste avant",
        "juste après",
        "et ensuite",
        "le suivant",
        "la suivante",
        "et avant",
        "le précédent",
        "la précédente",
    ):
        return Act(
            "step",
            index=-1 if tokens[-1] in ("avant", "précédent", "précédente") else 1,
        )
    if text in ("et toi", "et vous", "et toi alors"):
        return Act("reciprocal")
    if text in ("pourquoi", "lequel", "laquelle"):
        return Act("explain", text)
    query = re.fullmatch(
        r"(?:(?:est-ce que |est ce que )?tu connais|connais-tu|tu te souviens de|peux-tu (?:réciter|énumérer|me rappeler)|quels sont|quelles sont|récite(?:-moi)?|énumère(?:-moi)?|rappelle-moi|donne-moi) (les [^?]+|la (?:liste|suite) (?:de |des ).+)",
        text,
    )
    if query:
        return Act("list", re.sub("^la (?:liste|suite) (?:de |des )", "", query[1]))
    m = re.fullmatch(
        r"(?:quel(?:le)? est |c'est quoi |donne-moi |rappelle-moi )?(?:le|la) (\w+) (.+)",
        text,
    )
    if m and m[1] in RANK:
        return Act("rank", m[2], index=RANK[m[1]])
    nested = re.fullmatch(
        r"(avant|après) (?:le|la) (.+?) (avant|après) (.+?),? comment c'est", text
    )
    if nested and nested[1] == nested[3]:
        return Act("neighbor", nested[2], (nested[4].rstrip(","),),
                   -2 if nested[1] == "avant" else 2)
    m = re.fullmatch(
        r"(?:(?:quel(?:le)? (.+?)|qu'est-ce qui|qui) (?:vient|se trouve|est) |qu'y a-t-il |et )(?:juste )?(après|avant) (.+)",
        text,
    )
    if m:
        return Act("neighbor", m[1] or "", (m[3],), 1 if m[2] == "après" else -1)
    m = re.fullmatch(
        r"(?:est-ce que )?(.+?) (?:fait partie des|appartient aux) (.+)", text
    )
    if m and "?" in message:
        return Act("member", m[2], (m[1],))
    if "?" in message or "…" in message or ".." in message:
        return None
    m = re.fullmatch(
        r"(?:c'est|ce sont|c'étaient|voilà) (les .+?) que je (?:t'ai|viens de te) (?:donn(?:é|er)|cit(?:é|er)|énumér(?:é|er))e?s?",
        text,
    )
    if m:
        return Act("bind", m[1])
    m = re.fullmatch(r"(.+?) (?:est |c'est )?(?:le|la) (\w+) (.+)", text)
    if m and m[2] in RANK:
        return Act("check", m[3], (m[1],), RANK[m[2]])
    correction = tokens[0].strip(",:") in ("corrige", "correction", "rectifie")
    body = re.sub(r"^(?:corrige|correction|rectifie)\s*[:,]?\s*", "", text)
    body = re.sub(r"^(?:voici |retiens (?:que )?|apprends )", "", body)
    body = re.sub(r"^(?:la )?(?:liste|suite|séquence) (?:de |des )", "", body)
    body = re.sub("^les sous-catégories des ", "les sous-catégories de ", body)
    if set(body.split()) & {
        "pas",
        "jamais",
        "probablement",
        "peut-être",
        "si",
        "non",
        "ou",
    }:
        return None
    m = re.fullmatch(r"(.+?)(?:\s*:\s*|,? (?:sont|ce sont|dans l'ordre)\s+)(.+)", body)
    if m and (":" in body or body.startswith("les ")) and len(m[1]) <= 100:
        if ":" in body and not (
            body.startswith("les ")
            or correction
            or text.startswith(
                (
                    "liste ",
                    "la liste ",
                    "suite ",
                    "la suite ",
                    "séquence ",
                    "la séquence ",
                    "voici ",
                    "retiens ",
                    "apprends ",
                )
            )
        ):
            return None
        return Act(
            "replace" if correction else "teach",
            m[1],
            elements(m[2], bare=":" in body or "dans l'ordre" in body),
        )
    return None


def visual_target(message):
    """Return a visual reference, never an object label."""
    text = clean(message).rstrip(" ?!.")
    noun = re.sub(r"^(?:tu reconnais|tu vois|c'est quoi|comment (?:ça )?s'appelle|montre-moi|regarde) ", "", text)
    size = re.fullmatch(r"(?:(?:celui|celle|l'objet|le truc) )?(?:le|la) plus (petit|grand)e?", noun)
    if size:
        return Act("size", "small" if size[1]=="petit" else "large")
    if re.fullmatch(r"(?:celui|celle|l'objet|le truc) (?:que je viens de déplacer|qui (?:vient de bouger|a bougé))", noun):
        return Act("motion","moved")
    if re.fullmatch(r"(?:celui|celle|l'objet|le truc) (?:devant|derrière) l'autre",noun):
        return Act("depth", "derrière" if "derrière" in noun else "devant")
    if noun in {"ce que je te montre","celui-ci","celle-ci","celui-là","celle-là"}:
        return Act("point")
    if noun == "ce que je viens de te montrer":
        return Act("recent")
    hue = r"(rouge|verte?|bleue?|jaune|cyan|magenta)"
    pair = re.fullmatch(
        rf"(?:le truc|l'objet|celui|celle|le|la) {hue} (?:à (gauche|droite)|à côté|près) (?:du|de la|de l'objet|du truc) {hue}",
        noun,
    )
    if pair:
        return Act("neighbour", pair[1], (pair[3], pair[2] or "near"))
    color=re.fullmatch(r"(?:le truc|l'objet|celui|celle) (rouge|verte?|bleue?|jaune|cyan|magenta)",noun)
    if color:
        return Act("select",color[1])
    if re.fullmatch(
        r"(?:(?:tu reconnais|tu vois|regarde|montre-moi) )?(?:celui|celle) (?:de|à) (?:gauche|droite)",
        text,
    ):
        return Act("side", text.split()[-1])
    if re.fullmatch(
        r"(?:(?:tu reconnais|c'est quoi|comment (?:ça )?s'appelle) )?(?:l'objet|celui|celle|le truc) (?:dans ma main|que je tiens(?: dans ma main)?)",
        text,
    ):
        return Act("hand")
    if re.fullmatch(
        r"(?:(?:tu te rappelles|tu reconnais|comment s'appelle) )?(?:celui|celle|l'objet|le truc) que je viens de te montrer",
        text,
    ):
        return Act("recent")
    if text in {
        "c'est quoi ça",
        "c'est quoi ca",
        "c'est quoi ceci",
        "c'est quoi cela",
        "qu'est-ce que c'est",
        "qu'est ce que c'est",
        "ça s'appelle comment",
        "c'est quoi, ça",
    }:
        return Act("point")
    m = re.fullmatch(
        r"(?:comment (?:ça |ca )?s'appelle|c'est quoi|tu reconnais|quel est le nom (?:du|de l'))[, ]+(?:(?:le |l')?(?:truc|objet)|celui) (.+)",
        text,
    )
    if m:
        return Act("select", m[1])
    return None
