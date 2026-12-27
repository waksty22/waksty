"""New synthetic scenes, independent of the flat-background fixtures."""

import numpy as np
import cv2
import pytest
from learning.visual_perception import (
    perceive,
    separated_views,
    region_choice,
    UnusableSilhouette,
)
from learning.shape_memory import _compatible_surface


def scene(displacement=0, pan=0, similar=False):
    y, x = np.indices((144, 192))
    base = np.array(
        [
            [45, 95, 80],
            [175, 178, 132],
            [80, 60, 90],
            [233, 210, 195],
            [51, 39, 142],
            [124, 140, 45],
        ],
        dtype=np.uint8,
    )
    image = np.full((144, 192, 4), 255, np.uint8)
    image[:, :, :3] = base[(x // 5 + y // 5) % 6]
    image[34 + pan : 105 + pan, 25:72] = (182, 18, 11, 255)
    h = 36 + displacement + pan
    if similar:
        image[h : h + 71, 115:162] = (182, 18, 11, 255)
    else:
        image[h : h + 35, 115:156] = (12, 33, 210, 255)
    return bytes([192, 144]) + image.tobytes()


def regions(frame):
    return separated_views(frame[2:], *frame[:2])


def test_camera_pan_and_ambiguous_evidence():
    old = regions(scene())
    assert len(old) == 2
    assert region_choice(old, "small") == 1 and region_choice(old, "large") == 0
    assert region_choice(regions(scene(22)), "moved", old) == 1
    assert region_choice(regions(scene(pan=18)), "moved", old) is None
    pair = regions(scene(similar=True))
    assert region_choice(pair, "small") is None
    assert region_choice(regions(scene(18, similar=True)), "moved", pair) is None
    with pytest.raises(UnusableSilhouette, match="multiple_shapes"):
        perceive(scene()[2:], 192, 144)


def badge(split, angle=0):
    f = np.full((128, 128, 4), 245, np.uint8)
    f[23:105, 23:105] = (201, 14, 24, 255)
    for x in [32, 96] if split else [32, 32]:
        cv2.circle(f, (x, 64), 10 if split else 14, (14, 24, 217, 255), -1)
    f = cv2.warpAffine(
        f,
        cv2.getRotationMatrix2D((64, 64), angle, 1),
        (128, 128),
        flags=cv2.INTER_NEAREST,
        borderValue=(245, 245, 245, 245),
    )
    return perceive(f.tobytes(), 128, 128)


def test_dispersed_and_compact_marks_preserve_old_readers():
    _, a = badge(False)
    _, b = badge(True)
    assert _compatible_surface(a[:26], b[:26])
    assert _compatible_surface(a, badge(False, 22)[1])
    assert not _compatible_surface(a, b)


def supported(second=False, detached=False):
    image = np.full((120, 120, 4), 241, np.uint8)
    image[18:79, 39:81] = (175, 23, 19, 255)
    image[85 if detached else 79 :, 48:72] = (18, 69, 137, 255)
    if second:
        image[25:63, 12:28] = (172, 60, 8, 255)
    return image.tobytes()


def test_single_support_not_an_identity():
    from learning.visual_perception import supported_region

    rows, _ = supported_region(supported(), 120, 120)
    assert rows[24][56] == "1" and rows[82][56] == "0"
    assert not supported_region(supported(second=True), 120, 120)
    assert not supported_region(supported(detached=True), 120, 120)


def test_neighbour_is_unique_in_projection():
    from learning.visual_perception import neighbouring_region
    from learning.conversation_intents import visual_target

    pair = regions(scene())
    for text in (
        "Le truc rouge à côté du bleu ?",
        "Comment s'appelle le rouge à gauche du bleu ?",
    ):
        act = visual_target(text)
        assert act.kind == "neighbour"
        assert neighbouring_region(pair, act.subject, *act.values) == 0
    assert neighbouring_region(pair, "bleu", "rouge", "droite") == 1
    assert neighbouring_region(pair, "bleu", "rouge", "gauche") is None
    assert neighbouring_region(pair + [pair[0]], "rouge", "bleu", "near") is None
    assert neighbouring_region(pair + [pair[1]], "rouge", "bleu", "near") is None


def carried(offset, seed=711, detached=False):
    rng = np.random.default_rng(seed)
    image = np.full((120, 144, 4), 255, np.uint8)
    image[:, :, :3] = rng.integers(71, 181, (120, 144, 3))
    image[16:80, 28 + offset : 67 + offset] = (195, 27, 13, 255)
    image[20:34, 42 + offset : 51 + offset] = (215, 220, 17, 255)
    image[88 if detached else 80 :, 36 + offset : 58 + offset] = (32, 51, 190, 255)
    image[25:52, 121:141] = (193, 25, 11, 255)
    return image.tobytes()


def test_motion_requires_contact_and_stationary_camera():
    from learning.visual_perception import moving_support

    for start, end in ((0, 46), (46, 0)):
        rows, details = moving_support(carried(start), carried(end), 144, 120)
        assert rows[30][int((44 + end) * 128 / 144)] == "1"
        assert rows[30][116] == "0" and details[4] > 180
    for other in (carried(0), carried(4), carried(46, 740), carried(46, detached=True)):
        assert moving_support(carried(0), other, 144, 120) is None
