"""Essais de robustesse sur un objet procédural distinct du banc habituel."""

import sys
from pathlib import Path

import cv2
import numpy as np

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "scripts")]
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import (
    UnusableSilhouette,
    perceive,
    recall_visual,
    teach_visual_views,
    teach_visual,
)


def sample(angle=0, light=1.0, occlusion=0, kind="reference", size=1.0, noise=0):
    # A non-geometric contour, perforated key head, machined ridges and ring.
    a = np.full((128, 128, 3), 202, np.uint8)
    gold = (176, 117, 43) if kind != "silver" else (104, 132, 165)
    cv2.circle(a, (35, 61), 21, gold, -1)
    cv2.circle(a, (32, 61), 9, (202, 202, 202), -1)
    cv2.rectangle(a, (47, 53), (111, 64), gold, -1)
    cv2.line(a, (48, 56), (108, 56), (74, 45, 24), 2)
    if kind != "plain":
        for x, h in [(63, 11), (72, 9), (83, 14), (93, 8), (103, 12)]:
            cv2.rectangle(a, (x, 64), (x + 6, 64 + h), gold, -1)
    if kind == "mark":
        cv2.rectangle(a, (19, 48), (43, 56), (20, 38, 77), -1)
    if kind == "empty":
        a[:] = 202
    if occlusion:
        a[:, 71 : 71 + occlusion] = 202
    b = cv2.warpAffine(
        a,
        cv2.getRotationMatrix2D((64, 64), angle, size),
        (128, 128),
        borderValue=(202, 202, 202),
    )
    b = np.clip(
        light * b + np.random.default_rng(42).normal(0, noise, b.shape), 0, 255
    ).astype(np.uint8)
    return cv2.cvtColor(b, cv2.COLOR_RGB2RGBA).tobytes()


def infer(ws, **opts):
    try:
        m, s = perceive(sample(**opts), 128, 128)
        return recall_visual(ws, m, s)["candidate"] or "abstain"
    except UnusableSilhouette as exc:
        return exc.reason


def test_multiview_small_contrasting_patch_and_occlusion(tmp_path):
    ws = tmp_path / "camera"
    initialize_workspace(ws)
    assert infer(ws) == "abstain"
    lesson = teach_visual_views(
        ws, "norvile", [sample(a) for a in [-25, 0, 45]], 128, 128, confirmed=True
    )
    assert lesson["views_learned"] == 3
    for angle in [-25, 0, 45, 23, 90, 180]:
        assert infer(ws, angle=angle) == "norvile"
    assert infer(ws, light=0.63) == "norvile"
    assert infer(ws, size=0.73) == "norvile"
    assert infer(ws, noise=4) == "norvile"
    for width in [2, 8, 19]:
        assert infer(ws, occlusion=width) == "multiple_shapes"
    for kind in ["silver", "mark", "plain"]:
        assert infer(ws, kind=kind) == "abstain"
    assert infer(ws, kind="empty") == "low_contrast"


def test_unknown_second_object_does_not_replace_first_lesson(tmp_path):
    ws = tmp_path / "camera"
    initialize_workspace(ws)
    teach_visual_views(
        ws, "norvile", [sample(a) for a in [-25, 0, 45]], 128, 128, confirmed=True
    )
    # A separate procedural object: a broad asymmetric handle, not a key.
    image = np.full((128, 128, 3), 202, np.uint8)
    cv2.rectangle(image, (35, 25), (88, 98), (176, 117, 43), -1)
    cv2.circle(image, (62, 42), 9, (202, 202, 202), -1)
    cv2.rectangle(image, (76, 80), (88, 98), (202, 202, 202), -1)
    frame = cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()
    mask, surface = perceive(frame, 128, 128)
    assert recall_visual(ws, mask, surface)["candidate"] is None
    assert infer(ws) == "norvile"
    teach_visual(ws, "talvire", mask, confirmed=True, surface=surface)
    assert recall_visual(ws, mask, surface)["candidate"] == "talvire"
    assert infer(ws) == "norvile"


def test_separated_dim_objects_on_uniform_background():
    from learning.visual_perception import separated_views

    image = np.full((128, 128, 3), 150, np.uint8)
    cv2.rectangle(image, (14, 35), (43, 82), (108, 108, 108), -1)
    cv2.circle(image, (94, 64), 17, (108, 108, 108), -1)
    frame = cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()
    views = separated_views(frame, 128, 128)
    assert len(views) == 2
    assert views[0][0][60][25] == "1"
    assert views[0][0][64][94] == "0"
    assert views[1][0][64][94] == "1"
    assert views[1][0][60][25] == "0"


def test_invalid_visual_evidence_rejected_even_before_first_lesson(tmp_path):
    import pytest

    ws = tmp_path / "camera"
    initialize_workspace(ws)
    mask, surface = perceive(sample(), 128, 128)
    assert recall_visual(ws, mask, surface)["candidate"] is None
    with pytest.raises(ValueError, match="Invalid visual surface descriptor"):
        recall_visual(ws, mask, [999])
    teach_visual(ws, "norvile", mask, confirmed=True, surface=surface)
    with pytest.raises(ValueError, match="Invalid visual surface descriptor"):
        recall_visual(ws, mask, [999])
    assert recall_visual(ws, mask, surface)["candidate"] == "norvile"


def test_separated_objects_with_unequal_contrast():
    from learning.visual_perception import separated_views

    image = np.full((128, 128, 3), 150, np.uint8)
    cv2.rectangle(image, (14, 35), (43, 82), (40, 40, 40), -1)
    cv2.circle(image, (94, 64), 17, (108, 108, 108), -1)
    frame = cv2.cvtColor(image, cv2.COLOR_RGB2RGBA).tobytes()
    views = separated_views(frame, 128, 128)
    assert len(views) == 2
    assert views[0][0][60][25] == "1"
    assert views[0][0][64][94] == "0"
    assert views[1][0][64][94] == "1"
    assert views[1][0][60][25] == "0"
