"""Names and meanings are test data, not application vocabulary."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, converse, decide_live
from accelerated_recipe_workspace import initialize_workspace



@pytest.mark.parametrize("word,role", [("frigo", "créateur"), ("gamovèle", "guide"), ("boussole", "pilote")])
def test_one_lesson_recombines_meaning_and_identity_across_modes(tmp_path, word, role):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    converse(ws, "name", "Je m’appelle Maël")
    converse(ws, "confirm", "oui")
    assert converse(ws, "role", f"Je suis ton {role}.")["personal_learning"]
    taught = decide_live(ws, "alias", f"Entre nous, {word} équivaut à {role}.", False, None, False)
    assert taught["personal_learning"]
    recall = converse(ws, "identity", "Est-ce que tu sais qui je suis ?")
    assert "Maël" in recall["reply"] and word in recall["reply"]
    assert role in converse(ws, "meaning", f"Que veut dire {word} ?")["reply"]
    assert not decide_live(ws, "not-lesson", f"{word} équivaut à marin ?", False, None, False)["personal_learning"]
    assert "marin" not in str(context(ws)["taught_facts"])
    unrelated = tmp_path / "other"
    initialize_workspace(unrelated)
    assert word not in decide_live(unrelated, "unknown", "Qui suis-je ?", False, None, False)["reply"]


def test_free_definition_is_a_single_text_lesson(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    result = converse(ws, "taught", "Sculpteur est celui qui façonne la matière.")
    assert result["personal_learning"]
    assert "façonne la matière" in decide_live(ws, "recall", "Que signifie sculpteur ?", False, None, False)["reply"]


def test_arbitrary_camera_label_has_no_effect_on_another_object(tmp_path):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    def frame(box):
        out = bytearray((32, 32))
        for y in range(32):
            for x in range(32):
                color = 0 if box(x, y) else 255
                out.extend([color] * 3 + [255])
        return bytes(out)
    object_frame = frame(lambda x, y: 7 <= x < 25 and 8 <= y < 24)
    other_frame = frame(lambda x, y: 13 <= x < 19 and 4 <= y < 28)
    assert "je ne sais pas" in decide_live(ws, "before", "Que vois-tu ?", True, object_frame, True)["reply"]
    assert decide_live(ws, "teach", "Ça, ça s’appelle un perroquet.", False, object_frame, True)["visual_learned"]
    assert "perroquet" in decide_live(ws, "after", "Comment ça s’appelle ?", True, object_frame, True)["reply"]
    assert "perroquet" not in decide_live(ws, "other", "Et ceci ?", True, other_frame, True)["reply"]
