"""Local, supervised silhouette exercise using Chappie's existing learning functions."""
from contextlib import closing
from pathlib import Path
import sqlite3
import re

from accelerated_timing import connection_factory
from accelerated_recipe_environment import build_environment
from learning.language import advance_word, init_language_tables, normalize_word, record_heard_word
from learning.sensory import associate_word_with_observation, init_sensory_tables, record_observation
from learning.shape_memory import describe_mask, describe_surface, recognize_shape, teach_shape, _surface_valid
from world.world_model import init_world_tables, upsert_world_entity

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


def teach_visual(workspace: Path, label: str, mask: list[str], *, confirmed: bool, surface=None):
    if confirmed is not True:
        raise ValueError("Explicit visual confirmation required.")
    word = normalize_word(label)
    describe_mask(mask)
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
        if any(abs(shape["aspect"]/other["aspect"] - 1) < .045
               and sum(abs(x-y) for x,y in zip(shape["grid"], other["grid"])) < 40
               and sum(abs(x-y) for x,y in zip(surface[11:16], texture)) < 45
               for other, texture in descriptors):
            continue
        descriptors.append((shape, surface[11:16]))
        unique.append((mask, surface))
    return unique


def teach_visual_views(workspace: Path, label: str, frames, width, height, *, confirmed=False):
    """One supervised annotation, two to four distinct, usable perspectives.
    Nothing is persisted if any view is unusable or the lesson is cancelled
    before it is sent. No raw image enters the memory database.
    """
    if confirmed is not True or not 2 <= len(frames) <= 4:
        raise ValueError("Explicit multi-view confirmation required.")
    word = normalize_word(label)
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
    describe_mask(mask)
    if surface is not None and not _surface_valid(surface):
        raise ValueError("Invalid visual surface descriptor.")
    row = db.execute("SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
                     (OWNER, word)).fetchone()
    if row is None:
        record_heard_word(db, OWNER, word, evidence="Isolated visual lesson")
    if row is None or row["state"] == "heard":
        advance_word(db, OWNER, word, "imitated", evidence="Confirmed visual lesson")
    # This is the supervisor's annotation, not an analysis inferred
    # from transport bytes or a claim that the software knew the label.
    observation = record_observation(
        db, OWNER, "vision", word, "recipe_supervised_visual_annotation",
        metadata={"semantic_analysis_performed": True, "analysis_origin": "human_supervisor",
                  **({"surface_v1": surface[:11]} if surface is not None else {}),
                  **({"surface_v2": surface[:16]} if surface is not None and len(surface) >= 16 else {}),
                  **({"surface_v3": surface} if surface is not None and len(surface) in (25, 26) else {})},
    )
    associate_word_with_observation(db, OWNER, word, observation["observation_id"],
                                   "Object explicitly named and confirmed by the supervisor")
    if not db.execute("SELECT 1 FROM world_entities WHERE id=? AND user_id=?",
                      ("object:" + word, OWNER)).fetchone():
        upsert_world_entity(db, OWNER, "object:" + word, "object",
                            {"label": word}, "confirmed")
    receipt = teach_shape(db, OWNER, word, mask, "Confirmed recipe silhouette", approved=True)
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
        r"(?:[çc]a(?:(?:,\s*|\s+)(?:c'est|ce sont|[çc]a\s+s'appelle)|\s+s'appelle)|ceci (?:est|s'appelle)|ce sont|c'est)"
        r"\s+(?:(?:une?|des|les|le|la)\s+)?([^\W\d_]+(?:-[^\W\d_]+)*)"
        r"(?=[.!]|$)"
    )
    candidates = list(re.finditer(rf"(?:^|[.!]\s*){pattern}", phrase))
    if len(candidates) != 1:
        return None
    label = candidates[0][1]
    if label in {"un", "une", "le", "la", "des", "les", "de", "du", "mon", "ma", "mes",
                 "ce", "cette", "peut-être", "probablement", "oui", "bien", "vrai", "faux", "pas", "non", "rien", "personne", "ça", "ceci"} or len(label) > 80:
        return None
    return normalize_word(label)



def recall_visual(workspace: Path, mask: list[str], surface=None):
    return recall_views(workspace, [(mask, surface)])[0]


def recall_views(workspace, views):
    """Use one read-only snapshot for every region of the same scene."""
    with closing(sqlite3.connect(_database(workspace).as_uri() + "?mode=ro", uri=True, factory=connection_factory())) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        # A fresh workspace, including one with only a textual lesson, is unknown.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='word_visual_associations'").fetchone():
            return [dict(UNKNOWN) for _ in views]
        return [recognize_shape(db, OWNER, mask, surface=surface) for mask, surface in views]
