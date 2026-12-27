"""One private workspace per recipe owner. No production bootstrap or network."""

from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager

from accelerated_timing import connection_factory, timed_stage
import accelerated_associations as associations
from accelerated_object_dialogue import CURRENT_OBJECT, PREVIOUS_OBJECT, REFERENCE, object_turn
from accelerated_tones import recall_names, event_link
from learning.object_learning import init_object_learning_tables

from accelerated_teaching_memory import initialize_teaching_memory, learn_once, recall_taught, recent_taught
from accelerated_visual_recipe import (
    visual_inventory, visual_references, UnusableSilhouette, recall_visual, recall_views, separated_views, perceive, distinct_views, spoken_object_label, teach_visual_in_transaction,
)
from accelerated_confirmed_teaching import teach_in_transaction
from accelerated_recipe_environment import build_environment

from cognition import affect, development
from learning import causal_learning, ordered_concepts, conversation_intents, dialogue_plan
import accelerated_sequences
from learning.visual_perception import matching_regions
from cognition.shared_brain import get_shared_episodes
from learning.language import (
    correct_word_definition,
    init_language_tables,
    normalize_word,
    utc_now,
)
from learning.sensory import init_sensory_tables, record_observation
from memory.autobiographical import (
    init_autobiographical_tables,
    sync_autobiographical_events,
)
from world.world_model import init_world_tables

OWNER = "creator"


class Conflict(ValueError):
    pass


@contextmanager
def database(workspace):
    path = build_environment(workspace, {})["CHAPPIE_SQLITE_PATH"]
    with closing(sqlite3.connect(path, timeout=4, factory=connection_factory())) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        # No global cache. Observe the actual workspace once on each connection.
        schema = {row[0] for row in db.execute(
            """SELECT name FROM sqlite_master WHERE type IN ('table','index')
               AND name IN ('recipe_turns','object_property_history','recipe_first',
               'recipe_last','recipe_visual_receipts','recipe_conversational_names',
               'recipe_sequence_focus','concept_sequences','memories_v19','affective_history','preference_evidence','causal_experiments','recipe_associations')"""
        )}
        if "recipe_turns" not in schema:
            init_language_tables(db)
            init_sensory_tables(db)
            init_world_tables(db)
            db.execute("""CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, role TEXT NOT NULL,
                content TEXT NOT NULL, created_at TEXT NOT NULL)""")
            init_autobiographical_tables(db)
            db.execute("""CREATE TABLE IF NOT EXISTS recipe_turns (
                request_id TEXT PRIMARY KEY, digest TEXT NOT NULL, channel TEXT NOT NULL,
                first_id INTEGER NOT NULL REFERENCES conversations(id),
                last_id INTEGER NOT NULL REFERENCES conversations(id),
                learned INTEGER NOT NULL)""")
            db.commit()
        if "object_property_history" not in schema:
            init_object_learning_tables(db)
        # Upgrade local workspaces from #639 without touching their lessons.
        if not {"recipe_first", "recipe_last"} <= schema:
            with db:
                db.execute(
                    "CREATE INDEX IF NOT EXISTS recipe_first ON recipe_turns(first_id)"
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS recipe_last ON recipe_turns(last_id)"
                )
        if "recipe_visual_receipts" not in schema:
            db.execute("""CREATE TABLE IF NOT EXISTS recipe_visual_receipts (
                request_id TEXT PRIMARY KEY REFERENCES recipe_turns(request_id) ON DELETE CASCADE,
                diagnostic TEXT NOT NULL)""")
        if "recipe_conversational_names" not in schema:
            db.execute("""CREATE TABLE IF NOT EXISTS recipe_conversational_names (
                role TEXT PRIMARY KEY CHECK(role IN ('assistant','user')),
                name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 48),
                source_key TEXT NOT NULL REFERENCES recipe_turns(request_id)
                    DEFERRABLE INITIALLY DEFERRED)""")
        if "recipe_sequence_focus" not in schema:
            db.execute("""CREATE TABLE IF NOT EXISTS recipe_sequence_focus (
                request_id TEXT PRIMARY KEY REFERENCES recipe_turns(request_id)
                    ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED,
                kind TEXT NOT NULL CHECK(kind IN ('invite','pending','position')),
                title TEXT NOT NULL, offset INTEGER, member TEXT)""")
        if "concept_sequences" not in schema:
            ordered_concepts.init(db)
        if "memories_v19" not in schema:
            initialize_teaching_memory(db)
        if not {"affective_history", "preference_evidence"}.issubset(schema):
            development.init_development_tables(db)
        if "causal_experiments" not in schema:
            causal_learning.init_causal_learning_tables(db)
        with db:
            if "recipe_associations" not in schema:
                associations.init_associations(db)
            yield db


def _history(db, before=None, limit=40):
    rows = db.execute(
        """SELECT c.id,c.role,c.content,c.created_at,t.channel
         FROM conversations c CROSS JOIN recipe_turns t ON (t.first_id=c.id OR t.last_id=c.id)
         WHERE c.user_id=? AND c.id<=? ORDER BY c.id DESC LIMIT ?""",
        (OWNER, before - 1 if before is not None else 2**63 - 1, limit),
    ).fetchall()
    return [dict(row) for row in reversed(rows)]


def history(workspace, before=None):
    with database(workspace) as db:
        return _history(db, before)


def _reverse_question(message):
    match = re.fullmatch(
        r"(?:quel mot (?:désigne|signifie|veut dire)|comment (?:appelles-tu|s'appelle|appelle-t-on))\s+(.+)",
        message.casefold().replace("’", "'").strip(" ?!."),
    )
    return match[1].strip() if match else None


def _context(db, query):
    episodes = get_shared_episodes(db, OWNER, limit=12, query=query[:200])
    definitions, visual = _known_items(db,query)
    # Compare against confirmed meanings only, even beyond the recent word window.
    meaning = _reverse_question(query)
    matches = []
    if meaning:
        matches = [
            r[0]
            for r in db.execute(
                "SELECT word, meaning FROM personal_vocabulary WHERE user_id=? AND state='usable' ORDER BY word",
                (OWNER,),
            )
            if r[1].casefold().replace("’", "'").strip(" .") == meaning
        ][:8]
    return {
        "matching_words": matches,
        "taught_facts": recent_taught(db),
        "personal_definitions": [dict(row) for row in definitions],
        "personal_visual_labels": [row[0] for row in visual],
        "recent": _history(db, limit=12),
        "episodes": episodes,
    }


def _known_items(db, query):
    # Include exact matches even when the owner has taught hundreds of words.
    tokens = list(dict.fromkeys(re.findall(r"[\w-]+", query.casefold())))[:64]
    placeholders = ",".join("?" for _ in tokens) or "NULL"
    definitions = db.execute(
        f"""SELECT word,meaning,updated_at,evidence
        FROM personal_vocabulary WHERE user_id=? AND state='usable' AND meaning<>''
        ORDER BY word IN ({placeholders}) DESC, updated_at DESC,id DESC LIMIT 48""",
        (OWNER, *tokens),
    ).fetchall()
    visual = db.execute(
        f"""SELECT DISTINCT v.word FROM personal_vocabulary v
        JOIN word_visual_associations a ON a.user_id=v.user_id AND a.word=v.word
        JOIN sensory_observations o ON o.observation_id=a.observation_id AND o.user_id=a.user_id
        JOIN world_entities e ON e.id='object:' || v.word AND e.user_id=v.user_id
        WHERE v.user_id=? AND v.state IN ('recognized','understood','usable')
        AND e.entity_type='object' AND o.modality='vision'
        AND o.source='recipe_supervised_visual_annotation' AND length(trim(a.evidence))>0
        ORDER BY v.word IN ({placeholders}) DESC,v.updated_at DESC LIMIT 48""",
        (OWNER, *tokens),
    )
    return definitions, visual


def knowledge(workspace, query):
    """One read snapshot for the UI, without touching unrelated episodes."""
    with database(workspace) as db:
        db.execute("BEGIN")
        definitions, visual = _known_items(db, query)
        preferences = db.execute("""
            SELECT domain, preference FROM preference_evidence WHERE id IN (
                SELECT MAX(id) FROM preference_evidence WHERE user_id=?
                AND domain LIKE 'interlocuteur/%' AND basis='explicit_statement'
                GROUP BY domain
            ) ORDER BY id DESC LIMIT 100""", (OWNER,)).fetchall()
        return {"definitions":[dict(row) for row in definitions],
                "sequences":[{"title":s.title,"members":s.members}
                             for s in ordered_concepts.collections(db, OWNER)
                             if query.casefold() in " ".join((s.title,*s.members))],
                "preferences":[{"topic":r[0].split("/",1)[1],"value":r[1]} for r in preferences
                               if query.casefold() in " ".join(r).casefold()],
                "objects":[row[0] for row in visual], "views":visual_references(db,query)}


def context(workspace, query=""):
    with database(workspace) as db:
        db.execute("BEGIN")
        return _context(db, query)


def provider_context(ctx):
    """Send only the bounded, explicitly disclosed subset. Never include identity data."""
    # Do not replay preference disclosures or corrections to the provider.
    # Keep both halves of each ordinary turn together.
    rows = ctx["recent"][-8:]
    private = re.compile(r"\b(?:préfér\w*|préfère\w*|favori\w*)\b", re.I)
    recent = []
    for i, row in enumerate(rows[:-1]):
        answer = rows[i+1]
        if (row["role"] == "user" and answer["role"] == "assistant"
                and not private.search(row["content"]) and not private.search(answer["content"])):
            recent.extend((row, answer))
    return {
        "taught_facts": [fact[:250] for fact in ctx.get("taught_facts", [])[:6]],
        "personal_definitions": [
            {"word": d["word"], "meaning": d["meaning"][:500]}
            for d in ctx["personal_definitions"][:12]
        ],
        "personal_visual_labels": ctx["personal_visual_labels"][:12],
        "recent": [
            {"role": r["role"], "content": r["content"][:500]}
            for r in recent
        ],
    }



_NAME_ATOM = r"[^\W\d_]+(?:[-'][^\W\d_]+)*"
_DISPLAY_NAME = rf"{_NAME_ATOM}(?: {_NAME_ATOM})?"
_NAME_CLAIMS = (
    ("user", r"(?:je m'appelle|mon prénom est|tu peux m'appeler|mon nom est|mon prénom,? c'est|appelle-moi)"),
    ("assistant", r"(?:tu t'appelles?|ton prénom est|ton nom est|ton (?:surnom|prénom),? c'est|ton (?:nouveau )?surnom est|je t'appellerai|je (?:vais |veux )?t'appeler|je décide de t'appeler)"),
)
_NAME_EXCLUSIONS = {"pas", "plus", "personne", "rien", "comme", "ça", "ceci", "prêt", "prête"}
_NAME_CONFIRM = {"oui", "je confirme", "oui je confirme", "oui, je confirme", "oui c'est ça", "oui, c'est ça"}


def _identity_text(message):
    return " ".join(message.strip().replace("’", "'").casefold().rstrip(" ?!.").split())


_ASK_SPEAKER_NAME = "Je ne connais pas encore ton prénom. Comment t’appelles-tu ?"
_NOT_A_NAME = _NAME_EXCLUSIONS | {
    "oui", "non", "bonjour", "salut", "merci", "coucou", "aucun", "annule", "inconnu", "ok",
}


def _bare_name_after_question(message, previous):
    if not previous or previous["channel"] not in {"chat", "voice"} or previous["reply"] != _ASK_SPEAKER_NAME:
        return None
    name = message.strip().replace("’", "'")
    if len(name) <= 48 and re.fullmatch(_NAME_ATOM, name) and name.casefold() not in _NOT_A_NAME:
        return "user", name[0].upper() + name[1:]
    return None


def _name_claim(message):
    message = message.strip().replace("’", "'")
    if re.search(r"[?…]|\.\.", message):
        return None
    phrase = re.sub(
        r"^(?:(?:bonjour|salut|bonsoir|coucou)(?:[\s,]+chappie\b)?[\s,!.]+|"
        r"je te le di(?:s|t)[\s,.!]+)",
        "", message, count=1, flags=re.IGNORECASE,
    )
    reminder = re.match(
        rf"^({_NAME_ATOM})\s+je viens de te le dire\s*[.,!:]\s*",
        phrase, flags=re.IGNORECASE,
    )
    if reminder:
        phrase = phrase[reminder.end():]
    phrase = re.sub(
        r"^(?:garde en m[ée]moire|retiens|souviens-toi)\s+que\s+",
        "", phrase.rstrip(" .!"), count=1, flags=re.IGNORECASE,
    )
    phrase = phrase.rstrip(" .!")
    # A self-introduction proposes a display name only. The reported relationship
    # is not stored here and cannot grant ownership or any permission.
    intro = re.fullmatch(
        rf"je suis\s+({_NAME_ATOM})(?:[\s,]+(ton cr[ée]ateur|ta cr[ée]atrice))?",
        phrase, flags=re.IGNORECASE,
    )
    if intro and not reminder:
        name, relationship = intro.groups()
        if (relationship or name[0].isupper()) and len(name) <= 48 and name.casefold() not in _NOT_A_NAME:
            return "user", name[0].upper() + name[1:]
    inverted = re.fullmatch(
        rf"({_NAME_ATOM})\s*,?\s+c'est\s+mon\s+(?:pr[ée]nom|nom)",
        phrase, flags=re.IGNORECASE,
    )
    if inverted and not reminder:
        name = inverted[1]
        if len(name) <= 48 and name.casefold() not in _NOT_A_NAME:
            return "user", name[0].upper() + name[1:]
    for role, prefix in _NAME_CLAIMS + (("assistant", r"tu es"),):
        match = re.fullmatch(rf"{prefix}\s+({_DISPLAY_NAME})", phrase, flags=re.IGNORECASE)
        if not match:
            continue
        name = match[1]
        if " " in name and (prefix == r"tu es" or not all(
                part[0].isupper() and part.casefold() not in _NOT_A_NAME | {"et","ou","mais","si","peut-être","le","la","un","une"}
                for part in name.split())):
            return None
        if len(name) > 48 or name.casefold() in _NOT_A_NAME:
            return None
        if reminder and (role != "user" or name.casefold() != reminder[1].casefold()):
            return None
        # « Tu es drôle » is not a naming command; a capitalized candidate
        # still needs a separate confirmation before it becomes an acquired fact.
        if prefix == r"tu es" and not name[0].isupper():
            return None
        return role, name[0].upper() + name[1:]
    return None


def _name_prompt(role, name):
    owner = "ton prénom" if role == "user" else "mon surnom"
    return f"Tu veux que je retienne « {name} » comme {owner} ? Réponds « je confirme » ou « non »."


def _recent_identity_turns(db, limit):
    return db.execute(
        """SELECT a.content AS message,b.content AS reply,t.channel,t.request_id,
                  f.kind AS focus,f.title,f.offset,f.member,
                  (julianday('now')-julianday(a.created_at))*86400 AS age
           FROM recipe_turns t JOIN conversations a ON a.id=t.first_id
           JOIN conversations b ON b.id=t.last_id
           LEFT JOIN recipe_sequence_focus f ON f.request_id=t.request_id
           WHERE a.user_id=? ORDER BY t.last_id DESC LIMIT ?""",
        (OWNER, limit),
    ).fetchall()


def _previous_name_offer(db, limit=1):
    rows = _recent_identity_turns(db, limit)
    if not rows or rows[0]["channel"] not in {"chat", "voice"}:
        return None
    last = rows[0]
    split = conversation_intents.split_name_turn(last["message"])
    claim = _name_claim(split or last["message"])
    if split and claim and claim[0]=="user" and last["reply"] == _own_name(db)+" "+_name_prompt(*claim):
        return claim
    if claim is None:
        # Only accept a single parsed naming act, not arbitrary quoted text
        # echoed in the answer. Reject multiple simultaneous pending changes.
        parts = dialogue_plan.plan(last["message"])
        if len(parts) > 1:
            offers = [_name_claim(conversation_intents.split_name_turn(p.surface) or p.surface) for p in parts]
            prompts = [proposal for proposal in offers if proposal and _name_prompt(*proposal) in last["reply"]]
            if len(prompts) == 1 and last["reply"].count("Réponds « je confirme »") == 1:
                return prompts[0]
            return None
    if claim is None and len(rows) == 2 and rows[1]["channel"] in {"chat", "voice"}:
        claim = _bare_name_after_question(last["message"], rows[1])
        if claim is None and _identity_text(last["message"]) in (
            "j'ai décidé de t'appeler comme ça", "j'ai décidé de t'appeler comme sa",
            "j'ai décidé de t'appeller comme ça", "j'ai décidé de t'appeller comme sa"
        ):
            candidate = _name_claim(rows[1]["message"])
            if candidate and candidate[0] == "assistant" and rows[1]["reply"] == _name_prompt(*candidate):
                claim = candidate
    return claim if claim and last["reply"] == _name_prompt(*claim) else None


def _remember_name(db, key, role, name):
    db.execute(
        """INSERT INTO recipe_conversational_names(role,name,source_key) VALUES (?,?,?)
           ON CONFLICT(role) DO UPDATE SET name=excluded.name,source_key=excluded.source_key""",
        (role, name, key),
    )
    if role == "user":
        return f"J’ai retenu que ton prénom est « {name} ».", True
    return f"J’ai retenu « {name} » comme surnom.", True


def _immediate_lesson(db, key, message):
    """Prior session consent permits first, unambiguous declarations only."""
    plain = message.replace("’", "'").strip().rstrip("!.").strip()
    if re.search(r"[?…]|\.\.", message) or re.search(r"\b(?:peut-être|pas|jamais|plus|ou|si|non)\b", plain, re.I):
        return None
    claim = _name_claim(message)
    intro = re.sub(r"^(?:bonjour|salut|bonsoir|coucou)(?:[\s,]+chappie\b)?[\s,!.]+", "", plain, flags=re.I)
    if claim and any(role == claim[0] and re.fullmatch(rf"{prefix}\s+{_DISPLAY_NAME}", intro, re.I)
                     for role, prefix in _NAME_CLAIMS):
        role, name = claim
        current = db.execute("SELECT name FROM recipe_conversational_names WHERE role=?", (role,)).fetchone()
        if not current:
            return _remember_name(db, key, role, name)
        if current[0].casefold() == name.casefold():
            return f"J’ai déjà retenu « {current[0]} ».", False
        return _name_prompt(role, name), False
    offer = _lesson_offer(message)
    if not offer:
        return None
    word, meaning = offer
    if word in {"que", "qui", "quoi", "ça", "ceci", "il", "elle", "on", "cela"} or re.search(r"[.!;\n]", meaning):
        return None
    current = db.execute("SELECT meaning FROM personal_vocabulary WHERE user_id=? AND word=?",
                         (OWNER, word)).fetchone()
    if current and current[0]:
        if current[0].casefold() == meaning.casefold():
            return f"J’ai déjà appris le mot « {word} ».", False
        return "Je connais une autre définition. Ouvre Mémoire pour confirmer la correction.", False
    db.execute("SAVEPOINT first_lesson")
    try:
        teach_in_transaction(db, message, word, meaning)
    except ValueError:
        db.execute("ROLLBACK TO first_lesson")
        return "Je ne suis pas sûr de la définition. Peux-tu la préciser ?", False
    finally:
        db.execute("RELEASE first_lesson")
    return f"J’ai retenu que « {word} » désigne {meaning}.", True


def _event_dialogue(db, message, teach):
    """Distinguish a reported outcome from a prediction or a proposed experiment."""
    if len(message)>500:
        return None
    from learning import grounded_conditions
    conditional = grounded_conditions.lesson(db, OWNER, message, approved=teach)
    if conditional:
        return conditional
    text=_identity_text(message)
    phrase=r"[\w'-]+(?: [\w'-]+){1,16}"
    ask=re.fullmatch(rf"(?:que se passe-t-il|qu'est-ce qui (?:arrive|se passe)) (?:quand|lorsque) ({phrase})",text)
    lesson=re.fullmatch(rf"(?:quand|lorsque) ({phrase}), (?:alors )?({phrase})",text)
    if not ask and not (teach and lesson and not re.search(
        r"[?…]|\.\.|\b(?:parfois|peut-être|probablement|pourrait|si|ou|suppose|crois|semble)\b",text
    ) and "?" not in message and "..." not in message and "…" not in message):
        return None
    event=(ask or lesson)[1]
    outcomes={r[0] for r in db.execute(
        """SELECT DISTINCT outcome FROM causal_observations
           WHERE user_id=? AND event=? AND source_type='taught' AND context='' LIMIT 2""",
        (OWNER,event))}
    if ask:
        effect, premises, conflict = grounded_conditions.resolve(db, OWNER, event)
        if conflict:
            return "Plusieurs effets sont possibles dans ces conditions. Peux-tu préciser ?",False
        if effect and premises:
            return f"D’après la règle enseignée et {' / '.join(premises)}, je déduis que {effect}.",False
        if len(outcomes)==1:
            return f"Selon ton enseignement, quand {event}, {next(iter(outcomes))}.",False
        if outcomes:
            return "Plusieurs effets ont été signalés. Dans quelles conditions ?",False
        return "Je ne connais pas encore le résultat. Que se passe-t-il dans ce cas ?",False
    if outcomes:
        if outcomes=={lesson[2]}:
            return "J’ai déjà retenu cette observation.",False
        return "J’ai une autre observation pour cette action. Peux-tu préciser les conditions ?",False
    causal_learning.record_observation(db,OWNER,event,lesson[2],source_type="taught",
                                       evidence=message,commit=False)
    return f"J’ai retenu ton observation. Quand {event}, {lesson[2]}.",True


def _confirmed_label(message):
    # Only called with a committed visual receipt. Never use an unrelated
    # name in the surrounding conversation as the object's label.
    labels = [spoken_object_label(part.surface) for part in dialogue_plan.plan(message)]
    known = [label for label in labels if label]
    return known[0] if len(known) == 1 else None


def _recent_object(db, reference, visual_reference, *, read_only=False):
    """Stop at a topic change. Only naming receipts and their committed properties count."""
    previous = bool(re.fullmatch(PREVIOUS_OBJECT, reference, re.I))
    pending = []
    current = None
    for row in db.execute("""
        SELECT c.content, v.diagnostic, t.learned, c.user_id,
               (julianday('now')-julianday(c.created_at))*86400 AS age
        FROM recipe_turns t JOIN conversations c ON c.id=t.first_id
        LEFT JOIN recipe_visual_receipts v ON v.request_id=t.request_id
        ORDER BY t.last_id DESC LIMIT 6
    """):
        if (row["user_id"] != OWNER or not row["learned"] or row["age"] is None
                or not -1 <= row["age"] <= 120):
            break
        text = row["content"]
        if not json.loads(row["diagnostic"] or "{}").get("views_learned"):
            if (not visual_reference and not read_only) or current or not re.search(rf"\b{CURRENT_OBJECT}\b", text, re.I):
                break
            pending.append(text)
            continue
        label = _confirmed_label(re.sub(r"^ce que tu vois[\s,:]+", "", text, flags=re.I))
        if not label:
            break
        if current:
            return label if label != current else None
        if any(not db.execute("""
            SELECT 1 FROM object_properties WHERE user_id=? AND object_id=?
            AND source_type IN ('taught','confirmed') AND evidence=?
        """, (OWNER, "object:" + label, claim)).fetchone() for claim in pending):
            break
        if not previous:
            return label
        current = label
    return None


def _preference_turn(db, key, message, teach):
    """Use the shared preference ledger. Never infer a preference from a mention."""
    if len(message) > 400:
        return None
    text = _identity_text(message)
    word = r"[^\W\d_]+(?:[-'][^\W\d_]+)*"
    domain = rf"({word}(?: {word}){{0,2}}?) (?:préférée?|favorite|favori)"
    value = rf"({word}(?: {word}){{0,4}}?)"
    ask = re.fullmatch(
        rf"(?:(?:quelle? est|rappelle-moi|tu connais) (?:mon|ma) {domain}|"
        rf"(?:quelle?|quelle? sorte de) ({word}) (?:est-ce que je préfère|je préfère|est ma préférée))",
        text,
    )
    lesson = re.fullmatch(
        rf"(?:mon|ma) {domain}(?: est|,? c'est) {value}(?: au lieu de {value})?", text
    )
    if not ask and not lesson:
        return None
    name = (ask[1] or ask[2]) if ask else lesson[1]
    subject = "interlocuteur/" + name
    if len(subject) > 100:
        return None
    row = db.execute(
        """SELECT preference FROM preference_evidence
           WHERE user_id=? AND domain=? AND basis='explicit_statement'
           ORDER BY id DESC LIMIT 1""", (OWNER, subject)
    ).fetchone()
    if ask:
        return (f"Pour « {name} », tu m’as dit préférer « {row[0]} »." if row else
                f"Je ne connais pas encore ta préférence pour « {name} »."), False
    new, old = lesson[2], lesson[3]
    if (not teach or "?" in message or incomplete_utterance(message) or
            re.search(r"\b(?:pas|ou|et|si|peut-être|probablement|parfois|non|jamais|sans|plus)\b", new)
            or re.search(r"\b(?:au lieu|au lieu de|est|c'est|mais|un|une|le|la|de|du|des|pour|à|que)$", new)):
        return "Je n’ai rien changé. Indique une préférence précise et confirme le mode d’apprentissage.", False
    if row and row[0] == new:
        return f"J’ai déjà retenu « {new} ».", False
    if (old is not None and (not row or old != row[0])) or (row and not old):
        return "Pour corriger, précise la nouvelle préférence au lieu de la précédente.", False
    development.record_preference(db, OWNER, subject, new, f"Déclaration explicite, tour {key}")
    return f"J’ai retenu ta préférence pour « {name} » — « {new} ».", True


def _own_name(db):
    row = db.execute("SELECT name FROM recipe_conversational_names WHERE role='assistant'").fetchone()
    return (f"Tu m’as donné le surnom « {row[0]} »." if row else
            "Mon nom de départ est Chappie. Tu ne m’as pas encore donné de surnom.")


def _past_presentation(db, text):
    # Recall active supervised references, regardless of lesson channel. Never
    # infer an object in the current scene from a conversation receipt.
    query = re.fullmatch(
        r"(?:(?:tu te souviens de |te souviens-tu de |rappelle-moi |tu te rappelles )?ce que je t'ai montré"
        r"|quels objets (?:t'ai-je montrés?|je t'ai montrés?)|qu'est-ce que je t'ai montré)"
        r"(?: (hier|aujourd'hui|avant-hier))?", text)
    count = re.fullmatch(
        r"combien de (?:vues|perspectives) (?:de |du |d')(.+?) (?:as-tu (?:retenues|gardées|mémorisées)|te reste-t-il)",text)
    if not (query or count):
        return None
    if count:
        label = count[1].removeprefix("la ").removeprefix("l'").replace(" ", "-")
        rows = visual_inventory(db, label=label)
        if not rows:
            return "Je ne retrouve pas de vue active sous ce nom.",False
        n = rows[0][1]
        return f"Pour « {label} », je conserve {n} " + ("vue." if n == 1 else "vues."),False
    when = query[1]
    day = {"hier":"-1 day","aujourd'hui":"0 days","avant-hier":"-2 days"}.get(when)
    rows = visual_inventory(db, day=day)
    scope = f" pour {when} (UTC)" if when else ""
    if not rows:
        return f"Je ne retrouve pas de leçon visuelle active{scope}.",False
    names = ", ".join(row[0] for row in rows[:20])
    suffix = " (20 noms les plus récents)" if len(rows)>20 else ""
    return f"Dans les leçons visuelles{scope}, tu as nommé {names}{suffix}.",False


def _recent_source(db, text):
    """Resolve follow-ups to typed, committed evidence, not generated prose."""
    operation=dialogue_plan.focus_intent(text)
    if operation not in {"source","date"} and text not in {"lequel","laquelle"}:
        return None
    for row in _recent_identity_turns(db,4):
        if row["age"] is None or not -1<=row["age"]<=180 or row["channel"] not in {"voice","chat"}:
            break
        if row["focus"]:
            break
        utterance=dialogue_plan.question_form(row["message"])
        question=_identity_text(utterance)
        if dialogue_plan.focus_intent(question) in {"source","date"} or question in {"lequel","laquelle"}:
            continue
        if len(dialogue_plan.plan(utterance))!=1:
            break
        rule=re.fullmatch(r"(?:que se passe-t-il(?: ensuite)?|quelles sont les conséquences|qu'est-ce qui arrive) (?:quand|lorsque) (.+)",question)
        if rule:
            proofs = []
            chain, uncertain = dialogue_plan.trace_cause(db, OWNER, rule[1], proofs=proofs)
            if uncertain or len(chain) < 2:
                break
            if operation == "date":
                from learning.grounded_conditions import PREFIX, support
                rows = db.execute("""SELECT context, MIN(created_at) FROM causal_observations
                    WHERE user_id=? AND event=? AND outcome=? AND source_type='taught'
                    GROUP BY context""", (OWNER, chain[0], chain[1]))
                stamps = [stamp for condition, stamp in rows if not condition or (
                    condition.startswith(PREFIX) and support(db, OWNER, condition[len(PREFIX):]))]
                if not stamps:
                    break
                return f"La première règle a été enregistrée le {min(stamps)}. Je ne connais pas la date de l’événement.", False
            premises = " Conditions vérifiées dans " + " / ".join(proofs) + "." if proofs else ""
            return "C’est une déduction conditionnelle à partir de tes règles, sans observation directe. "+" → ".join(chain)+"."+premises,False
        claim=_name_claim(utterance)
        if claim:
            role=claim[0]
        elif question in {"comment je m'appelle","quel est mon prénom","quel est mon nom","et moi","qui suis-je"}:
            role="user"
        elif question in {"comment tu t'appelles","quel est ton prénom","quel est ton nom","quel est ton surnom","et toi","qui es-tu"}:
            role="assistant"
        else:
            break
        recorded=db.execute("""SELECT n.name,c.created_at,t.request_id FROM recipe_conversational_names n
            JOIN recipe_turns t ON n.source_key=t.request_id JOIN conversations c ON t.first_id=c.id
            WHERE n.role=? AND c.user_id=? AND t.learned=1""",(role,OWNER)).fetchone()
        if claim and (not recorded or recorded[2]!=row["request_id"]):
            break
        if not recorded:
            return ("Chappie est mon nom de départ, fourni par la configuration." if role=="assistant" else _ASK_SPEAKER_NAME),False
        label="ton prénom" if role=="user" else "mon surnom"
        return f"Tu m’as indiqué « {recorded[0]} » comme {label}. Leçon enregistrée le {recorded[1]}.",False
    return None


def _grounded_reply(db, key, message, *, can_teach, immediate=False, visual_reference=None, visual_actions=None):
    clauses=timed_stage("language", dialogue_plan.plan, message)
    if not clauses:
        return "Peux-tu séparer ces demandes en deux messages ?",False
    if not visual_actions and (len(clauses)==1 or _name_claim(message) or visual_reference is not None or conversation_intents.lesson_and_question(message)):
        return _one_reply(db,key,clauses[0].surface if len(clauses)==1 else message,
                          can_teach=can_teach,immediate=immediate,visual_reference=visual_reference)
    # A compound lesson is one transaction, including all references and dialogue state.
    # Preserve the original guards for quotations, reported speech and uncertain assertions.
    names={}
    meanings={}
    topics=[]
    for part in clauses:
        value=part.surface
        name=_name_claim(conversation_intents.split_name_turn(value) or value)
        if name:
            if names.setdefault(name[0],name[1].casefold())!=name[1].casefold():
                return "J’entends deux noms différents pour la même personne. Lequel veux-tu retenir ?",False
        definition=_lesson_offer(value)
        if definition and meanings.setdefault(definition[0],definition[1]) != definition[1]:
            return "Je vois deux définitions différentes du même mot. Peux-tu préciser le sens à retenir ?",False
        act=conversation_intents.parse(value)
        if act and act.kind in {"teach","replace","bind"}:
            topics.append(ordered_concepts.topic_key(act.subject))
        elif topics and act and act.kind=="rank" and ordered_concepts.topic_key(act.subject)!=topics[-1]:
            return "Les titres ne correspondent pas. Peux-tu préciser la liste ?",False
    if len(topics)>1:
        return "Donne une seule version de chaque liste dans un message séparé.",False
    if not visual_actions and not any(c.question for c in clauses) and not topics and not names and not meanings:
        return _one_reply(db,key,message,can_teach=can_teach,immediate=immediate)
    answers=[]
    learned=False
    db.execute("SAVEPOINT compound_turn")
    try:
        for index,part in enumerate(clauses):
            text=part.surface
            if _identity_text(text) in _NAME_CONFIRM:
                db.execute("ROLLBACK TO compound_turn")
                return "Confirme séparément la leçon à retenir.",False
            # A follow-up inside the same message must not silently jump
            # to the previous conversation turn. Only bind to the adjacent act.
            prior=clauses[index-1].surface if index else None
            if visual_actions and index in visual_actions:
                reply, visual, perspectives = visual_actions[index]
                if visual:
                    teach_visual_in_transaction(db, *visual)
                    for mask, details in perspectives:
                        teach_visual_in_transaction(db, visual[0], mask, details, keep_note=False)
                result = reply, bool(visual)
            elif (index and visual_actions and index-1 in visual_actions and visual_actions[index-1][1]
                    and re.match(r"^(?:il|elle|ça|cet objet|ceci|cela) (?:sert|permet|est|fait|produit) ", text, re.I)):
                # Bind only the immediately adjacent predicate to a successfully named view.
                word = visual_actions[index-1][1][0]
                unchanged = []
                result = object_turn(db, text, can_teach=can_teach, referent=word, accepted_properties=unchanged)
                if result and result[1]:
                    # Keep just the literal teaching span, never a question or other clauses.
                    start = message.replace("’", "'").find(prior)
                    end = message.replace("’", "'").find(text, start+len(prior))
                    if start >= 0 and end >= 0 and end+len(text)-start <= 1000:
                        learn_once(db, user_message=message, literal_excerpt=message[start:end+len(text)],
                                   channel="camera", teaching_intent=True)
                elif not part.question and not unchanged:
                    db.execute("ROLLBACK TO compound_turn")
                    return "Je n’ai rien changé. Précise la description et sa valeur avant de recommencer.",False
            elif prior and _identity_text(text) in {"et toi","et vous","et toi alors"}:
                claim=_name_claim(conversation_intents.split_name_turn(prior) or prior)
                if (claim and claim[0]=="user") or _identity_text(prior) in {"comment je m'appelle","quel est mon prénom","qui suis-je","quel est mon nom","et moi"}:
                    result=(_own_name(db),False)
                else:
                    result=("À quel sujet de notre conversation fais-tu référence ?",False)
            elif prior and isinstance(dialogue_plan.focus_intent(text),int):
                topic=conversation_intents.parse(prior)
                if topic and topic.kind in {"teach","replace","list"}:
                    # Only use a list that was accepted, never a conflicting proposal.
                    seq=ordered_concepts.recall(db,OWNER,topic.subject)
                    if seq and seq.state=="usable" and (topic.kind=="list" or seq.members==tuple(topic.values)):
                        result=accelerated_sequences.respond(db,OWNER,key,text,False,_recent_identity_turns,explicit_sequence=seq)
                    else:
                        result=("Je ne peux pas établir cet ordre. Quelle liste veux-tu utiliser ?",False)
                else:
                    result=_one_reply(db,key,text,can_teach=can_teach,immediate=immediate)
            else:
                result=_one_reply(db,key,text,can_teach=can_teach,immediate=immediate)
            if result is None and part.question:
                result=(_local_reply(text,_context(db,text)),False)
            if result is None and _identity_text(text) in {"bonjour","salut","merci","coucou","bonsoir"}:
                continue
            if not result:
                db.execute("ROLLBACK TO compound_turn")
                return f"Je ne suis pas sûr de la partie {index+1}. Sépare les demandes. Je n’ai rien enregistré comme leçon.",False
            answers.append(result[0])
            learned |= result[1]
        if sum("Réponds « je confirme »" in answer for answer in answers)>1:
            db.execute("ROLLBACK TO compound_turn")
            return "Plusieurs confirmations sont nécessaires. Donne chaque changement dans un message séparé.",False
        if sum(map(len,answers))+len(answers)>3900:
            db.execute("ROLLBACK TO compound_turn")
            return "La réponse serait trop longue. Peux-tu séparer tes demandes ?",False
    finally:
        db.execute("RELEASE compound_turn")
    return " ".join(answers),learned


def _one_reply(db, key, message, *, can_teach, immediate=False, visual_reference=None):
    text = _identity_text(message)
    past=_past_presentation(db,text)
    if past:
        return past
    inference=timed_stage("inference", dialogue_plan.infer, db, OWNER, message)
    if inference and inference["kind"]=="navigation":
        if inference["status"]=="boundary":
            return "Dans cet ordre, une des étapes dépasse la limite de la liste.",False
        if inference["status"]!="inferred":
            return "De quelle liste et de quel élément veux-tu partir ?",False
        return accelerated_sequences.respond(db, OWNER, key, message, False, _recent_identity_turns, navigation=inference)
    if inference and inference["kind"]=="order":
        if inference["status"]!="inferred":
            return "Dans quelle liste veux-tu comparer ces deux éléments ?",False
        a,b=inference["positions"]
        first,second=inference["members"]
        title=inference["title"]
        if key:
            db.execute("""INSERT INTO recipe_sequence_focus VALUES (?,'position',?,?,?)
                           ON CONFLICT(request_id) DO UPDATE SET kind=excluded.kind, title=excluded.title,
                           offset=excluded.offset, member=excluded.member""",(key,title,a,first))
        return (("Oui" if inference["agrees"] else "Non")+f", je le déduis de « {title} ». {first} occupe la position {a+1} et {second} la position {b+1}."),False
    if inference:
        if inference["status"]=="ambiguous":
            return "Les règles se contredisent ou forment une boucle. Peux-tu préciser les conditions ?",False
        if not inference["path"]:
            return "Je n’ai pas de conséquence enseignée pour cette action.",False
        proof = (" Condition vérifiée dans " + " / ".join(inference["premises"]) + ".") if inference.get("premises") else ""
        return "D’après tes règles, je déduis cette suite possible, sans l’avoir observée moi-même. "+" → ".join(inference["path"])+"."+proof,False
    source=_recent_source(db,text)
    if source:
        return source
    if re.fullmatch(r"(?:comment )?(?:il|elle) s'appelle.*|comment s'appelle-t-(?:il|elle)",text):
        return "De quelle personne parles-tu ? Je ne vais pas attribuer ce prénom sans précision.",False
    split = conversation_intents.split_name_turn(message)
    if split:
        name = _name_claim(split)
        if name and name[0]=="user":
            if not can_teach:
                return _own_name(db), False
            response = _immediate_lesson(db,key,split) if immediate else None
            answer, learned = response or (_name_prompt(*name),False)
            return _own_name(db)+" "+answer,learned
    if text in {"tu es chappie","c'est toi chappie","tu t'appelles chappie"}:
        return "Oui, je suis Chappie. " + _own_name(db),False
    if text in {"et toi","et vous","et toi alors","lequel","laquelle","pourquoi","et après","et ensuite"}:
        recent = _recent_identity_turns(db,1)
        previous = recent[0] if recent and recent[0]["channel"] in {"chat","voice"} and recent[0]["age"] is not None and -1 <= recent[0]["age"] <= 180 else None
        if previous and text.startswith(("et toi","et vous")) and (
                _name_claim(previous["message"]) or "ton prénom" in previous["reply"]
                or previous["reply"]==_ASK_SPEAKER_NAME):
            return _own_name(db),False
        if previous and text=="pourquoi" and previous["reply"].startswith("Selon ton enseignement"):
            return "Je me base sur la règle que tu m’as enseignée. "+previous["reply"],False
        if text not in {"et après","et ensuite","lequel","laquelle","pourquoi"}:
            return "À quel sujet de notre conversation fais-tu référence ?",False
    seq = accelerated_sequences.respond(db, OWNER, key, message, immediate and can_teach, _recent_identity_turns)
    if seq:
        return seq
    if text in {"et après","et ensuite"}:
        return "Après quel élément ou quelle action ?",False
    target = conversation_intents.visual_target(message)
    if target and target.kind == "recent":
        name = _recent_object(db, "cet objet", None)
        if name:
            return f"Tu viens de m’enseigner le nom « {name} ». Je parle de cette leçon, sans identifier l’image actuelle.", False
        return "Je n’ai pas de leçon visuelle assez récente. Peux-tu me le montrer à nouveau ?", False
    if target:
        return "Montre-moi l’objet avec la caméra activée pour que je puisse le comparer.",False
    preference = _preference_turn(db, key, message, immediate and can_teach)
    if preference:
        return preference
    event = _event_dialogue(db, message, immediate and can_teach)
    if event:
        return event
    linked = event_link(db, OWNER, message, teach=immediate and can_teach)
    if linked:
        return linked
    sounds = recall_names(db, OWNER, message)
    if sounds:
        return sounds, False
    # Pronouns can retrieve properties of a recent object but cannot teach
    # a new property without an unambiguous noun or visual reference.
    if "?" in message and re.fullmatch(r"(?:il|elle|ça|celui-ci|celle-ci|celui-là|celle-là) (?:sert à quoi|est de quelle couleur)",text):
        word=_recent_object(db,"cet objet",visual_reference,read_only=True)
        if not word:
            return "De quel objet parles-tu ? Peux-tu donner son nom ?",False
        return object_turn(db,word+" "+text.split(" ",1)[1]+" ?",can_teach=False)
    refs = REFERENCE.findall(message.replace("’", "'"))
    if len(refs) > 1:
        return "Précise les noms des objets pour que je puisse les distinguer.", False
    referent = _recent_object(db, refs[0], visual_reference) if refs else None
    if visual_reference is not None and (not referent or visual_reference != referent):
        return "Je ne peux pas relier cette vue à la leçon. Montre le même objet sous un autre angle ou précise son nom.", False
    grounded = object_turn(db, message, can_teach=can_teach, referent=referent)
    if grounded is not None:
        return grounded
    if immediate and can_teach:
        learned = _immediate_lesson(db, key, message)
        if learned:
            return learned
    text = _identity_text(message)
    intent = " ".join(re.sub(r"[-']", " ", text).split())
    if can_teach and text in _NAME_CONFIRM | {"non", "annule", "j'annule"}:
        claim = _previous_name_offer(db, limit=2)
        if claim:
            if text not in _NAME_CONFIRM:
                return "D’accord, je ne change aucun prénom.", False
            role, name = claim
            return _remember_name(db, key, role, name)
    if can_teach:
        claim = _name_claim(message)
        if claim is None:
            previous = _recent_identity_turns(db, 1)
            claim = _bare_name_after_question(message, previous[0] if previous else None)
        if claim:
            return _name_prompt(*claim), False
        if text in ("j'ai décidé de t'appeler comme ça", "j'ai décidé de t'appeler comme sa",
            "j'ai décidé de t'appeller comme ça", "j'ai décidé de t'appeller comme sa"):
            last = _recent_identity_turns(db,1)
            if last and last[0]["reply"].startswith("Oui, je suis Chappie. "):
                return _own_name(db), False
            candidate = _previous_name_offer(db)
            if candidate and candidate[0] == "assistant":
                return _name_prompt(*candidate), False
    if re.fullmatch(r"(?:tu (?:te souviens|connais)|te souviens tu|peux tu (?:me )?(?:dire|rappeler)|rappelle moi) (?:de )?(mon|ton) (prénom|surnom|nom)", intent):
        intent = "quel est " + ("mon prénom" if " mon " in intent else "ton surnom")
    if intent in {"qui suis je", "est ce que tu sais qui je suis", "sais tu qui je suis"}:
        remembered = associations.recall_identity(db)
        if remembered:
            return remembered, False
    if intent in {"qui es tu", "tu es qui"}:
        return "Je suis Chappie. Je découvre ton monde à travers ce que tu m’apprends.", False
    if intent in {
        "comment tu t appelles", "comment tu t appelle", "comment t appelles tu",
        "quel est ton prénom", "quel est ton nom", "c est quoi ton prénom",
        "c est quoi ton nom", "tu t appelles comment", "quel est ton surnom",
    }:
        return _own_name(db),False
    if intent in {
        "qui suis je", "comment je m appelle", "comment est ce que je m appelle",
        "quel est mon prénom", "quel est mon nom", "et moi", "connais tu mon prénom",
    }:
        row = db.execute("SELECT name FROM recipe_conversational_names WHERE role='user'").fetchone()
        return ((f"Tu m’as dit que ton prénom est « {row[0]} »." if row else
                 _ASK_SPEAKER_NAME), False)
    return None


def _lesson_offer(message):
    if re.search(r"[?…]|\.\.", message):
        return None
    match = re.fullmatch(
        r"([\w-]{1,48})\s+(?:désigne|signifie|veut dire)\s+(.{1,500})",
        message.strip().rstrip(".!"), flags=re.IGNORECASE,
    )
    if not match:
        return None
    return normalize_word(match[1]), match[2].strip()


def _lesson_prompt(word, meaning):
    return f"Tu veux que je retienne que « {word} » désigne {meaning} ? Réponds « je confirme » ou « non »."


def _conversational_lesson(db, message):
    text = _identity_text(message)
    if text in _NAME_CONFIRM | {"non", "annule", "j'annule"}:
        recent = _history(db, limit=2)
        if len(recent) == 2 and all(r["channel"] == "chat" for r in recent):
            offer = _lesson_offer(recent[0]["content"])
            if offer and recent[1]["content"] == _lesson_prompt(*offer):
                if text not in _NAME_CONFIRM:
                    return "D’accord, je ne retiens pas cette définition.", False
                word, meaning = offer
                existing = db.execute(
                    "SELECT meaning FROM personal_vocabulary WHERE user_id=? AND word=?",
                    (OWNER, word),
                ).fetchone()
                if existing and existing[0]:
                    return "Ce mot est déjà appris. Utilise la correction confirmée pour le modifier.", False
                teach_in_transaction(db, f"{word} désigne {meaning}", word, meaning)
                return f"J’ai retenu que « {word} » désigne {meaning}.", True
    offer = _lesson_offer(message)
    if offer:
        return _lesson_prompt(*offer), False
    return None


def _local_reply(message, ctx):
    text = message.casefold().replace("’", "'").strip(" ?!.")
    if text in (
        "bonjour",
        "salut",
        "coucou",
        "bonsoir",
        "bonjour chappie",
        "salut chappie",
    ):
        return "Salut ! Tu veux me raconter quelque chose ou me montrer un objet ?"
    if text in ("merci", "merci chappie"):
        return "Avec plaisir ! Qu’est-ce qu’on découvre ensuite ?"
    if "dernier message" in text or "qu'est-ce que je viens de dire" in text:
        last = next(
            (r["content"] for r in reversed(ctx["recent"]) if r["role"] == "user"), None
        )
        return (
            f"Tu viens de me dire « {last} »."
            if last
            else "C’est notre premier échange ici."
        )
    if _reverse_question(message):
        matches = ctx["matching_words"]
        if len(matches) == 1:
            return f"Tu m’as appris le mot « {matches[0]} » pour ça."
        if matches:
            return (
                "J’ai plusieurs mots pour ça. Tu pensais à "
                + " ou à ".join(matches)
                + " ?"
            )
        return "Je ne connais pas encore de mot avec cette définition. Tu veux me l’apprendre ?"
    if "montré" in text and ctx["personal_visual_labels"]:
        return "Tu m’as montré " + ", ".join(ctx["personal_visual_labels"][:8]) + "."
    words = set(re.findall(r"[\w-]+", text))
    if text in ("et ça", "et lui", "et elle", "tu peux répéter", "tu t'en souviens"):
        last = next(
            (r["content"] for r in reversed(ctx["recent"]) if r["role"] == "user"), ""
        )
        words = set(re.findall(r"[\w-]+", last.casefold()))
    for item in ctx["personal_definitions"]:
        word = item["word"]
        if word in words or text == word:
            visual = (
                " Tu m’as aussi montré sa silhouette."
                if word in ctx["personal_visual_labels"]
                else ""
            )
            return (
                f"Tu m’as appris que « {word} » désigne {item['meaning'].rstrip('.')}."
                + visual
            )
    for word in ctx["personal_visual_labels"]:
        if word in words or text == word:
            return f"Tu m’as montré une silhouette appelée « {word} ». À quoi sert cet objet ?"
    if any(
        cue in text
        for cue in (
            "souviens",
            "rappelle",
            "souvenir",
            "avons parlé",
            "ai dit",
            "ai parlé",
        )
    ):
        terms = {w for w in words if len(w) >= 3} - {
            "que",
            "est",
            "souviens",
            "souviens-tu",
            "rappelle",
            "rappelle-moi",
            "souvenir",
            "avons",
            "parlé",
            "dit",
            "mon",
            "des",
            "dans",
            "une",
            "sur",
            "avec",
            "les",
            "pour",
        }
        for event in ctx["episodes"]:
            content = event["content"]
            if event["actor"] != "user" or content.rstrip().endswith("?"):
                continue
            if terms.intersection(re.findall(r"[\w-]+", content.casefold())):
                return f"Dans notre échange du {event['happened_at'][:10]}, tu m’as dit « {content[:500]} »."
    term = re.fullmatch(
        r"(?:que signifie|que veut dire|c'est quoi|qu'est-ce que c'est,?) (?:une? |des |le |la |les )?([\w-]{1,80})",
        text,
    )
    if term:
        return f"Je n’ai pas encore appris le sens de « {term[1]} ». Comment le décrirais-tu ?"
    if re.search(r"\b(désigne|signifie|veut dire)\b", text):
        return (
            "Je peux retenir cette définition si tu la confirmes avec « M’apprendre »."
        )
    if any(entry["role"] == "assistant" and entry["content"].startswith("Je ne le sais pas encore")
           for entry in ctx["recent"][-2:]):
        return "Je n’ai pas compris le lien avec notre échange. Tu parles d’un objet, d’un mot ou d’un souvenir ?"
    return "Je ne le sais pas encore. Peux-tu me donner un exemple ou m’apprendre le mot ?"


def _existing(db, request_id, digest):
    row = db.execute(
        """SELECT t.digest,t.learned,c.content FROM recipe_turns t
        JOIN conversations c ON c.id=t.last_id WHERE t.request_id=?""",
        (request_id,),
    ).fetchone()
    if row:
        if row["digest"] != digest:
            raise Conflict("Identifiant déjà utilisé.")
        return {"reply": row["content"], "personal_learning": bool(row["learned"])}


def disposition(workspace):
    with database(workspace) as db:
        db.execute("BEGIN")
        return {"history": development.list_affective_history(db, OWNER, 3),
                "proposal": development.suggested_initiative(db, OWNER)}


def submit_observation(workspace, event, outcome):
    with database(workspace) as db:
        db.execute("BEGIN IMMEDIATE")
        seen = db.execute(
            "SELECT id FROM causal_observations WHERE user_id=? AND event=? AND outcome=? AND source_type='taught'",
            (OWNER, event.strip(), outcome.strip()),
        ).fetchone()
        if not seen:
            causal_learning.record_observation(db, OWNER, event, outcome, source_type="taught",
                                                evidence="Supervised recipe observation")


def _store(db, key, digest, message, reply, channel, learned):
    now = utc_now()
    ids = [
        db.execute(
            "INSERT INTO conversations(user_id,role,content,created_at) VALUES (?,?,?,?)",
            (OWNER, role, content, now),
        ).lastrowid
        for role, content in (("user", message), ("assistant", reply))
    ]
    # The conversation write owns the lock. Preview, cancellation and retries
    # must never leave an additional affective sample.
    last = development.list_affective_history(db, OWNER, 1)
    prior = dict(joy=40, fear=20, curiosity=75, frustration=5, sadness=5, energy=100)
    if last:
        prior.update(last[0]["state"], updated_at=last[0]["created_at"])
    state, event, _, _, _ = affect.transition(prior, affect.cues(message), datetime.now(timezone.utc))
    development.record_affective_snapshot(db, OWNER, state, source=channel, event_label=event)
    sync_autobiographical_events(
        db, OWNER, commit=False, conversation_ids=ids, include_counts=False
    )
    db.execute(
        "INSERT INTO recipe_turns VALUES (?,?,?,?,?,?)",
        (key, digest, channel, *ids, learned),
    )
    return {"reply": reply, "personal_learning": learned}


def converse(
    workspace,
    key,
    message,
    *,
    lesson=None,
    previous=None,
    assistant=None,
    live_reply=None,
    live_query=None,
    live_identity=False,
    local_speech=False,
    teach_message=False,
    visual_lesson=None,
    other_views=(),
    vision=None,
    written_visual=False,
    visual_reference=None,
    preview_digest=None,
    visual_actions=None,
    live_preview=False,
    immediate=False,
):
    message = message.strip()
    if not message or len(message) > 4000 or "\x00" in message:
        raise ValueError("Invalid message")
    if teach_message and (lesson or previous is not None or assistant or local_speech):
        raise ValueError("A teaching action must carry one source only")
    if other_views and (not visual_lesson or len(other_views) > 2):
        raise ValueError("Missing or excessive perspectives")
    if visual_lesson is not None and (not teach_message or live_reply is None):
        raise ValueError("Visual Live teaching requires an explicit teaching turn")
    if live_query is not None and (live_reply is not None or assistant or local_speech or lesson or teach_message):
        raise ValueError("A live recall must have a single source")
    if written_visual and live_reply is None and live_query is None:
        raise ValueError("Written vision requires a grounded server reply")
    channel = "voice" if (live_reply is not None or live_query is not None) and not written_visual else "chat"
    if local_speech:
        if lesson or previous is not None or assistant or live_reply is not None:
            raise ValueError("Local dictation cannot authorize teaching or assistance")
        channel = "local_voice"
    with database(workspace) as db:
        db.execute("BEGIN IMMEDIATE")
        # Episodic search increments access_count. Keep that update in the
        # same transaction as the turn, including preview and replay rollback.
        # Key the receipt on the request, never on a response which changes
        # as memory grows. Older receipts still use their original digest.
        request_digest = existing = prepared_identity = None
        if live_query is not None and not written_visual:
            request_digest = hashlib.sha256(json.dumps([
                "live_query_v2",message,live_query,live_identity,immediate,visual_reference
            ]).encode()).hexdigest()
            existing = db.execute("SELECT digest FROM recipe_turns WHERE request_id=?", (key,)).fetchone()
            if existing is None:
                # The grounded route takes priority. Avoid an unneeded retrieval
                # of the whole recent context (including unrelated episodes).
                if live_identity:
                    prepared_identity = _grounded_reply(
                        db, key, message, can_teach=True, immediate=immediate, visual_reference=visual_reference
                    )
                    if prepared_identity:
                        live_reply = prepared_identity[0]
                    live_identity = False
            elif existing["digest"] != request_digest:
                request_digest=None
        if live_query is not None and prepared_identity is None and not (request_digest and existing):
            facts = recall_taught(db, live_query) if any(
                word in live_query.casefold() for word in ("souviens", "rappelle", "appris", "enseigné", "ai dit")
            ) else []
            meaning = _personal_meaning(db, live_query)
            live_reply = meaning or (
                "Tu m’as appris : " + " ; ".join(item["content"] for item in facts[:2])
                if facts else _local_reply(live_query, _context(db, live_query))
            )
        digest = request_digest or hashlib.sha256(
            json.dumps(
                ["written_visual", message, preview_digest] if written_visual else
                [channel, message, lesson, previous, live_reply, bool(assistant)] + (["shared_identity"] if live_identity else []) + (["immediate"] if immediate else []) + ([True, visual_lesson] if teach_message else []) + ([other_views] if other_views else [])
            ).encode()
        ).hexdigest()
        if visual_actions:
            digest = hashlib.sha256(json.dumps(["combined_v1", channel, message, preview_digest, immediate]).encode()).hexdigest()
        cached = _existing(db, key, digest)
        if cached:
            if vision is not None:
                saved = db.execute("SELECT diagnostic FROM recipe_visual_receipts WHERE request_id=?", (key,)).fetchone()
                if saved:
                    cached["vision"] = json.loads(saved[0])
            db.rollback()
            return cached
        if visual_actions:
            reply, learned = _grounded_reply(db, key, message, can_teach=True, immediate=immediate, visual_actions=visual_actions)
            if live_preview:
                db.rollback()
                return {"reply": reply, "personal_learning": False}
            if not written_visual:
                record_observation(db, OWNER, "audio", message, "gemini_live_transcription",
                                   confidence=0.8, metadata={"session_turn":key})
            if not learned:
                vision["views_learned"] = 0
            result = _store(db, key, digest, message, reply, channel, learned)
            db.execute("INSERT INTO recipe_visual_receipts VALUES (?,?)", (key, json.dumps(vision)))
            return dict(result, vision=vision)
        if live_reply is not None:
            if lesson or not live_reply.strip() or len(live_reply) > 4000:
                raise ValueError("Incomplete turn")
            if live_preview:
                # Identity confirmation uses the existing decision logic, but
                # even a proposed write is rolled back before returning.
                identity = _grounded_reply(db, key, message, can_teach=True, immediate=immediate, visual_reference=visual_reference) if live_identity else None
                db.rollback()
                return {"reply": identity[0] if identity is not None else live_reply.strip(),
                        "personal_learning": False}
            if not written_visual:
                record_observation(
                    db, OWNER, "audio", message, "gemini_live_transcription",
                    confidence=0.8, metadata={"session_turn": key},
                )
            if live_identity or prepared_identity:
                identity = prepared_identity or _grounded_reply(db, key, message, can_teach=True, immediate=immediate, visual_reference=visual_reference)
                if identity is not None:
                    reply, learned = identity
                    result = _store(db, key, digest, message, reply, channel, learned)
                    if vision is not None:
                        db.execute("INSERT INTO recipe_visual_receipts VALUES (?,?)", (key, json.dumps(vision)))
                        result["vision"] = vision
                    return result
            reply = live_reply.strip()
            source = "camera" if written_visual else "live"
            if teach_message:
                relation = associations.interpret(message)
                if relation and not visual_lesson:
                    associations.store(db, message, relation, source)
                else:
                    learn_once(db, user_message=message, literal_excerpt=message, channel=source, teaching_intent=True)
                if visual_lesson:
                    teach_visual_in_transaction(db, *visual_lesson, keep_note=False)
                    for mask, features in other_views:
                        teach_visual_in_transaction(db, visual_lesson[0], mask, features, keep_note=False)
        elif teach_message:
            learn_once(db, user_message=message, literal_excerpt=message, channel="text", teaching_intent=True)
            reply = f"J’ai retenu ce que tu m’as appris : « {message} »."
        elif lesson:
            word, meaning = normalize_word(lesson[0]), lesson[1].strip()
            if not meaning or "\x00" in meaning:
                raise ValueError("Invalid meaning")
            if (
                previous is not None
                and message != f"{lesson[0].strip()} désigne {meaning}"
            ):
                raise ValueError("Inconsistent correction")
            if previous is None:
                teach_in_transaction(db, message, word, meaning)
                reply = f"J’ai retenu que « {word} » désigne {meaning.rstrip('.')}."
            else:
                current = db.execute(
                    "SELECT meaning FROM personal_vocabulary WHERE user_id=? AND word=?",
                    (OWNER, word),
                ).fetchone()
                if not current or current[0] != previous:
                    raise Conflict("Relis la définition avant de la corriger.")
                correct_word_definition(
                    db, OWNER, word, meaning, "Correction confirmée en recette " + key
                )
                reply = f"Je me corrige. « {word} » désigne maintenant {meaning.rstrip('.')}."
        else:
            relation = associations.interpret(message) if not local_speech else None
            if relation:
                associations.store(db, message, relation, "text")
                return _store(db, key, digest, message, associations.acknowledgement(relation), channel, True)
            meaning = _personal_meaning(db, message)
            if meaning:
                return _store(db, key, digest, message, meaning, channel, False)
            if assistant:
                ctx = _context(db, message)
                # Never wait for a provider under a SQLite write lock.
                db.rollback()
                reply = assistant(message, provider_context(ctx))
                if not isinstance(reply, str) or not reply.strip():
                    raise ValueError("Invalid answer")
                reply = reply.strip()[:4000]
                db.execute("BEGIN IMMEDIATE")
                cached = _existing(db, key, digest)
                if cached:
                    return cached
                if _context(db, message) != ctx:
                    raise Conflict("La mémoire a changé pendant la réponse.")
                channel = "assisted"
            else:
                if local_speech:
                    record_observation(
                        db,
                        OWNER,
                        "audio",
                        message,
                        "browser_local_transcription",
                        metadata={"session_turn": key, "confirmed": False},
                    )
                identity = _grounded_reply(db, key, message, can_teach=not local_speech, immediate=immediate)
                if identity is not None:
                    reply, learned = identity
                    return _store(db, key, digest, message, reply, channel, learned)
                if local_speech and _name_claim(message):
                    role, name = _name_claim(message)
                    subject = "ton prénom" if role == "user" else "mon surnom"
                    reply = f"J’ai compris que tu proposes « {name} » comme {subject}. Écris cette déclaration dans le chat pour que je puisse la retenir."
                    return _store(db, key, digest, message, reply, channel, False)
                if not local_speech:
                    proposed = _conversational_lesson(db, message)
                    if proposed is not None:
                        reply, learned = proposed
                        return _store(db, key, digest, message, reply, channel, learned)
                matches = []
                if any(cue in message.casefold() for cue in ("souviens", "rappelle", "appris", "enseigné", "ai dit")):
                    matches = recall_taught(db, message)
                if matches:
                    reply = "Tu m’as appris : " + " ; ".join(f"« {item['content']} »" for item in matches[:2])
                else:
                    reply = _local_reply(message, _context(db, message))
        result = _store(db, key, digest, message, reply, channel, bool(lesson or teach_message))
        if vision is not None:
            db.execute("INSERT INTO recipe_visual_receipts VALUES (?,?)", (key, json.dumps(vision)))
            result["vision"] = vision
        return result

def _personal_meaning(db, message):
    normalized = _identity_text(message)
    m = re.fullmatch(r"(?:que (?:veut dire|signifie)|que veut dire pour toi|qu'entends-tu par)\s+[«\"]?([^\"»]+)[»\"]?", normalized)
    return associations.recall_meaning(db, m[1].strip()) if m else None


def _recall_query(message, reformulation):
    """The provider may clarify a vague question, never replace an explicit target."""
    if not isinstance(reformulation, str) or not 0 < len(reformulation.strip()) <= 4000:
        return message
    original = _identity_text(message)
    if (_reverse_question(message) or re.search(
            r"\b(?:désigne|signifie|veut dire|définition|souviens|rappelle|enseigné|appris)\b"
            r"|^(?:c'est quoi|qu'est-ce que|que sais-tu|parle-moi)", original)):
        return message
    candidate = reformulation.strip()
    if not re.match(r"^(?:que |qui |quel|comment |où |pourquoi |qu'est-ce |c'est quoi )",
                    _identity_text(candidate)):
        return message
    return candidate


def read_only_reply(workspace, heard, visual, reformulation=None):
    """Single spoken question. No drafts, grants, uploads or durable evidence."""
    if visual:
        return {"reply": "Je n’ai pas d’image pour ce tour vocal."}
    with database(workspace) as db:
        db.execute("BEGIN")
        try:
            grounded = _grounded_reply(db, None, heard, can_teach=False)
            if grounded:
                return {"reply": grounded[0]}
            if _lesson_offer(heard) or _name_claim(heard) or associations.interpret(heard):
                return {"reply": "Ce mode ne mémorise rien. Utilise le chat ou la conversation continue."}
            query = _recall_query(heard, reformulation)
            reply = _personal_meaning(db, query) or _local_reply(query, _context(db, query))
            return {"reply": reply}
        finally:
            # Even episodic access counters must not change in this mode.
            db.rollback()


def incomplete_utterance(text):
    """Turn completion alone does not complete an interrupted French lesson."""
    return bool(re.search(r"(?:…|\.{2,}|[,;:]|\b(?:un|une|les|le|la|des|du|de|au|aux|avec|et|ou|que|à|pour|en|sur|dans|désigne|signifie|puis|mais|parce que|m['’]appelle|s['’]appelle|t['’]appelles)[.!]?)\s*$", text, re.I))


def decide_live(workspace, key, message, visual_question, frame, camera_active, teaching=False, *, written_visual=False, reformulation=None, live_preview=False, perception=None, immediate=False, perspectives=None, previous_frame=None, _prepare=False):
    """Decide from Chappie's own memory; the provider never supplies a reply or a label."""
    message = message.strip()
    if not written_visual and incomplete_utterance(message):
        return {"reply": "La fin de ta phrase me manque. Peux-tu la terminer ?",
                "personal_learning": False, "visual_learned": False, "saved": False}
    if camera_active and not _prepare:
        clauses = dialogue_plan.plan(message)
        if not clauses:
            return {"reply": "Sépare les demandes et précise ce que tu veux me montrer.",
                    "personal_learning": False, "visual_learned": False, "saved": False}
        scoped = {}
        if len(clauses) > 1:
            for index, clause in enumerate(clauses):
                target = conversation_intents.visual_target(clause.surface)
                label = spoken_object_label(clause.surface)
                if label or (target and target.kind != "recent"):
                    scoped[index] = (target, label)
        if scoped:
            def decline(reason):
                return {"reply": reason, "personal_learning": False, "visual_learned": False, "saved": False}
            labels = [i for i, (_, name) in scoped.items() if name]
            if len(labels) > 1:
                return decline("Je ne peux pas attribuer plusieurs noms à la même image. Donne un seul nom.")
            if not frame:
                return decline("Je n’ai pas d’image récente. Montre-moi l’objet et répète les demandes.")
            actions = {}
            diagnostic = None
            for index, (target, label) in scoped.items():
                if labels and index > labels[0]:
                    if not target or target.kind != "point":
                        return decline("Sépare la leçon et cette comparaison pour éviter de confondre les objets.")
                    actions[index] = (f"Tu viens de l’appeler « {scoped[labels[0]][1]} ».", None, ())
                    continue
                reply, visual, extra, info = decide_live(
                    workspace, key, clauses[index].surface, True, frame, True,
                    written_visual=written_visual, perception=perception, perspectives=perspectives,
                    previous_frame=previous_frame, _prepare=True)
                if label and not visual:
                    return decline(reply + " Reprends aussi les autres demandes.")
                actions[index] = (reply, visual, extra)
                diagnostic = info
            stored = converse(workspace, key, message, live_reply=reply, visual_actions=actions,
                              vision=diagnostic, immediate=immediate, live_preview=live_preview,
                              written_visual=written_visual,
                              preview_digest=hashlib.sha256((previous_frame or b"") + frame).hexdigest())
            return dict(stored, visual_learned=bool(stored.get("vision", {}).get("views_learned")))
    label_source = re.sub(r"^ce que tu vois[\s,:]+", "", message, flags=re.IGNORECASE)
    label = (spoken_object_label(message) or spoken_object_label(label_source)) if camera_active else None
    # Keep pure recognition questions on the visual pathway. A property
    # claim, including one ending in a noun like "montre", needs a fresh match.
    visual_claim = (
        camera_active and not label
        and re.search(rf"\b{CURRENT_OBJECT}\b", message, re.I)
        and not re.fullmatch(
            rf"(?:(?:tu vois|vois-tu|tu reconnais|reconnais-tu|regarde|observe|comment s.appelle) )?{CURRENT_OBJECT}[ ?!.]*",
            message, re.I,
        )
    )
    side = re.search(r"\b(?:celui|celle) de (gauche|droite)\b",message.casefold()) if camera_active and "?" in message else None
    target = conversation_intents.visual_target(message)
    if target and target.kind == "side":
        side = re.search(r"(gauche|droite)", target.subject)
    if target or side or visual_claim:
        visual_question = True
    if target:
        visual_claim = False
        label = None
    relation = associations.interpret(message) if not label and not target else None
    outline = surface = None
    views = []
    frame_status = "inactive"
    frame_reason = None
    recognition = "not_requested"
    other_views = []
    if camera_active and not label and not teaching and not relation:
        # A visual question can be missed by the provider or by a missing tool call.
        visual_question = visual_question or bool(re.search(
            r"\b(?:tu vois|vois-tu|tu reconnais|reconnais-tu|je te montre|sur l.image|devant toi|regarde|qu.est-ce que c.est)\b",
            message.casefold(),
        ))
    if camera_active and (label or visual_question):
        frame_status = "missing" if frame is None else "unusable"
        if frame is not None and len(frame) >= 2:
            try:
                outline, surface = perception() if perception else perceive(frame[2:], frame[0], frame[1])
                if label and perspectives:
                    other_views = distinct_views([(outline, surface), *perspectives()])[1:]
            except UnusableSilhouette as exc:
                outline = surface = None
                frame_reason = exc.reason
                if frame_reason == "multiple_shapes" and visual_question and not label:
                    views = separated_views(frame[2:], frame[0], frame[1])
            else:
                frame_status = "usable"
    if camera_active and (label or visual_question):
        import logging
        logging.getLogger("uvicorn.error").info(
            "Recipe vision: status=%s reason=%s dimensions=%s channel=%s",
            frame_status, frame_reason,
            (frame[0], frame[1]) if frame is not None and len(frame) >= 2 else None,
            "chat" if written_visual else "voice",
        )
    explicit = teaching or bool(label) or bool(relation) or message.casefold().startswith(
        ("retiens que ", "garde en mémoire que ")
    )
    visual_lesson = (label, outline, surface) if label and outline else None

    visual_reference = None
    if visual_claim:
        visual_reference = (recall_visual(workspace, outline, surface)["candidate"] if outline else None) or ""
        recognition = "matched" if visual_reference else "unknown"
        reply = "De quel objet parles-tu ? Donne-moi son nom pour éviter une confusion."
        explicit = False
    elif relation:
        reply = associations.acknowledgement(relation)
    elif label:
        if visual_lesson:
            reply = f"J’ai retenu que ça s’appelle {label}."
            if perspectives:
                count = 1 + len(other_views)
                reply += (f" J’ai mémorisé {count} vues distinctes." if count > 1 else
                          " Je n’ai mémorisé qu’une vue distincte ; montre-moi un autre angle si nécessaire.")
        elif frame_reason == "blurred":
            reply = "Une vue est floue. Stabilise la caméra et refais la leçon. Je n’ai rien appris."
        elif frame_reason == "inconsistent_views":
            reply = "Les vues ne concordent pas. Je n’ai rien appris. Montre le même objet sous chaque angle."
        elif frame_status == "missing":
            reply = "Je n’ai pas d’image récente. Montre-moi l’objet et redis son nom. Je ne l’ai pas appris."
        else:
            reply = "Je ne distingue pas la forme. Montre-moi un seul objet sur un fond uni et redis son nom. Je ne l’ai pas appris."
    elif explicit:
        reply = "J’ai retenu ce que tu m’as dit."
    elif visual_question:
        if not camera_active:
            reply = "Je ne vois rien pour l’instant."
        elif frame_status == "missing":
            reply = "Je n’ai pas d’image récente. Montre-moi l’objet face à la caméra."
        elif target and target.kind in {"size","motion","depth"}:
            from learning.visual_perception import region_choice
            earlier=[]
            if target.kind=="motion" and previous_frame and frame[:2]==previous_frame[:2]:
                earlier=separated_views(previous_frame[2:],*previous_frame[:2])
            index=region_choice(views,target.subject,earlier)
            recognition="ambiguous"
            depth_name=None
            if target.kind=="depth" and len(views)==2:
                from learning.spatial_order import relative_position
                names=[r.get("candidate") for r in recall_views(workspace,views)]
                if all(names) and names[0]!=names[1]:
                    with database(workspace) as db:
                        try:
                            location=relative_position(db,OWNER,*names,target.subject)
                        except ValueError:
                            location={}
                    if location.get("steps") and not location.get("uncertain"):
                        depth_name=names[0 if location["relation"]==target.subject else 1]
            if depth_name:
                reply=(f"D’après la position enseignée et les deux ressemblances, ce serait « {depth_name} ». "
                       "Je ne peux pas mesurer la profondeur actuelle sur cette image.")
            elif index is None:
                reply={"size":"Je ne distingue pas de différence de taille nette. Sépare les objets.",
                       "depth":"Je ne peux pas établir la profondeur sur cette image. Montre-moi l’objet seul.",
                       "motion":"Je ne distingue pas un déplacement unique. Garde la caméra fixe et déplace un seul objet."}[target.kind]
            else:
                match=recall_visual(workspace,*views[index])
                candidate=match.get("candidate")
                recognition="matched" if candidate else "ambiguous" if match["conflict"] else "unknown"
                cue={"small":"La plus petite forme à l’image","large":"La plus grande forme à l’image","moved":"La forme qui semble avoir bougé"}[target.subject]
                reply=cue+(f" ressemble à « {candidate} ». Je peux me tromper." if candidate else " ne me donne pas de nom fiable. Montre un autre angle.")
        elif target and target.kind == "hand":
            recognition = "ambiguous" if views else "unknown"
            reply = "Je ne peux pas isoler ce que tient ta main. Montre-moi l’objet seul."
            moved = None
            if previous_frame and frame and previous_frame[:2] == frame[:2]:
                from learning.visual_perception import moving_support
                moved = moving_support(previous_frame[2:], frame[2:], *frame[:2])
                if moved:
                    outline, surface = moved
                    views = []
                    frame_status, frame_reason = "usable", None
                    reply = "Une forme se déplace avec le support, sans nom fiable. Montre un autre angle."
                else:
                    outline = surface = None
                    recognition = "ambiguous"
                    reply = "Je ne peux pas isoler le mouvement. Garde la caméra fixe, main en bas, et déplace l’objet sur le côté."
            elif not outline and not views and frame:
                from learning.visual_perception import supported_region
                supported = supported_region(frame[2:],frame[0],frame[1])
                if supported:
                    outline,surface = supported
                    frame_status,frame_reason = "usable",None
                    reply="Je distingue une forme sur un support, sans nom fiable. Montre un autre angle."
            if outline and not views:
                candidate = recall_visual(workspace, outline, surface).get("candidate")
                if candidate:
                    recognition = "matched"
                    cue = "La forme qui bouge avec le support" if moved else "La seule forme visible"
                    reply = f"{cue} ressemble à « {candidate} ». Je ne peux pas vérifier si tu la tiens."
        elif target and target.kind in {"select", "neighbour"} and not side:
            regions = views or ([(outline,surface)] if outline else [])
            if target.kind == "neighbour":
                from learning.visual_perception import neighbouring_region
                choice = neighbouring_region(regions, target.subject, *target.values)
                selected = [] if choice is None else [choice]
                if choice is None:
                    recognition = "ambiguous"
            else:
                selected = matching_regions(regions,target.subject)
            if len(selected)==1:
                match = recall_visual(workspace,*regions[selected[0]])
                candidate = match.get("candidate")
                recognition = "matched" if candidate else "ambiguous" if match["conflict"] else "unknown"
                reply = (f"La forme de cette couleur ressemble à « {candidate} ». Je peux me tromper."
                         if candidate else "Je distingue la couleur, mais pas de nom fiable. Montre un autre angle.")
            else:
                recognition = "ambiguous" if selected or target.kind == "neighbour" else "unknown"
                reply = "Je ne peux pas isoler cet objet avec cet indice. Montre-le seul sous un autre angle."
        elif views:
            from accelerated_visual_recipe import recall_scene
            scene = recall_scene(workspace, views, frame[2:], *frame[:2])
            candidates = [r["candidate"] for r in scene["regions"]]
            fragment = scene.get("fragment_candidate")
            recognition = "multiple_views"
            if side:
                word=candidates[0 if side[1]=="gauche" else -1]
                reply=(f"À {side[1]}, je vois une ressemblance avec « {word} ». Je ne peux pas confirmer son identité."
                       if word else f"Je ne reconnais pas la forme à {side[1]}.")
            elif fragment:
                recognition = "ambiguous"
                reply = (f"Les deux formes ensemble évoquent « {fragment} ». "
                         "Je ne sais pas si c’est un objet masqué ou deux objets. Montre un autre angle.")
            else:
                reply = "De gauche à droite, je distingue des formes — " + ", ".join(
                    f"ressemblance avec « {word} »" if word else "forme inconnue" for word in candidates
                ) + ". Je ne connais pas leur identité exacte."
        elif side:
            reply = "Je ne distingue pas deux formes séparées. Peux-tu les écarter ?"
        elif frame_status == "unusable":
            reply = "Je reçois l’image, mais je ne distingue pas la forme. Montre-moi un seul objet sur un fond uni."
        else:
            match = recall_visual(workspace, outline, surface)
            candidate = match.get("candidate")
            recognition = "matched" if candidate else "ambiguous" if match["conflict"] else "unknown"
            reply = (
                f"Ça ressemble à ce que tu m’as appris à appeler {candidate}." if candidate else
                "Je vois, mais j’hésite entre plusieurs choses que tu m’as apprises. Montre-moi un autre angle." if match["conflict"] else
                "Je vois quelque chose, mais je ne sais pas comment ça s’appelle. Peux-tu me montrer un autre angle ?"
            )
    else:
        reply = None
    query = None
    if reply is None:
        query = _recall_query(message, reformulation)
    vision = None
    if camera_active and (label or visual_question):
        vision = {"status": "multiple" if views else frame_status, "reason": frame_reason,
                  "frame_size": list(frame[:2]) if frame is not None and len(frame) >= 2 else None,
                  "regions": len(views) or int(outline is not None),
                  "recognition": recognition, "views_learned": 1 + len(other_views) if visual_lesson else 0}
    if _prepare:
        return reply, visual_lesson, other_views, vision
    stored = converse(
        workspace, key, message, vision=vision, live_reply=reply, live_query=query,
        live_identity=bool(visual_claim or (target and target.kind == "recent")) or not (written_visual or teaching or label or relation or side or target),
        teach_message=explicit and (not label or visual_lesson is not None),
        visual_lesson=visual_lesson, other_views=other_views, written_visual=written_visual,
        visual_reference=visual_reference,
        preview_digest=hashlib.sha256((previous_frame or b"") + frame).hexdigest() if written_visual and frame else None,
        live_preview=live_preview, immediate=immediate,
    )
    if camera_active and (label or visual_question):
        logging.getLogger("uvicorn.error").info(
            "Recipe vision result: phase=%s status=%s recognition=%s lesson=%s",
            "preview" if live_preview else "final", frame_status, recognition,
            "proposed" if visual_lesson and live_preview else
            "committed" if visual_lesson and stored.get("personal_learning") else
            "not_confirmed" if label else "none",
        )
    receipt = stored.get("vision") or {}
    return {**stored, "visual_learned": bool(receipt.get("views_learned") and stored["personal_learning"])}
