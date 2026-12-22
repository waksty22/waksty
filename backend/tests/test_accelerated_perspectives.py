"""Independent procedural hand tool. No source pixels from the shoe benchmark."""

import sys
from pathlib import Path
import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import perceive, recall_visual, teach_visual_views


def tool(slant=0, angle=0, scale=1, gain=1, variant="reference"):
    y, x = np.indices((128, 128))
    bg = 205 + 11 * np.sin(0.23 * x) + 6 * np.cos(0.14 * y)
    rgb = np.repeat(bg[:, :, None], 3, axis=2).astype(np.uint8)
    foreground = np.zeros_like(rgb)
    outline = [
        (19, 32),
        (25, 23),
        (73, 23),
        (78, 29),
        (100, 29),
        (100, 38),
        (77, 38),
        (68, 48),
        (51, 48),
        (44, 84),
        (55, 86),
        (55, 96),
        (17, 96),
        (17, 85),
        (25, 83),
        (31, 48),
        (19, 45),
    ]
    if variant == "short":
        outline = [(x, min(y, 61)) for x, y in outline]
    cv2.fillPoly(foreground, [np.array(outline)], (28, 116, 63))
    for k in range(4):
        cv2.line(foreground, (30 + k * 5, 28), (27 + k * 5, 41), (80, 40, 34), 2)
    if variant == "badge":
        cv2.rectangle(foreground, (48, 25), (70, 44), (40, 25, 196), -1)
    if variant == "occluded":
        cv2.rectangle(foreground, (18, 24), (24, 30), (0, 0, 0), -1)
    transform = cv2.getRotationMatrix2D((64, 64), angle, scale)
    transform = transform @ np.array(
        [[1 - abs(slant), 0, 64 * abs(slant)], [slant / 2, 1, -32 * slant], [0, 0, 1]]
    )
    moved = cv2.warpAffine(foreground, transform, (128, 128), flags=cv2.INTER_NEAREST)
    visible = moved.any(axis=2)
    rgb[visible] = np.clip(moved[visible] * gain, 0, 255)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2RGBA).tobytes()


def test_independent_tool(tmp_path):
    ws = tmp_path / "tool"
    initialize_workspace(ws)

    def recall(img):
        return recall_visual(ws, *perceive(img, 128, 128))["candidate"]

    assert recall(tool()) is None
    teach_visual_views(
        ws, "zuvane", [tool(angle=a) for a in (-18, 0, 23)], 128, 128, confirmed=True
    )
    for probe in (
        tool(-0.21, 12),
        tool(0.18, -9),
        tool(scale=0.74, gain=0.79),
        tool(variant="occluded"),
    ):
        assert recall(probe) == "zuvane"
    for other in ("badge", "short"):
        assert recall(tool(variant=other)) is None
