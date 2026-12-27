"""Resolve a linguistic act against confirmed, owner-scoped knowledge."""

import re
from learning import ordered_concepts as memory, dialogue_plan
from learning.conversation_intents import parse, elements, lesson_and_question


def _position(seq, index):
    if not 0 <= index < len(seq.members):
        return "Je n’ai pas d’autre élément dans cette direction."
    return f"Dans « {seq.title} », position {index + 1} — « {seq.members[index]} »."


def respond(db, owner, key, message, teach, recent, *, explicit_sequence=None, navigation=None):
    # No parsing of assistant replies. The cursor and turn commit together,
    # including when the final transcript differs from a speculative preview.
    def remember(kind, title, offset=None, member=None):
        if key:
            db.execute(
                """INSERT INTO recipe_sequence_focus VALUES (?,?,?,?,?)
                   ON CONFLICT(request_id) DO UPDATE SET kind=excluded.kind, title=excluded.title,
                   offset=excluded.offset, member=excluded.member""",
                (key, kind, title, offset, member),
            )

    def last():
        if key:
            current = db.execute(
                "SELECT kind AS focus,title,offset,member FROM recipe_sequence_focus WHERE request_id=?",
                (key,),
            ).fetchone()
            if current and current["focus"] == "position":
                return current
        rows = recent(db, 1)
        if rows and rows[0]["channel"] in {"voice", "chat"}:
            age = rows[0]["age"]
            if age is not None and -1 <= age <= 180:
                return rows[0]
        return None

    def position(seq, index):
        if 0 <= index < len(seq.members):
            remember("position", seq.title, index, seq.members[index])
        return _position(seq, index)

    if navigation:
        seq = memory.recall(db, owner, navigation["title"])
        return position(seq, navigation["positions"][-1]), False

    # Resolve a third party by an explicitly taught name only. An occurrence
    # in a list is never proof of identity, gender, consent or a social role.
    query = memory.clean(message).rstrip(" .?!")
    named = re.fullmatch(
        r"(?:qui est|où as-tu vu le nom de|dans quelle liste figure) ([^\W\d_]+(?:[- ][^\W\d_]+){0,2})",
        query,
    )
    if (
        named
        and "?" in message
        and named[1].split()[0]
        not in {"mon", "ma", "ton", "ta", "le", "la", "ce", "cette"}
    ):
        item = named[1]
        scopes = [seq for seq in memory.collections(db, owner) if item in seq.members]
        if len(scopes) == 1:
            scoped = scopes[0]
            return "Je connais ce nom seulement par ta liste. " + position(
                scoped, scoped.members.index(item)
            ), False
        if scopes:
            return "Ce nom figure dans plusieurs listes. De laquelle parles-tu ?", False
    if query in {"qui est-elle", "qui est-il", "et lui", "et elle"}:
        focus = last()
        if focus and focus["focus"] == "position":
            referenced = memory.recall(db, owner, focus["title"])
            offset = focus["offset"]
            if (
                referenced
                and referenced.state == "usable"
                and 0 <= offset < len(referenced.members)
                and referenced.members[offset] == focus["member"]
            ):
                return "Je peux seulement rappeler ta liste. " + position(
                    referenced, offset
                ), False
        return "De qui parles-tu ? Peux-tu donner le nom ou la liste ?", False

    scope = dialogue_plan.resume_reference(message)
    if scope:
        title, follow = scope
        seq = memory.recall(db, owner, title)
        if not seq or seq.state != "usable":
            return "Je ne retrouve pas cette liste. Peux-tu redonner son titre ?", False
        action = dialogue_plan.focus_intent(follow)
        if isinstance(action, int):
            return position(
                seq, len(seq.members) - 1 if action == -1 else action - 1
            ), False
        # Explicit topic resumption can cross an interruption, never a revision
        # or an unconfirmed turn. No parsing of assistant statements.
        for row in recent(db, 10):
            if row["age"] is None or not -1 <= row["age"] <= 180:
                break
            if (
                row["channel"] not in {"voice", "chat"}
                or row["focus"] != "position"
                or memory.topic_key(row["title"]) != memory.topic_key(title)
            ):
                continue
            index = row["offset"]
            if not 0 <= index < len(seq.members) or seq.members[index] != row["member"]:
                break
            if action == "repeat":
                return position(seq, index), False
            if action == "other" and len(seq.members) == 2:
                return position(seq, 1 - index), False
            if follow in {"et avant", "et après", "et ensuite"}:
                return position(seq, index + (-1 if follow == "et avant" else 1)), False
            break
        return "De quel élément de cette liste veux-tu repartir ?", False

    combined = lesson_and_question(message)
    act, query = combined or (parse(message), None)
    plain = memory.clean(message).rstrip(" .!?")
    from learning.sequence_questions import relative_step
    from learning.conversation_intents import Act
    step = relative_step(plain)
    if step:
        act = Act("step",index=step)
    operation = act.index if act and act.kind == 'rank_again' else dialogue_plan.focus_intent(plain)
    pronoun = (
        act
        and act.kind in {"member", "neighbor"}
        and act.values[0]
        in {
            "il",
            "elle",
            "ça",
            "celui-ci",
            "celle-ci",
            "celui-là",
            "celle-là",
            "ceci",
            "cela",
        }
    )
    if operation or pronoun:
        if isinstance(operation, int) and explicit_sequence is not None:
            index = (
                len(explicit_sequence.members) - 1 if operation == -1 else operation - 1
            )
            return position(explicit_sequence, index), False
        focus = last()
        if (
            isinstance(operation, int)
            and focus
            and not focus["focus"]
            and "request_id" in focus.keys()
        ):
            lesson = parse(focus["message"])
            if lesson and lesson.kind in {"teach", "replace", "list"}:
                seq = memory.recall(db, owner, lesson.subject)
                if (
                    seq
                    and seq.state == "usable"
                    and (lesson.kind == "list" or seq.members == tuple(lesson.values))
                ):
                    index = len(seq.members) - 1 if operation == -1 else operation - 1
                    return position(seq, index), False
        if focus and focus["focus"] == "position":
            seq = memory.recall(db, owner, focus["title"])
            offset = focus["offset"]
            if (
                not seq
                or seq.state != "usable"
                or not 0 <= offset < len(seq.members)
                or seq.members[offset] != focus["member"]
            ):
                return "La liste a changé. De quel élément veux-tu repartir ?", False
            if pronoun:
                from dataclasses import replace

                act = replace(act, values=(seq.members[offset],))
            elif operation == "other":
                if len(seq.members) != 2:
                    return "Plusieurs éléments sont possibles. Lequel veux-tu ?", False
                return position(seq, 1 - offset), False
            elif isinstance(operation, int):
                return position(
                    seq, len(seq.members) - 1 if operation == -1 else operation - 1
                ), False
            else:
                result = position(seq, offset)
                if operation == "source":
                    return (
                        "D’après l’ordre que tu as donné, sans vérification extérieure. "
                        + result,
                        False,
                    )
                if operation == "date":
                    stamp = db.execute(
                        """SELECT recorded_at FROM concept_sequences WHERE user_id=? AND topic=?
                                         ORDER BY id DESC LIMIT 1""",
                        (owner, memory.topic_key(seq.title)),
                    ).fetchone()
                    return (
                        f"Cette version de la liste a été enregistrée le {stamp[0]} UTC. "
                        + result,
                        False,
                    )
                return result, False
        elif pronoun or operation in ("other", "source", "date"):
            return "À quel sujet de notre conversation fais-tu référence ?", False
    if not act:
        if "?" in message or len(plain.split()) < 2:
            return None
        # A bare enumeration is an offer, never a lesson without a title.
        if not elements(plain, bare=True):
            return None
        previous = last()
        if previous and previous["focus"] == "invite":
            remember("pending", previous["title"])
            return (
                "J’ai entendu plusieurs éléments. Quel est le nom de cette liste ?",
                False,
            )
        return None
    if act.kind == "reciprocal":
        return None
    if act.kind in {"bind", "teach", "replace"}:
        values = act.values
        if act.kind == "bind":
            pending = last()
            if not pending or pending["focus"] != "pending":
                return (
                    "Je n’ai pas de liste à rattacher. Donne le titre et les éléments ensemble.",
                    False,
                )
            values = elements(memory.clean(pending["message"]).rstrip(".!"), bare=True)
        if not values:
            return (
                (
                    "Peux-tu préciser chaque élément et les séparer par des virgules ?",
                    False,
                )
                if act.kind == "bind"
                else None
            )
        if not teach:
            return (
                "Pour retenir cette liste, active l’apprentissage puis donne son titre et ses éléments.",
                False,
            )
        old = memory.recall(db, owner, act.subject)
        if act.kind == "replace" and old is None:
            return "Je n’ai pas trouvé cette liste à corriger.", False
        try:
            state = memory.learn(
                db,
                owner,
                act.subject,
                values,
                key,
                approved=True,
                accelerated=True,
                previous=old.members if act.kind == "replace" else None,
            )
        except ValueError:
            return (
                "Le titre ou les éléments ne sont pas assez clairs. Rien n’a été modifié.",
                False,
            )
        if state == "conflict":
            return (
                "J’ai un autre ordre. Pour le changer, écris « Corrige » puis le titre et la liste complète.",
                False,
            )
        if query and query.kind == "rank":
            seq = memory.recall(db, owner, query.subject)
            answer = position(
                seq, len(seq.members) - 1 if query.index == -1 else query.index - 1
            )
            return (
                "Cette liste était déjà connue. "
                if state == "unchanged"
                else "J’ai retenu cet ordre. "
            ) + answer, state != "unchanged"
        if state == "unchanged":
            return "J’ai déjà retenu cette liste dans cet ordre.", False
        return (
            f"J’ai retenu « {act.subject} » dans cet ordre — {', '.join(values)}.",
            True,
        )
    if act.kind == "neighbor" and not act.subject:
        matches = [
            s for s in memory.collections(db, owner) if act.values[0] in s.members
        ]
        if len(matches) != 1:
            return "De quelle liste parles-tu ?", False
        seq = matches[0]
    elif act.kind in {"step", "rank_again", "explain"}:
        focus = last()
        if not focus or focus["focus"] != "position":
            if act.kind == "explain":
                return "À quel sujet de notre conversation fais-tu référence ?", False
            return None
        seq = memory.recall(db, owner, focus["title"])
        index = focus["offset"]
        if (
            not seq
            or seq.state != "usable"
            or not 0 <= index < len(seq.members)
            or seq.members[index] != focus["member"]
        ):
            return "La liste a changé. De quel élément veux-tu repartir ?", False
        if act.kind == "explain":
            return "D’après l’ordre que tu as donné. " + position(seq, index), False
        if act.kind == "rank_again":
            return position(
                seq, len(seq.members) - 1 if act.index == -1 else act.index - 1
            ), False
        return position(seq, index + act.index), False
    else:
        seq = memory.recall(db, owner, act.subject)
    if act.kind == "member":
        path = memory.membership_path(db, owner, act.subject, act.values[0])
        if len(path) > 2:
            return "Je le déduis de tes catégories — " + " → ".join(path) + ".", False
    if not seq or seq.state != "usable":
        if act.kind == "list" and act.subject not in {
            "les mots",
            "les bruits",
            "les sons",
            "les objets",
        }:
            remember("invite", act.subject)
            return (
                "Je ne connais pas cette liste. Quels éléments veux-tu m’apprendre, dans quel ordre ?",
                False,
            )
        return None
    if act.kind == "list":
        return f"Tu m’as appris « {seq.title} » — {', '.join(seq.members)}.", False
    if act.kind in {"member", "neighbor"}:
        item = act.values[0]
        if item not in seq.members:
            return f"Je n’ai pas « {item} » dans cette liste.", False
        return position(seq, seq.members.index(item) + act.index), False
    index = len(seq.members) - 1 if act.index == -1 else act.index - 1
    if act.kind == "check" and (
        index >= len(seq.members) or act.values[0] != seq.members[index]
    ):
        return (
            "Cela ne correspond pas à l’ordre appris. Veux-tu corriger la liste ?",
            False,
        )
    return position(seq, index), False
