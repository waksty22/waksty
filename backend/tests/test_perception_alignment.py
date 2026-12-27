"""Appearance checks shared by both development profiles."""

import numpy as np
from learning.visual_alignment import aligned, marker_grid, SIZE
from learning.shape_memory import _surface_valid, _compatible_surface
from learning.visual_perception import perceive


def test_mark_rotation_and_legacy_veto():
    rgba = np.full((120, 120, 4), 255, np.uint8)
    rgba[27:89, 36:90, :3] = (200, 21, 14)
    rgba[31:46, 41:78, :3] = (12, 21, 208)
    _, a = perceive(rgba.tobytes(), 120, 120)
    _, b = perceive(np.rot90(rgba).tobytes(), 120, 120)
    assert len(a) == len(b) == SIZE
    assert _surface_valid(a) and not _surface_valid(a[:-1])
    square = {"aspect": 1.0}
    assert aligned(a, b, square, square)
    for n in (4, 11, 16, 25, 26, 27):
        assert _compatible_surface(a, a[:n])
        assert not aligned(a, a[:n], square, square)
    rgba[31:46, 41:78, :3] = (10, 213, 22)
    _, c = perceive(rgba.tobytes(), 120, 120)
    assert not aligned(a, c, square, square)
    assert not _compatible_surface(a, c)


def test_uniform_and_centered_patches_have_no_marker():
    y, x = np.indices((40, 40))
    sample = np.full((40, 40, 3), [153, 32, 12])
    assert not marker_grid(x.ravel(), y.ravel(), sample.reshape(-1, 3))
    sample[12:28, 12:28] = (13, 17, 226)
    assert not marker_grid(x.ravel(), y.ravel(), sample.reshape(-1, 3))
