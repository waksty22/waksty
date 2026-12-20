"""Small offline recognizer for segmented silhouettes, never identity proof."""
from .perception_fusion import observation_digest, observation_session
from .object_learning import _require_known_object
from .sensory import _load_strict_metadata, _require_user_id, record_observation

SOURCE = "supervised_silhouette_v1"


def describe_mask(mask):
    """Project one binary silhouette onto an 8 by 8 grid after cropping padding."""
    if (not isinstance(mask, list) or not 4 <= len(mask) <= 128
            or not isinstance(mask[0], str) or not 4 <= len(mask[0]) <= 128
            or any(not isinstance(row, str) or len(row) != len(mask[0])
                   or set(row) - {"0", "1"} for row in mask)):
        raise ValueError("Masque binaire rectangulaire requis.")
    points = [(x, y) for y, row in enumerate(mask) for x, bit in enumerate(row) if bit == "1"]
    if len(points) < 12:
        raise ValueError("Silhouette trop petite.")
    left, top = map(min, zip(*points))
    right, bottom = map(max, zip(*points))
    width, height = right - left + 1, bottom - top + 1
    if min(width, height) < 4:
        raise ValueError("Silhouette trop étroite.")
    # Sample sixteen subpixels per cell. Discard size and offset, preserve
    # aspect ratio so a long bar cannot match a square.
    grid = []
    for row in range(8):
        for col in range(8):
            grid.append(sum(
                mask[top + (row*8 + dy)*height // 64][left + (col*8 + dx)*width // 64] == "1"
                for dy in (1, 3, 5, 7) for dx in (1, 3, 5, 7)
            ))
    return {"aspect": width / height, "grid": grid}


def teach_shape(db, user_id, word, mask, evidence, *, approved=False):
    """An example can only refine an object the owner has already validated."""
    if (approved is not True or not isinstance(evidence, str) or not evidence.strip()
            or len(evidence) > 500):
        raise ValueError("Validation et preuve de reconnaissance requises.")
    word, object_id = _require_known_object(db, user_id, word)
    original = db.execute(
        """SELECT o.*,a.evidence FROM word_visual_associations a
           JOIN sensory_observations o ON o.observation_id=a.observation_id AND o.user_id=a.user_id
           WHERE a.user_id=? AND a.word=? AND o.modality='vision'
           ORDER BY a.id DESC LIMIT 1""", (_require_user_id(user_id), word),
    ).fetchone()
    if not original or not isinstance(original["evidence"], str) or not original["evidence"].strip():
        raise ValueError("Association visuelle sans preuve.")
    observation_session(original)
    descriptor = describe_mask(mask)
    return record_observation(
        db, user_id, "vision", word, SOURCE, confidence=0.0,
        metadata={**descriptor, "object_id": object_id, "evidence": evidence.strip(),
                  "visual_id": original["observation_id"], "visual_sha256": observation_digest(original),
                  "supervisor_approved": True, "semantic_analysis_performed": False},
    )


def _similar(first, second, *, supported=False):
    ratio, grid = second.get("aspect"), second.get("grid")
    if (type(ratio) not in (int, float) or not 1/32 <= ratio <= 32
            or not isinstance(grid, list) or len(grid) != 64
            or any(type(value) is not int or not 0 <= value <= 16 for value in grid)):
        return False
    # Allow mild foreshortening only with independent surface evidence.
    limit = 1.24 if supported else 1.12
    def matches(candidate):
        union = sum(max(a, b) for a, b in zip(first["grid"], candidate))
        overlap = sum(min(a, b) for a, b in zip(first["grid"], candidate))
        return union > 0 and overlap / union >= (0.85 if supported else 0.90)
    if max(first["aspect"], ratio) <= limit * min(first["aspect"], ratio):
        if matches(grid) or matches(grid[::-1]):
            return True
    # A quarter turn also inverts the aspect ratio. Keep the same overlap gate.
    if max(first["aspect"], 1/ratio) <= limit * min(first["aspect"], 1/ratio):
        rotated = [grid[(7-x)*8+y] for y in range(8) for x in range(8)]
        return matches(rotated) or matches(rotated[::-1])
    return False


def describe_surface(mask, rgba):
    """Foreground chromaticity and local contrast. Never retain pixels."""
    if len(rgba) != len(mask) * len(mask[0]) * 4:
        raise ValueError("Invalid surface dimensions")
    width = len(mask[0])
    sums = [0, 0, 0]
    edges = pairs = pixels = 0
    colours = [0] * 7
    above = [None] * width
    for y, row in enumerate(mask):
        prior = None
        for x, bit in enumerate(row):
            if bit != "1":
                prior = above[x] = None
                continue
            offset = 4 * (y * width + x)
            rgb = rgba[offset:offset+3]
            intensity = sum(rgb)
            for i, value in enumerate(rgb):
                sums[i] += value
            pixels += 1
            lo, hi = min(rgb), max(rgb)
            if hi < 25 or hi - lo < 0.2 * hi:
                colours[6] += 1
            else:
                # Dominant primary or secondary, independent of global gain.
                secondary = intensity - lo - hi
                group = rgb.index(hi) if secondary - lo < (hi - lo) / 2 else 3 + rgb.index(lo)
                colours[group] += 1
            for neighbor in (prior, above[x]):
                if neighbor is not None:
                    pairs += 1
                    edges += abs(intensity - neighbor) > max(45, (intensity + neighbor) * .17)
            prior = above[x] = intensity
    total = sum(sums)
    if not pixels:
        raise ValueError("Empty surface")
    # Darkness makes hue unreliable. Preserve that uncertainty.
    rgb = [round(255 * v/total) for v in sums] if total > 60*pixels else [85]*3
    return rgb + [round(255 * edges / max(1, pairs))] + [round(255*c/pixels) for c in colours]


def _compatible_surface(current, original):
    # Old supervised contours have no colour evidence. A surface can veto
    # a proposed match, never authorize one on its own.
    if current is None or original is None:
        return True
    if any(not isinstance(v, list) or len(v) not in (4, 11) or
           any(type(n) is not int or not 0 <= n <= 255 for n in v)
           for v in (current, original)):
        return False
    if len(current) == len(original) == 11:
        if any(abs(sum(v[4:])-255) > 3 for v in (current, original)):
            return False
        if sum(abs(a-b) for a,b in zip(current[4:], original[4:])) > 105:
            return False
        if abs(current[3]-original[3]) > 50:
            return False
    return (max(abs(current[i]-original[i]) for i in range(3)) <= 55
            and abs(current[3]-original[3]) <= 90)


def recognize_shape(db, user_id, mask, *, surface=None):
    """Only propose a word. An unknown or ambiguous shape never changes knowledge."""
    owner = _require_user_id(user_id)
    descriptor = describe_mask(mask)
    result = {"candidate": None, "observation_id": None, "conflict": False,
              "requires_confirmation": True, "read_only": True}
    after = ""
    while True:
        rows = db.execute(
            """SELECT s.observation_id AS lesson_id,s.content AS word,
                      s.metadata_json AS descriptor,original.*,a.evidence AS visual_evidence
               FROM sensory_observations s
               JOIN personal_vocabulary v ON v.user_id=s.user_id AND v.word=s.content
               JOIN world_entities e ON e.user_id=s.user_id AND e.id='object:' || s.content
               JOIN word_visual_associations a ON a.user_id=s.user_id AND a.word=s.content
                 AND a.observation_id=CASE WHEN json_valid(s.metadata_json)
                     THEN json_extract(s.metadata_json,'$.visual_id') END
               JOIN sensory_observations original
                 ON a.observation_id=original.observation_id AND a.user_id=original.user_id
               WHERE s.user_id=? AND s.modality='vision' AND s.source=? AND s.observation_id>?
                 AND v.state IN ('recognized','understood','usable') AND e.entity_type='object'
                 AND original.modality='vision' AND original.source<>s.source
               ORDER BY s.observation_id LIMIT 100""", (owner, SOURCE, after),
        ).fetchall()
        for row in rows:
            try:
                meta = _load_strict_metadata(row["descriptor"])
                observation_session(row)
                digest = observation_digest(row)
                source = _load_strict_metadata(row["metadata_json"])
            except (TypeError, ValueError):
                continue
            word = row["word"]
            original = source.get("surface_v1")
            if not _compatible_surface(surface, original):
                continue
            supported = (surface is not None and original is not None
                         and len(surface) == len(original) == 11
                         and max(surface[4:10]) > 100
                         and max(abs(a-b) for a,b in zip(surface, original)) <= 20)
            if (not isinstance(word, str) or not word.strip() or len(word) > 80
                    or not isinstance(row["visual_evidence"], str) or not row["visual_evidence"].strip()
                    or meta.get("visual_id") != row["observation_id"]
                    or meta.get("visual_sha256") != digest
                    or meta.get("object_id") != "object:" + word
                    or meta.get("supervisor_approved") is not True
                    or not isinstance(meta.get("evidence"), str) or not meta["evidence"].strip()
                    or not _similar(descriptor, meta, supported=supported)):
                continue
            if result["candidate"] and word != result["candidate"]:
                return dict(result, conflict=True, candidate=None, observation_id=None)
            result.update(candidate=word, observation_id=row["lesson_id"])
        if len(rows) < 100:
            return result
        after = rows[-1]["lesson_id"]
