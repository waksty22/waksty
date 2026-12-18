from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_visual_recipe import silhouette, UnusableSilhouette


def test_nonuniform_background():
    pytest.importorskip("cv2")
    width = height = 64
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            value = 25 if 20 <= x < 44 and 24 <= y < 42 else 150 + x
            pixels.extend((value, value, value, 255))
    mask = silhouette(bytes(pixels), width, height)
    assert mask[32][32] == "1"
    assert mask[0][0] == "0"
    assert 300 <= sum(row.count("1") for row in mask) <= 600


def test_empty_frame_remains_unknown():
    with pytest.raises(UnusableSilhouette):
        silhouette(bytes([180, 180, 180, 255]) * 4096, 64, 64)


@pytest.mark.parametrize("phrase", ["Ce que tu vois est une chaussure.", "C'est une chaussure."])
def test_explicit_visual_annotation(phrase):
    from accelerated_visual_recipe import spoken_object_label
    assert spoken_object_label(phrase) == "chaussure"


@pytest.mark.parametrize("phrase", ["Tu vois une chaussure.", "Tu vois des chaussures.", "Tu vois une chaussure ?", "Tu vois pas une chaussure.", "Ce que tu vois est une chaussure ?"])
def test_no_visual_annotation(phrase):
    from accelerated_visual_recipe import spoken_object_label
    assert spoken_object_label(phrase) is None
