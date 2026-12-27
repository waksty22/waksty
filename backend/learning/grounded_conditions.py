"""Re-evaluate rule premises against current owner-scoped knowledge on every read."""

import re
from . import ordered_concepts as memory, causal_learning, spatial_order

# An arbitrary observation context is not automatically executable as a rule.
PREFIX = "premise/v1 "
_TERM = r"[^\W\d_]+(?:[-' ][^\W\d_]+){0,6}"
_RELATIONS = (
    "fait partie des",
    "appartient aux",
    "vient avant",
    "vient après",
    *spatial_order.INVERSE,
)
_PAIR = re.compile(rf"({_TERM}) ({'|'.join(_RELATIONS)}) ({_TERM})")
_CLAUSE = r"[\w'-]+(?: [\w'-]+){1,13}"


def lesson(db, owner, raw, *, approved):
    """Only explicit affirmative clauses can introduce a supervised condition."""
    if not approved or len(raw) > 500:
        return None
    text = memory.clean(raw).rstrip(" .!")
    if re.search(
        r"[?…]|\.\.|\b(?:parfois|peut-être|probablement|pourrait|ou|suppose|crois|semble|pas|jamais)\b",
        raw,
        re.I,
    ):
        return None
    match = re.fullmatch(
        rf"(?:quand|lorsque) ({_CLAUSE}),? (?:seulement )?si (.+?), (?:alors )?({_CLAUSE})",
        text,
    )
    if not match:
        return None
    event, premise, outcome = match.groups()
    if (
        not _PAIR.fullmatch(premise)
        or any(t in text.split() for t in ("et", "sinon"))
        or text.count(" si ") != 1
    ):
        return (
            "Précise une condition d’ordre, de position ou d’appartenance à la fois.",
            False,
        )
    context = PREFIX + premise
    found = {
        row[0]
        for row in db.execute(
            """SELECT DISTINCT outcome FROM causal_observations
        WHERE user_id=? AND event=? AND context=? AND source_type='taught' LIMIT 2""",
            (owner, event, context),
        )
    }
    if found:
        if found == {outcome}:
            return ("Cette règle est déjà enregistrée.", False)
        return (
            "Un autre effet est déjà enseigné sous cette condition. Précise la différence.",
            False,
        )
    causal_learning.record_observation(
        db,
        owner,
        event,
        outcome,
        context=context,
        source_type="taught",
        evidence=raw,
        commit=False,
    )
    return (
        f"Je retiens cette règle sous condition. Quand {event}, si {premise}, {outcome}.",
        True,
    )


def support(db, owner, premise):
    """Return a proof or abstain. A missing premise is never a negative fact."""
    pair = _PAIR.fullmatch(premise)
    if not pair:
        return None
    first, relation, second = pair.groups()
    if relation in spatial_order.INVERSE:
        first = first.removesuffix(" est")
    if relation in {"fait partie des", "appartient aux"}:
        path = memory.membership_path(db, owner, second, first)
        return " → ".join(path) if path else None
    if relation.startswith("vient "):
        from .dialogue_plan import order_answer

        result = order_answer(db, owner, first, second, relation.split()[1])
        if result and result[-1]:
            seq, a, b, _ = result
            return f"{seq.title} ({first} en position {a + 1}, {second} en position {b + 1})"
        return None
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_relations'"
    ).fetchone():
        return None
    try:
        position = spatial_order.relative_position(db, owner, first, second, relation)
    except ValueError:
        return None
    if (
        position["steps"]
        and not position["uncertain"]
        and position["relation"] == relation
    ):
        return f"{premise} ({position['steps']} lien(s) enseigné(s))"
    return None


def resolve(db, owner, event):
    """Resolve conditional and unconditional evidence together. Never persist a deduction."""
    rows = db.execute(
        """SELECT DISTINCT outcome,context FROM causal_observations
        WHERE user_id=? AND event=? AND source_type='taught' AND
        (context='' OR substr(context,1,?)=?) LIMIT 17""",
        (owner, event, len(PREFIX), PREFIX),
    ).fetchall()
    if len(rows) > 16:
        return None, [], True
    evidence = []
    outcomes = set()
    for effect, context in rows:
        if context:
            proof = support(db, owner, context[len(PREFIX) :])
            if not proof:
                continue
            evidence.append(proof)
        outcomes.add(effect)
    return (
        (next(iter(outcomes)) if len(outcomes) == 1 else None),
        evidence,
        len(outcomes) > 1,
    )
