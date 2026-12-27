"""Resolve French nested relative positions using only a single consolidated list."""

import re
from .conversation_intents import RANK
from .ordered_concepts import collections, topic_key

_NUMBERS = "un une deux trois quatre cinq six sept huit neuf dix".split()
_DISTANCE = {word: max(1, i) for i, word in enumerate(_NUMBERS)}
_QUANTITY = r"(?:[1-9]\d?|" + "|".join(_NUMBERS) + ")"
_DIRECTION = re.compile(
    rf"(?:(?:juste|immédiatement) |({_QUANTITY}) (?:places?|positions?|rangs?) )?"
    r"(avant|après|précède|suit) (.+)"
)
_RELATIVE = re.compile(
    r"(?:celui|celle|ce|l'élément)(?: qui)? (?:(?:vient|se trouve|est) )?(.+)"
)
_TOPIC = re.compile(r"(?:le|la) (.+?) (?=(?:avant|après|qui |juste ))(.+)")
_HEAD = re.compile(
    r"(?:(?:qu'est-ce qui|qui|lequel|laquelle|quel(?:le)? (.+?)(?= (?:vient|est|se trouve|suit|précède|avant|après) )) (?:(?:vient|est|se trouve) )?|qu'y a-t-il )(.+)"
)
_RANK = re.compile(
    r"(?:(?:quel(?:le)? est |qui est |qu'est-ce qui est |donne-moi )?(?:(?:le|la) |l'élément |au |à la |en ){0,2})"
    r"(?:(?:rang|position|place|numéro) (?:numéro |n° ?)?([1-9]\d?)|([1-9]\d?)(?:e|ème|eme|er|re) (?:place|position|rang))"
    r" (?:dans |de |des |du )(?:la (?:liste|suite) (?:de |des |du ))?(.+)"
)


def distance(number):
    return int(number) if number and number.isdigit() else _DISTANCE.get(number, 1)


def relative_step(query):
    match = re.fullmatch(
        rf"(?:et )?({_QUANTITY}) (?:places?|positions?|rangs?) (avant|après)", query
    )
    if match:
        return distance(match[1]) * (-1 if match[2] == "avant" else 1)


def navigate(db, owner, query):
    """Parse outside in, then evaluate inside out. A missing intermediate
    neighbor is never a license to wrap around or cancel two steps."""
    if len(query) > 600 or any(c in query for c in "?!;:"):
        return None
    rank = _RANK.fullmatch(query)
    topics = set()
    steps = []
    if rank:
        topics.add(topic_key(rank[3]))
        index = int(rank[1] or rank[2]) - 1
        anchor = None
    else:
        head = _HEAD.fullmatch(query)
        if not head:
            return None
        topic, tail = head.groups()
        if topic and topic not in {"élément", "terme", "mot"}:
            topics.add(topic_key(topic))
        for _ in range(6):
            relation = _DIRECTION.fullmatch(tail)
            if not relation:
                break
            amount, op, tail = relation.groups()
            steps.append(distance(amount) * (-1 if op in {"avant", "précède"} else 1))
            relative = _RELATIVE.fullmatch(tail)
            nested = _TOPIC.fullmatch(tail)
            if relative:
                tail = relative[1]
            elif nested:
                topics.add(topic_key(nested[1]))
                tail = re.sub(r"^qui (?:(?:vient|est|se trouve) )?", "", nested[2])
            else:
                break
        ordinal = (
            RANK.get(tail.split(" ", 1)[1]) if tail.startswith(("le ", "la ")) else None
        )
        if not steps or (
            len(steps) == 1
            and abs(steps[0]) == 1
            and op in {"avant", "après"}
            and not ordinal
            and not relative
            and not nested
        ):
            return None
        anchor = None if ordinal else tail
        index = ordinal - 1 if ordinal else None
        if ordinal == -1:
            index = -1
    options = [
        s
        for s in collections(db, owner)
        if (not topics or topics == {topic_key(s.title)})
        and (anchor is None or anchor in s.members)
    ]
    result = {"kind": "navigation"}
    if len(options) != 1 or (not topics and anchor is None):
        return dict(result, status="ambiguous" if options else "unknown")
    seq = options[0]
    if anchor is not None:
        index = seq.members.index(anchor)
    elif index == -1:
        index = len(seq.members) - 1
    route = [index]
    for step in reversed(steps):
        route.append(route[-1] + step)
    if any(not 0 <= i < len(seq.members) for i in route):
        return dict(result, status="boundary")
    return dict(
        result,
        status="inferred",
        title=seq.title,
        positions=route,
        member=seq.members[route[-1]],
    )
