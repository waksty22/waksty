"""Small offline recognizer for segmented silhouettes, never identity proof."""
from math import atan2, cos, sin, sqrt, floor
from .perception_fusion import observation_digest, observation_session
from .object_learning import _require_known_object
from .sensory import _load_strict_metadata, _require_user_id, record_observation

from .visual_alignment import SIZE as MARKED_SIZE

FINE_SIZE = MARKED_SIZE + 5
SOURCE = "supervised_silhouette_v1"


def validate_mask(mask):
    """Check all geometry constraints without computing the feature grids."""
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
    return points, left, top, width, height


def describe_mask(mask):
    """Project one binary silhouette onto an 8 by 8 grid after cropping padding."""
    points, left, top, width, height = validate_mask(mask)
    # Sample sixteen subpixels per cell. Discard size and offset, preserve
    # aspect ratio so a long bar cannot match a square.
    grid = []
    for row in range(8):
        for col in range(8):
            grid.append(sum(
                mask[top + (row*8 + dy)*height // 64][left + (col*8 + dx)*width // 64] == "1"
                for dy in (1, 3, 5, 7) for dx in (1, 3, 5, 7)
            ))
    descriptor = {"aspect": width / height, "grid": grid}
    # A principal axis is stable only for sufficiently elongated silhouettes.
    # Preserve the old view descriptor for small or nearly symmetric objects.
    aligned = _axis_descriptor(mask, points)
    if aligned is not None:
        descriptor["axis_v2"] = aligned
    if len(points) >= 300:
        affine = _affine_descriptor(mask)
        if affine:
            descriptor["affine_v1"] = affine
    return descriptor


def _affine_descriptor(mask):
    """Whiten the foreground. Its third moment fixes the remaining rotation.

    Only asymmetric, well-sampled shapes can supply this extra view. Never
    reflect a mask or infer hidden parts. Older templates stay usable.
    """
    try:
        import numpy as np
    except ImportError:
        return None
    bits = np.frombuffer("".join(mask).encode("ascii"), np.uint8)
    y, x = np.where(bits.reshape(len(mask), -1) == 49)
    points = np.column_stack((x - x.mean(), y - y.mean()))
    values, axes = np.linalg.eigh(points.T @ points / len(points))
    if values[0] < 9 or values[1] > 25 * values[0]:
        return None
    if np.linalg.det(axes) < 0:
        axes[:, 0] *= -1
    z = points @ axes / np.sqrt(values)
    skew = ((z * z).sum(axis=1) @ z) / len(z)
    magnitude = np.linalg.norm(skew)
    if magnitude < .10:
        return None
    a, b = skew / magnitude
    cells = np.floor((z @ np.array([[a, -b], [b, a]])) * 3 + 9).astype(int)
    if cells.min() < 0 or cells.max() >= 18:
        return None
    counts = np.bincount(cells[:, 0] * 18 + cells[:, 1], minlength=324)
    return {"ratio": sqrt(values[1] / values[0]),
            "mass": np.rint(counts * (4096 / len(z))).astype(int).tolist()}


def _same_affine(first, second):
    if not isinstance(first, dict) or not isinstance(second, dict):
        return False
    ratio = second.get("ratio")
    mass = second.get("mass")
    if (type(ratio) not in (int, float) or not 1 <= ratio <= 5
            or max(first["ratio"], ratio) > 1.65 * min(first["ratio"], ratio)
            or not isinstance(mass, list) or len(mass) != 324
            or any(type(v) is not int or not 0 <= v <= 4096 for v in mass)
            or abs(sum(mass) - 4096) > 128):
        return False
    shared = sum(min(a, b) for a, b in zip(first["mass"], mass))
    return shared >= .90 * (sum(first["mass"]) + sum(mass) - shared)


def _axis_descriptor(mask, points):
    n = len(points)
    if n < 80:
        return None
    cx = sum(x for x, _ in points) / n
    cy = sum(y for _, y in points) / n
    xx = sum((x-cx)**2 for x, _ in points) / n
    yy = sum((y-cy)**2 for _, y in points) / n
    xy = sum((x-cx)*(y-cy) for x, y in points) / n
    separation = sqrt((xx-yy)**2 + 4*xy*xy)
    if separation < .25*(xx+yy):
        return None
    angle = .5*atan2(2*xy, xx-yy)
    c, s = cos(angle), sin(angle)
    u = [c*(x-cx)+s*(y-cy) for x,y in points]
    v = [-s*(x-cx)+c*(y-cy) for x,y in points]
    pad = (abs(c)+abs(s))/2
    left, top = min(u)-pad, min(v)-pad
    width, height = max(u)+pad-left, max(v)+pad-top
    if min(width,height) < 6:
        return None
    grid = []
    for row in range(8):
        for col in range(8):
            count = 0
            for dy in (1,3,5,7):
                for dx in (1,3,5,7):
                    a = left + (col*8+dx)*width/64
                    b = top + (row*8+dy)*height/64
                    x = floor(cx+c*a-s*b+.5)
                    y = floor(cy+s*a+c*b+.5)
                    count += (0 <= y < len(mask) and 0 <= x < len(mask[0])
                              and mask[y][x] == "1")
            grid.append(count)
    return {"aspect": width/height, "grid": grid}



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


def _similar(first, second, *, supported=False, aligned=False):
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
        if matches(rotated) or matches(rotated[::-1]):
            return True
    # Alignment alone is not evidence of identity. Require independent,
    # detailed appearance agreement and retain a strict overlap gate.
    if aligned and isinstance(first.get("axis_v2"), dict) and isinstance(second.get("axis_v2"), dict):
        if _similar(first["axis_v2"], second["axis_v2"]):
            return True
    return aligned and _same_affine(first.get("affine_v1"), second.get("affine_v1"))


def describe_surface(mask, rgba):
    """Foreground chromaticity and local contrast. Never retain pixels."""
    if len(rgba) != len(mask) * len(mask[0]) * 4:
        raise ValueError("Invalid surface dimensions")
    import numpy as np

    fg = np.frombuffer("".join(mask).encode(), np.uint8).reshape(len(mask), -1) == 49
    pixels = int(fg.sum())
    if not pixels:
        raise ValueError("Empty surface")
    rgb = np.frombuffer(rgba, np.uint8).reshape(*fg.shape, 4)[:, :, :3]
    samples = rgb[fg].astype(np.int32)
    sums = samples.sum(axis=0)
    total = sums.sum()
    lo, hi = samples.min(axis=1), samples.max(axis=1)
    groups = np.where(
        samples.sum(axis=1) - hi - lo - lo < (hi - lo) / 2,
        samples.argmax(axis=1),
        3 + samples.argmin(axis=1),
    )
    groups[(hi < 25) | (hi - lo < 0.2 * hi)] = 6
    colours = np.bincount(groups, minlength=7)
    edges = pairs = 0
    intensity = rgb.sum(axis=2, dtype=np.int32)
    for plane, valid in ((intensity, fg), (intensity.T, fg.T)):
        neighbors = valid[1:] & valid[:-1]
        pairs += int(neighbors.sum())
        threshold = np.maximum(45, (plane[1:] + plane[:-1]) * 0.17)
        edges += int((neighbors & (np.abs(plane[1:] - plane[:-1]) > threshold)).sum())
    chroma = (
        np.rint(255 * sums / total).astype(int).tolist()
        if total > 60 * pixels
        else [85] * 3
    )
    legacy = (
        chroma
        + [round(255 * edges / max(1, pairs))]
        + np.rint(255 * colours / pixels).astype(int).tolist()
    )
    radial = _radial_contrast(mask, rgba)
    # On a resolved, marked surface, use finer sampling to avoid aliasing
    # narrow engravings into the surrounding material when the camera rolls.
    standard = legacy + _texture_histogram(fg, intensity, 32) + radial
    if len(standard) == MARKED_SIZE:
        return standard + _texture_histogram(fg, intensity, 48)
    return standard


def _radial_contrast(mask, rgba):
    """Where are the markings? Three rotation-invariant regions, no retained pixels.

    Relative channel means cancel uniform exposure changes. Use neutral values
    for poorly sampled regions, e.g. the centre of a ring.
    """
    import numpy as np
    y, x = np.nonzero(np.frombuffer("".join(mask).encode(), dtype=np.uint8)
                      .reshape(len(mask), -1) == ord("1"))
    radius2 = (x-x.mean())**2 + (y-y.mean())**2
    rings = np.digitize(radius2, [0.42*radius2.mean(), 1.24*radius2.mean()])
    samples = np.frombuffer(rgba, dtype=np.uint8).reshape(len(mask), -1, 4)[y, x, :3]
    mean = samples.mean(axis=0)
    result = []
    for i in range(3):
        part = samples[rings == i]
        if len(part) < max(10, len(samples)*.04):
            result.extend([128]*3)
        else:
            contrast = (part.mean(axis=0) - mean) / max(30, mean.mean())
            result.extend(np.clip(np.rint(128+100*contrast), 0, 255).astype(int).tolist())
    # Rotation/translation invariant spread of a contrasting secondary marking.
    # Never use this feature to make a positive match, only to veto one.
    spread = 255
    if len(samples) >= 320 and radius2.mean() > 0:
        rgb = samples.astype(np.float32)
        chroma = rgb / np.maximum(60, rgb.sum(axis=1, keepdims=True))
        mark = np.abs(chroma - chroma.mean(axis=0)).max(axis=1) > .27
        if .06 <= mark.mean() <= .30:
            spread = min(254, round(100*((x[mark].var()+y[mark].var())/radius2.mean())**.5))
    from .visual_alignment import marker_grid
    return result + [_stroke_density(mask, rgba, x, y, mean.mean()), spread] + marker_grid(x,y,samples)


def _stroke_density(mask, rgba, x, y, intensity):
    """Count thin contrasting markings with similar material on both sides.

    Use a radius relative to the object rather than the frame. The sentinel
    255 means unobservable, e.g. a distant view lacking fine detail.
    """
    import numpy as np
    span = int(max(np.ptp(x), np.ptp(y)))
    if span < 56 or intensity < 30:
        return 255
    rgb = np.frombuffer(rgba, np.uint8).reshape(len(mask), -1, 4)[:, :, :3].astype(np.int16)
    inside = np.zeros(rgb.shape[:2], dtype=bool)
    inside[y, x] = True
    radius = round(span * .035)
    diagonal = round(radius * .707)
    marked = np.zeros_like(inside)
    for dx, dy in ((0, radius), (radius, 0), (diagonal, diagonal), (-diagonal, diagonal)):
        centre = np.s_[dy:len(mask)-dy, abs(dx):len(mask[0])-abs(dx)]
        if min(inside[centre].shape) == 0:
            continue
        left = np.s_[: len(mask) - 2 * dy, abs(dx) - dx : len(mask[0]) - abs(dx) - dx]
        right = np.s_[2 * dy :, abs(dx) + dx : len(mask[0]) - abs(dx) + dx]
        a, b = rgb[left], rgb[right]
        marked[centre] |= (
            inside[left]
            & inside[right]
            & (np.max(np.abs(a - b), axis=2) < 30)
            & (
                np.max(np.abs(a + b - 2 * rgb[centre]), axis=2)
                > max(80, 0.9 * intensity)
            )
        )
    return min(254, round(1000 * int((inside & marked).sum()) / len(x)))


def _texture_histogram(foreground, intensity, size):
    """Count local contrast inside the object, independent of global exposure."""
    import numpy as np

    y, x = np.nonzero(foreground)

    def grid(axis):
        return axis.min() + (2 * np.arange(size) + 1) * (np.ptp(axis) + 1) // (size * 2)

    indices = np.ix_(grid(y), grid(x))
    samples=intensity[indices]
    windows = np.lib.stride_tricks.sliding_window_view
    valid = windows(foreground[indices],(3,3)).all(axis=(2,3))
    if valid.sum()<40:
        return [0]*5
    patches=windows(samples,(3,3))[valid]
    center=patches[:,1:2,1:2]
    edges=np.abs(patches-center)>np.maximum(15,.12*center)
    counts=(edges.sum(axis=(1,2))+1)//2
    hist=np.bincount(counts,minlength=5)
    return np.rint(255*hist/len(counts)).astype(int).tolist()


def _surface_valid(value):
    return (isinstance(value, list) and len(value) in (4,11,16,25,26,27,MARKED_SIZE,FINE_SIZE)
            and all(type(n) is int and 0 <= n <= 255 for n in value)
            and (len(value) != FINE_SIZE or abs(sum(value[-5:])-255) <= 3 or not sum(value[-5:]))
            and (len(value) == 4 or abs(sum(value[4:11])-255) <= 3)
            and (len(value) < 16 or sum(value[11:16]) == 0
                 or abs(sum(value[11:16])-255) <= 3))


def _texture_distance(current, original):
    # Compare like scales only. The first 315 values remain exactly readable
    # by the historical matcher when one of the two views is older.
    if len(current)==len(original)==FINE_SIZE and sum(current[-5:]) and sum(original[-5:]):
        return _contrast_distance(current[-5:],original[-5:])
    return _contrast_distance(current[11:16], original[11:16])


def _contrast_distance(first,second):
    # Ordered histogram bins: small shifts between adjacent contrast counts
    # are less significant than a change from smooth to highly textured.
    cumulative = distance = 0
    for a,b in zip(first[:4],second[:4]):
        cumulative += a-b
        distance += abs(cumulative)
    return distance


def _detailed_agreement(current, original):
    if not (_surface_valid(current) and _surface_valid(original)
            and min(len(current), len(original)) >= 16):
        return False
    # Flat patches do not provide evidence to relax silhouette matching.
    return (sum(current[12:16]) >= 35 and sum(original[12:16]) >= 35
            and _texture_distance(current, original) <= 75
            and max(abs(a-b) for a,b in zip(current[:3],original[:3])) <= 30)



def _matching_bands(current, original):
    """Independent alignment evidence for smooth objects with coloured markings.

    Require two distinct hues and the same centre-to-edge colour profile.
    A uniform patch, old signature or simple change in brightness cannot
    authorize axis alignment. The strict contour overlap still applies.
    """
    if current is None or original is None or min(len(current), len(original)) < 25:
        return False
    for sample in (current, original):
        if sum(v >= 20 for v in sample[4:10]) < 2:
            return False
        if max(abs(a - b) for a, b in zip(sample[16:19], sample[22:25])) < 45:
            return False
    return (sum(abs(a-b) for a,b in zip(current[4:11], original[4:11])) <= 24
            and max(abs(a-b) for a,b in zip(current[16:25], original[16:25])) <= 12
            and _texture_distance(current, original) <= 55)


def _new_hue(current, original):
    # The seven buckets store R,G,B,C,M,Y and neutral on a 255-point scale.
    # A new saturated region covering roughly 1/16 of the object can be a
    # distinctive mark even when the average colour is barely affected.
    # Allow adjacent hue bins to exchange mass as exposure changes.
    wheel = (4, 9, 5, 7, 6, 8)
    for i, index in enumerate(wheel):
        if current[index] >= 16 and sum(
            original[wheel[j % 6]] for j in (i - 1, i, i + 1)
        ) <= 3:
            return True
    return False


def _compatible_surface(current, original):
    # Old supervised contours have no colour evidence. A surface can veto
    # a proposed match, never authorize one on its own.
    if current is not None and not _surface_valid(current):
        return False
    if original is not None and not _surface_valid(original):
        return False
    if current is None or original is None:
        return True
    if len(current) >= 11 and len(original) >= 11:
        if sum(abs(a-b) for a,b in zip(current[4:11], original[4:11])) > 105:
            return False
        if abs(current[3]-original[3]) > 50:
            return False
    if min(len(current), len(original)) >= 16 and sum(current[11:16]) and sum(original[11:16]):
        if _texture_distance(current, original) > 160:
            return False
    if min(len(current), len(original)) >= 25:
        if _new_hue(current, original) or _new_hue(original, current):
            return False
        # A local contradiction may veto a match but cannot establish one.
        changes = [abs(a-b) for a,b in zip(current[16:25], original[16:25])]
        if sum(changes) > 205 or max(changes) > 48:
            return False
    if min(len(current),len(original)) >= 27:
        low, high = sorted((current[26], original[26]))
        if high != 255 and low < 55 and high > max(80, 2 * low):
            return False
    if min(len(current),len(original)) >= 26:
        low, high = sorted((current[25], original[25]))
        if high != 255 and low < 10 and high >= 40:
            return False
    return (max(abs(current[i]-original[i]) for i in range(3)) <= 55
            and abs(current[3]-original[3]) <= 90)


def recognize_shape(db, user_id, mask, *, surface=None):
    """Only propose a word. An unknown or ambiguous shape never changes knowledge."""
    owner = _require_user_id(user_id)
    descriptor = describe_mask(mask)
    result = {"candidate": None, "observation_id": None, "conflict": False,
              "requires_confirmation": True, "read_only": True}
    # Invalid evidence must never be treated as an ordinary unknown object,
    # even when the owner has not yet learned any visual examples.
    if surface is not None and not _surface_valid(surface):
        raise ValueError("Invalid visual surface descriptor.")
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
            original = source.get("surface_v4", source.get("surface_v3", source.get("surface_v2", source.get("surface_v1"))))
            original = source.get("surface_v6",source.get("surface_v5",original))
            if not _compatible_surface(surface, original):
                continue
            supported = (surface is not None and original is not None
                         and len(surface) >= 11 and len(original) >= 11
                         and max(surface[4:10]) > 100
                         and max(abs(a-b) for a,b in zip(surface[:11], original[:11])) <= 20)
            from .visual_alignment import aligned
            detailed = _detailed_agreement(surface, original)
            if (not isinstance(word, str) or not word.strip() or len(word) > 80
                    or not isinstance(row["visual_evidence"], str) or not row["visual_evidence"].strip()
                    or meta.get("visual_id") != row["observation_id"]
                    or meta.get("visual_sha256") != digest
                    or meta.get("object_id") != "object:" + word
                    or meta.get("supervisor_approved") is not True
                    or not isinstance(meta.get("evidence"), str) or not meta["evidence"].strip()
                    or not (_similar(descriptor, meta, supported=supported or detailed, aligned=detailed or (supported and _matching_bands(surface, original)))
                            or aligned(surface and surface[:MARKED_SIZE], original and original[:MARKED_SIZE], descriptor, meta))):
                continue
            if result["candidate"] and word != result["candidate"]:
                return dict(result, conflict=True, candidate=None, observation_id=None)
            result.update(candidate=word, observation_id=row["lesson_id"])
        if len(rows) < 100:
            return result
        after = rows[-1]["lesson_id"]


def teach_view(db, owner, word, mask, surface, evidence, *, approved=False, accelerated=False):
    """Bind a supervised view atomically, reserving first-exposure advancement for CEUI."""
    from .language import normalize_word, record_heard_word, advance_word
    from .sensory import associate_word_with_observation
    from storage.learning_transaction import learning_transaction
    from world.world_model import upsert_world_entity

    owner = _require_user_id(owner)
    word = normalize_word(word)
    if approved is not True or not isinstance(evidence, str) or not evidence.strip() or len(evidence)>500:
        raise ValueError("Supervision and evidence required.")
    if surface is not None and not _surface_valid(surface):
        raise ValueError("Invalid visual surface descriptor.")
    with learning_transaction(db):
        if accelerated is True:
            row = db.execute("SELECT state FROM personal_vocabulary WHERE user_id=? AND word=?",
                             (owner, word)).fetchone()
            if row is None:
                record_heard_word(db, owner, word, evidence="Isolated visual lesson")
            if row is None or row["state"] == "heard":
                advance_word(db, owner, word, "imitated", evidence="Confirmed visual lesson")
        else:
            _require_known_object(db, owner, word)
        observation = record_observation(
            db, owner, "vision", word,
            "recipe_supervised_visual_annotation" if accelerated else "supervised_visual_annotation",
            metadata={"semantic_analysis_performed": True, "analysis_origin": "human_supervisor",
                      **({"surface_v1": surface[:11]} if surface is not None else {}),
                      **({"surface_v2": surface[:16]} if surface is not None and len(surface) >= 16 else {}),
                      **({"surface_v3": surface[:26]} if surface is not None and len(surface) >= 25 else {}),
                      **({"surface_v4": surface[:27]} if surface is not None and len(surface) >= 27 else {}),
                      **({"surface_v5": surface[:MARKED_SIZE]} if surface is not None and len(surface) >= MARKED_SIZE else {}),
                      **({"surface_v6": surface} if surface is not None and len(surface) == FINE_SIZE else {})},
        )
        associate_word_with_observation(db, owner, word, observation["observation_id"], evidence)
        if accelerated and not db.execute("SELECT 1 FROM world_entities WHERE id=? AND user_id=?",
                          ("object:" + word, owner)).fetchone():
            upsert_world_entity(db, owner, "object:" + word, "object", {"label": word}, "confirmed")
        return teach_shape(db, owner, word, mask, evidence, approved=True)
