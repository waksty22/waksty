"""Local, supervised silhouette exercise using Chappie's existing learning functions."""
from contextlib import closing
from pathlib import Path
import sqlite3
import re

from accelerated_timing import connection_factory
from accelerated_recipe_environment import build_environment
from learning.language import init_language_tables, normalize_word
from learning.sensory import init_sensory_tables
from learning.shape_memory import SOURCE, validate_mask, describe_mask, describe_surface, recognize_shape, teach_view, _surface_valid
from world.world_model import init_world_tables

OWNER = "creator"
UNKNOWN = {"candidate": None, "observation_id": None, "conflict": False,
           "requires_confirmation": True, "read_only": True}


# Re-export the shared perception API for existing chat, camera and Live callers.
from learning.visual_perception import (
    UnusableSilhouette, silhouette, separated_views, perceive,
)


def _database(workspace: Path) -> Path:
    return Path(build_environment(workspace, {})["CHAPPIE_SQLITE_PATH"])


from accelerated_teaching_memory import initialize_teaching_memory, learn_once


# Keep the single-token vocabulary contract with an explicit compound noun.
COLOURS = ("rouge|bleu|bleue|vert|verte|jaune|orange|violet|violette|rose|"
           "blanc|blanche|noir|noire|gris|grise|brun|brune|marron|beige|turquoise")
_NOUN = r"[^\W\d_]+(?:-[^\W\d_]+)*"
_COMPOUND = rf"{_NOUN} (?:de|à|en) {_NOUN}"


def object_label(label):
    if isinstance(label, str) and re.fullmatch(_COMPOUND, label.strip(), re.I):
        label = label.strip().replace(" ", "-")
    return normalize_word(label)


def teach_visual(workspace: Path, label: str, mask: list[str], *, confirmed: bool, surface=None):
    if confirmed is not True:
        raise ValueError("Explicit visual confirmation required.")
    word = object_label(label)
    validate_mask(mask)
    with closing(sqlite3.connect(_database(workspace))) as db:
        db.row_factory = sqlite3.Row
        init_language_tables(db)
        init_sensory_tables(db)
        init_world_tables(db)
        initialize_teaching_memory(db)
        db.commit()
        with db:
            db.execute("BEGIN IMMEDIATE")
            return teach_visual_in_transaction(db, word, mask, surface)


def distinct_views(views):
    """Deduplicate translations and minor jitter. Reject unrelated colour evidence."""
    unique = []
    descriptors = []
    for mask, surface in views:
        if not _surface_valid(surface) or len(surface) < 16:
            raise UnusableSilhouette("invalid_surface")
        if unique:
            reference = unique[0][1]
            if (max(abs(a-b) for a,b in zip(reference[:3], surface[:3])) > 65
                    and sum(abs(a-b) for a,b in zip(reference[4:11], surface[4:11])) > 180):
                raise UnusableSilhouette("inconsistent_views")
        shape = describe_mask(mask)
        if any(max(shape["aspect"]/other["aspect"], other["aspect"]/shape["aspect"]) < 1.045
               and sum(abs(x-y) for x,y in zip(shape["grid"], other["grid"])) < 40
               and sum(abs(x-y) for x,y in zip(surface[11:16], texture)) < 45
               and sum(abs(x-y) for x,y in zip(surface[4:11], hues)) < 45
               for other, texture, hues in descriptors):
            continue
        descriptors.append((shape, surface[11:16], surface[4:11]))
        unique.append((mask, surface))
    return unique


def teach_visual_views(workspace: Path, label: str, frames, width, height, *, confirmed=False):
    """One supervised annotation, two to four distinct, usable perspectives.
    Nothing is persisted if any view is unusable or the lesson is cancelled
    before it is sent. No raw image enters the memory database.
    """
    if confirmed is not True or not 2 <= len(frames) <= 4:
        raise ValueError("Explicit multi-view confirmation required.")
    word = object_label(label)
    views = [perceive(frame,width,height) for frame in frames]
    unique = distinct_views(views)
    if len(unique) < 2:
        raise UnusableSilhouette("same_view")
    with closing(sqlite3.connect(_database(workspace))) as db:
        db.row_factory = sqlite3.Row
        init_language_tables(db)
        init_sensory_tables(db)
        init_world_tables(db)
        initialize_teaching_memory(db)
        db.commit()
        with db:
            db.execute("BEGIN IMMEDIATE")
            receipts = [teach_visual_in_transaction(db,word,mask,surface,keep_note=False)
                        for mask,surface in unique]
            statement = f"Cet objet montré s’appelle {word}."
            learn_once(db,user_message=statement,literal_excerpt=statement,
                       channel="camera",teaching_intent=True)
            return {**receipts[-1],"views_learned":len(receipts)}


def teach_visual_in_transaction(db, word, mask, surface=None, *, keep_note=True):
    """Attach the user's label and contour in the caller's transaction."""
    word = normalize_word(word)
    receipt = teach_view(db, OWNER, word, mask, surface,
                         "Confirmed recipe silhouette", approved=True, accelerated=True)
    label_statement = f"Cet objet montré s’appelle {word}."
    if keep_note:
        learn_once(db, user_message=label_statement, literal_excerpt=label_statement,
                   channel="camera", teaching_intent=True)
    return {"learned": True, "word": word, "observation_id": receipt["observation_id"]}


def spoken_object_label(transcript):
    """Recognize an explicit name given by the user, not the model or the image."""
    phrase = transcript.strip().casefold().replace("’","'")
    # Accept an explicit declarative visual annotation, never a question.
    if "?" not in phrase:
        phrase = re.sub(r"^ce que tu vois\s+est\s+", "c'est ", phrase)
    if re.search(r"[?…]|\.\.|\b(?:non|erreur|peut-être|probablement|incertain|pas|plutôt|ou)\b", phrase):
        return None
    pattern = (
        r"(?:[çc]a(?:(?:,\s*|\s+)(?:c'est|ce sont|[çc]a\s+s'appelle)|\s+s'appelle)|(?:ceci|cela|cet objet) (?:est|s'appelle)|ce sont|c'est)"
        rf"\s+(?:(?:une?|des|les|le|la)\s+)?({_COMPOUND}|{_NOUN})"
        r"(?=[.!]|$)"
    )
    candidates = list(re.finditer(rf"(?:^|[.!]\s*){pattern}", phrase))
    if len(candidates) != 1:
        return None
    label = candidates[0][1]
    if re.match(r"^(?:cet objet|cela) est ", phrase) and not re.match(
        r"^(?:cet objet|cela) est (?:un|une|le|la) ", phrase
    ):
        return None
    if re.fullmatch(COLOURS,label) and not re.search(
            r"(?:s'appelle|une?|des|les|le|la)\s+"+re.escape(label)+r"[.!]?$",phrase):
        # Bare colour predicates describe properties, not visual names.
        return None
    if label in {"un", "une", "le", "la", "des", "les", "de", "du", "mon", "ma", "mes",
                 "ce", "cette", "peut-être", "probablement", "oui", "bien", "vrai", "faux", "pas", "non", "rien", "personne", "ça", "ceci"} or len(label) > 80:
        return None
    if any(token in {"un","une","du","le","la","de","à","en","et","des","les","mon","ma","mes","ce","cette"} for token in (label.split()[0],label.split()[-1])):
        return None
    return object_label(label)



def recall_visual(workspace: Path, mask: list[str], surface=None):
    return recall_views(workspace, [(mask, surface)])[0]


def recall_views(workspace, views):
    """Use one read-only snapshot for every region of the same scene."""
    views = list(views)
    for mask, surface in views:
        validate_mask(mask)
        if surface is not None and not _surface_valid(surface):
            raise ValueError("Invalid visual surface descriptor.")
    with closing(sqlite3.connect(_database(workspace).as_uri() + "?mode=ro", uri=True, factory=connection_factory())) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        # A fresh workspace, including one with only a textual lesson, is unknown.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='word_visual_associations'").fetchone():
            return [dict(UNKNOWN) for _ in views]
        return [recognize_shape(db, OWNER, mask, surface=surface) for mask, surface in views]


_REFERENCE_LINK = """
        FROM sensory_observations s
        JOIN word_visual_associations a ON a.user_id=s.user_id AND a.word=s.content
        AND a.observation_id=CASE WHEN json_valid(s.metadata_json)
            THEN json_extract(s.metadata_json,'$.visual_id') END
        JOIN sensory_observations v ON v.user_id=a.user_id AND v.observation_id=a.observation_id
        WHERE s.user_id=? AND s.modality='vision' AND s.source=?
          AND v.source='recipe_supervised_visual_annotation' AND v.modality='vision'
"""


def visual_references(db, query):
    """Offer individual active views for withdrawal, without returning features."""
    return [dict(row) for row in db.execute("""
        SELECT s.observation_id AS id, a.word, s.created_at
        """ + _REFERENCE_LINK + """
        ORDER BY s.content=? DESC,s.created_at DESC,s.observation_id DESC LIMIT 100
    """,(OWNER,SOURCE,query.strip().replace(" ","-").casefold()))]


def forget_view(db, reference):
    """Remove only a matched descriptor and its own recipe annotation."""
    db.execute("PRAGMA secure_delete=ON")
    db.execute("BEGIN IMMEDIATE")
    pair = db.execute("SELECT v.observation_id " + _REFERENCE_LINK + " AND s.observation_id=?",
                      (OWNER, SOURCE, reference)).fetchone()
    if not pair:
        return False
    db.execute("DELETE FROM sensory_observations WHERE user_id=? AND observation_id IN (?,?)",
               (OWNER,reference,pair[0]))
    return True


def recall_scene(workspace, views, rgba, width, height):
    from learning.visual_perception import fragment_proposal
    proposal = fragment_proposal(views, rgba, width, height)
    results = recall_views(workspace, [*views, proposal] if proposal else views)
    regions = results[:len(views)]
    scene = {"regions": regions}
    if proposal and not any(r["candidate"] or r["conflict"] for r in regions):
        match = results[-1]
        if match["candidate"] and not match["conflict"]:
            scene["fragment_candidate"] = match["candidate"]
    return scene


def visual_inventory(db, *, day=None, label=None):
    """Count only live views, including manual lessons without a chat turn."""
    return db.execute(
        "SELECT a.word, COUNT(DISTINCT s.observation_id) " + _REFERENCE_LINK + """
        AND length(trim(a.evidence)) > 0 AND (? IS NULL OR a.word=?)
        AND (? IS NULL OR date(s.created_at)=date('now',?))
        GROUP BY a.word ORDER BY MAX(s.created_at) DESC, a.word LIMIT 21""",
        (OWNER, SOURCE, label, label, day, day),
    ).fetchall()
