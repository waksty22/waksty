"""Resolve a linguistic act against confirmed, owner-scoped knowledge."""
import re
from learning import ordered_concepts as memory
from learning.conversation_intents import parse, elements


def _position(seq, index):
    if not 0 <= index < len(seq.members):
        return "Je n’ai pas d’autre élément dans cette direction."
    return f"Dans « {seq.title} », position {index+1} — « {seq.members[index]} »."


def respond(db, owner, key, message, teach, recent):
    act = parse(message)
    plain = memory.clean(message).rstrip(".!")
    if not act:
        if "?" in message or len(plain.split())<2:
            return None
        # A bare enumeration is an offer, never a lesson without a title.
        if not elements(plain,bare=True):
            return None
        previous = recent(db,1)
        if previous and previous[0]["reply"].startswith("Je ne connais pas cette liste"):
            return "J’ai entendu plusieurs éléments. Quel est le nom de cette liste ?",False
        return None
    if act.kind in {"reciprocal","explain"}:
        return None
    if act.kind in {"bind","teach","replace"}:
        values = act.values
        if act.kind == "bind":
            rows = recent(db,1)
            if (not rows or rows[0]["channel"] not in {"voice","chat"}
                    or rows[0]["reply"] != "J’ai entendu plusieurs éléments. Quel est le nom de cette liste ?"):
                return "Je n’ai pas de liste à rattacher. Donne le titre et les éléments ensemble.",False
            values = elements(memory.clean(rows[0]["message"]).rstrip(".!"),bare=True)
        if not values:
            return ("Peux-tu préciser chaque élément et les séparer par des virgules ?",False) if act.kind=="bind" else None
        if not teach:
            return "Pour retenir cette liste, active l’apprentissage puis donne son titre et ses éléments.",False
        old = memory.recall(db,owner,act.subject)
        if act.kind=="replace" and old is None:
            return "Je n’ai pas trouvé cette liste à corriger.",False
        try:
            state = memory.learn(db,owner,act.subject,values,key,approved=True,accelerated=True,
                                 previous=old.members if act.kind=="replace" else None)
        except ValueError:
            return "Le titre ou les éléments ne sont pas assez clairs. Rien n’a été modifié.",False
        if state=="conflict":
            return "J’ai un autre ordre. Pour le changer, écris « Corrige » puis le titre et la liste complète.",False
        if state=="unchanged":
            return "J’ai déjà retenu cette liste dans cet ordre.",False
        return f"J’ai retenu « {act.subject} » dans cet ordre — {', '.join(values)}.",True
    if act.kind=="neighbor" and not act.subject:
        matches = [s for s in memory.collections(db,owner) if act.values[0] in s.members]
        if len(matches)!=1:
            return "De quelle liste parles-tu ?",False
        seq = matches[0]
    elif act.kind in {"step","rank_again"}:
        previous=recent(db,1)
        last=previous[0]["reply"] if previous and previous[0]["channel"] in {"voice","chat"} else ""
        focus=re.fullmatch(r"Dans « ([^»]+) », position (\d+) — « ([^»]+) »\.",last)
        if not focus:
            return None
        seq=memory.recall(db,owner,focus[1])
        index=int(focus[2])-1
        if not seq or index>=len(seq.members) or seq.members[index]!=focus[3]:
            return "La liste a changé. De quel élément veux-tu repartir ?",False
        if act.kind=="rank_again":
            return _position(seq,len(seq.members)-1 if act.index==-1 else act.index-1),False
        return _position(seq,index+act.index),False
    else:
        seq=memory.recall(db,owner,act.subject)
    if act.kind=="member":
        path=memory.membership_path(db,owner,act.subject,act.values[0])
        if len(path)>2:
            return "Je le déduis de tes catégories — " + " → ".join(path) + ".",False
    if not seq or seq.state!="usable":
        if act.kind=="list" and act.subject not in {"les mots","les bruits","les sons","les objets"}:
            return "Je ne connais pas cette liste. Quels éléments veux-tu m’apprendre, dans quel ordre ?",False
        return None
    if act.kind=="list":
        return f"Tu m’as appris « {seq.title} » — {', '.join(seq.members)}.",False
    if act.kind in {"member","neighbor"}:
        item=act.values[0]
        if item not in seq.members:
            return f"Je n’ai pas « {item} » dans cette liste.",False
        return _position(seq,seq.members.index(item)+act.index),False
    index=len(seq.members)-1 if act.index==-1 else act.index-1
    if act.kind=="check" and (index>=len(seq.members) or act.values[0]!=seq.members[index]):
        return "Cela ne correspond pas à l’ordre appris. Veux-tu corriger la liste ?",False
    return _position(seq,index),False
