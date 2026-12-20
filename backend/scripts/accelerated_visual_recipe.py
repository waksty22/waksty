"""Local, supervised silhouette exercise using Chappie's existing learning functions."""
from contextlib import closing
from pathlib import Path
import sqlite3
import re

from accelerated_timing import connection_factory
from accelerated_recipe_environment import build_environment
from learning.language import advance_word, init_language_tables, normalize_word, record_heard_word
from learning.sensory import associate_word_with_observation, init_sensory_tables, record_observation
from learning.shape_memory import describe_mask, describe_surface, recognize_shape, teach_shape
from world.world_model import init_world_tables, upsert_world_entity

OWNER = "creator"
UNKNOWN = {"candidate": None, "observation_id": None, "conflict": False,
           "requires_confirmation": True, "read_only": True}


class UnusableSilhouette(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _matte(rgba: bytes, width: int, height: int) -> list[str]:
    """Segment one contrasting object against a matte, uniform border."""
    if not (8 <= width <= 128 and 8 <= height <= 128 and len(rgba) == width * height * 4):
        raise UnusableSilhouette("invalid_frame")
    def rgb(x, y):
        start = (y * width + x) * 4
        return rgba[start:start + 3]
    border = (
        [(x, y) for x in range(width) for y in (0, height - 1)]
        + [(x, y) for y in range(1, height - 1) for x in (0, width - 1)]
    )
    from statistics import median
    samples = [rgb(x, y) for x, y in border]
    background = tuple(median(sample[i] for sample in samples) for i in range(3))
    def distance(x, y):
        return max(abs(a - b) for a, b in zip(rgb(x, y), background))
    if sum(distance(x, y) > 24 for x, y in border) > max(1, len(border) // 20):
        raise UnusableSilhouette("busy_border")
    mask = ["".join("1" if distance(x, y) >= 55 else "0" for x in range(width))
            for y in range(height)]
    points = {(x, y) for y, row in enumerate(mask) for x, bit in enumerate(row) if bit == "1"}
    if not points:
        raise UnusableSilhouette("low_contrast")
    if len(points) > width * height * .8:
        raise UnusableSilhouette("object_too_large")
    return mask


def _uniform_silhouette(rgba, width, height):
    mask = _matte(rgba, width, height)
    points = {(x, y) for y, row in enumerate(mask) for x, bit in enumerate(row) if bit == "1"}
    visited = set()
    queue = [next(iter(points))]
    visited.add(queue[0])
    while queue:
        x, y = queue.pop()
        for point in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if point in points and point not in visited:
                visited.add(point)
                queue.append(point)
    if len(visited) != len(points):
        raise UnusableSilhouette("multiple_shapes")
    try:
        describe_mask(mask)
    except ValueError:
        raise UnusableSilhouette("object_too_small") from None
    return mask



def separated_views(rgba, width, height):
    """Two to four detached objects on a plain background, from left to right."""
    import cv2
    import numpy as np
    mask = _matte(rgba, width, height)
    binary = np.frombuffer("".join(mask).encode(), np.uint8).reshape(height, width) - 48
    count, labels, stats, centers = cv2.connectedComponentsWithStats(binary)
    indices = [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= max(24, width*height*.02)]
    if not 2 <= len(indices) <= 4:
        return []
    views = []
    for i in sorted(indices, key=lambda i: centers[i, 0]):
        x, y, w, h, _ = stats[i]
        if x == 0 or y == 0 or x+w == width or y+h == height or min(w,h) < 5:
            return []
        rows = [bytes(row).decode("ascii") for row in (labels == i).astype(np.uint8)+48]
        views.append((rows, describe_surface(rows, rgba)))
    return views


def silhouette(rgba: bytes, width: int, height: int) -> list[str]:
    """Keep the exact uniform-background path; try conservative foreground segmentation otherwise."""
    try:
        return _uniform_silhouette(rgba, width, height)
    except UnusableSilhouette as exc:
        if exc.reason not in {"busy_border", "multiple_shapes", "low_contrast"}:
            raise
        original_reason = exc.reason
    import cv2
    import numpy as np
    if original_reason == "multiple_shapes" and separated_views(rgba, width, height):
        raise UnusableSilhouette(original_reason)
    if min(width, height) < 24:
        raise UnusableSilhouette(original_reason)
    image = np.frombuffer(rgba, dtype=np.uint8).reshape(height, width, 4)
    image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
    margin = max(2, min(width, height) // 10)
    labels = np.zeros((height, width), dtype=np.uint8)
    try:
        cv2.grabCut(image, labels, (margin, margin, width - 2*margin, height - 2*margin),
                    np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64),
                    3, cv2.GC_INIT_WITH_RECT)
    except cv2.error:
        raise UnusableSilhouette(original_reason) from None
    foreground = np.isin(labels, [cv2.GC_FGD, cv2.GC_PR_FGD]).astype(np.uint8)
    count, components, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
    areas = sorted(((int(stats[i, cv2.CC_STAT_AREA]), i) for i in range(1, count)), reverse=True)
    if not areas:
        raise UnusableSilhouette(original_reason)
    area, index = areas[0]
    if not .03 <= area / (width * height) <= .65 or sum(a for a, _ in areas[1:]) > area * .15:
        raise UnusableSilhouette(original_reason)
    selected = components == index
    if not selected[height//3:2*height//3, width//3:2*width//3].any():
        raise UnusableSilhouette(original_reason)
    mask = ["".join("1" if bit else "0" for bit in row) for row in selected]
    try:
        describe_mask(mask)
    except ValueError:
        raise UnusableSilhouette(original_reason) from None
    return mask


def perceive(rgba, width, height):
    mask = silhouette(rgba, width, height)
    return mask, describe_surface(mask, rgba)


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


def teach_visual_in_transaction(db, word, mask, surface=None, *, keep_note=True):
    """Attach the user's label and contour in the caller's transaction."""
    word = normalize_word(word)
    describe_mask(mask)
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
                  **({"surface_v1": surface} if surface is not None else {})},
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
    if "?" in phrase:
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
    if label in {"pas", "non", "rien", "personne", "ça", "ceci"} or len(label) > 80:
        return None
    return normalize_word(label)



def recall_visual(workspace: Path, mask: list[str], surface=None):
    with closing(sqlite3.connect(_database(workspace).as_uri() + "?mode=ro", uri=True, factory=connection_factory())) as db:
        db.row_factory = sqlite3.Row
        # A fresh workspace, including one with only a textual lesson, is unknown.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='word_visual_associations'").fetchone():
            return dict(UNKNOWN)
        return recognize_shape(db, OWNER, mask, surface=surface)
