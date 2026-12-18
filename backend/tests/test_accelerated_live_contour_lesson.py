"""The recipe only learns proposed labels from usable, supervised contours."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, decide_live
from accelerated_recipe_workspace import initialize_workspace
from accelerated_visual_recipe import spoken_object_label


def _frame(foreground):
    return bytes([32, 32] + [
        component
        for y in range(32)
        for x in range(32)
        for component in ((0, 0, 0, 255) if foreground(x, y) else (255, 255, 255, 255))
    ])


@pytest.mark.parametrize("phrase", ["Ce sont des chaussures.", "Ça c’est des chaussures.", "C'est les chaussures."])
def test_accepts_explicit_plural_but_not_mentions(phrase):
    assert spoken_object_label(phrase) == "chaussures"
    for nonlesson in ("Tu vois des chaussures.", "Chaussures", "Ce sont des chaussures ?", "Ce sont des chaussures rouges."):
        assert spoken_object_label(nonlesson) is None


def test_separates_missing_bad_unknown_and_learned_visual_information(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    flat = _frame(lambda x, y: False)
    valid = _frame(lambda x, y: 7 <= x < 25 and 8 <= y < 24)
    assert "pas d’image récente" in decide_live(ws, "stale", "Que vois-tu ?", True, None, True)["reply"]
    assert "ne distingue pas la forme" in decide_live(ws, "flat", "Que vois-tu ?", True, flat, True)["reply"]
    assert "je ne sais pas comment ça s’appelle" in decide_live(ws, "unknown", "Que vois-tu ?", True, valid, True)["reply"]
    for key, frame in (("bad-teach", flat), ("missing-teach", None), ("short-teach", b"\x01")):
        result = decide_live(ws, key, "Ce sont des chaussures.", False, frame, True)
        assert not result["visual_learned"] and not result["personal_learning"]
        assert "Je ne l’ai pas appris" in result["reply"]
    assert "chaussures" not in str(context(ws)["taught_facts"])
    assert "chaussures" not in context(ws)["personal_visual_labels"]
    learned = decide_live(ws, "good-teach", "Ce sont des chaussures.", False, valid, True)
    assert learned["visual_learned"] and learned["personal_learning"]
    assert "chaussures" in decide_live(ws, "known", "Que vois-tu ?", True, valid, True)["reply"]
