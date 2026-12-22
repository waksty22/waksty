"""Fresh frames and bounded turn context, using synthetic images only."""
from uuid import uuid4
from base64 import b64encode

import pytest

from tests.test_accelerated_shared_perception import (
    converse, database, decide_live, initialize_workspace, shoe,
)
from tests.test_accelerated_archive import client_at


@pytest.mark.parametrize("written", [True, False])
def test_do_not_carry_a_label_to_another_frame(tmp_path, written):
    ws = tmp_path / "recipe"
    initialize_workspace(ws)
    frame = shoe((180, 39, 20))

    def submit(text, image):
        return decide_live(ws, str(uuid4()), text, False, image, True, written_visual=written)

    assert submit("Cela s’appelle une dorive.", frame)["visual_learned"]
    assert submit("Cet objet est rouge.", frame)["personal_learning"]
    assert submit("Cela sert à classer des échantillons.", frame)["personal_learning"]
    assert not submit("La texture de cet objet est lisse.", shoe((17, 40, 204)))["personal_learning"]
    assert submit("Cet objet s’appelle une dorive.", frame)["visual_learned"]
    assert not submit("Cet objet sert à classer des échantillons.", None)["personal_learning"]
    with database(ws) as db:
        assert {r[0] for r in db.execute("SELECT property_value FROM object_properties")} == {
            "rouge", "classer des échantillons"
        }
    assert "classer" in converse(ws, "ask", "La dorive sert à quoi ?")["reply"]
    assert "rouge" in converse(ws, "ask2", "La dorive est de quelle couleur ?")["reply"]


def test_previous_requires_two_explicit_lessons_and_no_topic_change(tmp_path):
    ws = tmp_path / "objects"
    initialize_workspace(ws)

    def teach(label, colour):
        assert decide_live(ws, str(uuid4()), f"Ceci est un {label}.", True, shoe(colour), True)["visual_learned"]

    first, second = (196, 39, 36), (20, 32, 180)
    teach("meriso", first)
    assert not converse(ws, "single", "Le précédent est jaune.")["personal_learning"]
    teach("meriso", first)
    teach("talino", second)
    assert converse(ws, "previous", "Le précédent sert à déplier la toile.")["personal_learning"]
    assert "déplier" in decide_live(ws,"ask","À quoi sert le meriso ?",False,None,False)["reply"]
    assert "déplier" not in converse(ws, "other", "À quoi sert le talino ?")["reply"]
    assert not converse(ws, "stale", "Cela est bleu.")["personal_learning"]
    assert not converse(ws, "cut", "Le talino sert à ranger les")["personal_learning"]
    assert not converse(ws, "uncertain", "Le meriso sert à trier.")["personal_learning"]
    assert converse(ws, "correct", "Le meriso sert à trier au lieu de déplier la toile.")["personal_learning"]
    assert "trier" in converse(ws, "again", "Quel est l’usage du meriso ?")["reply"]


def test_camera_replay_preserves_only_first_association(tmp_path):
    ws = tmp_path / "replay"
    initialize_workspace(ws)
    frame = b64encode(shoe((173, 68, 32))).decode("ascii")
    with client_at(ws) as client:
        def post(phrase, request):
            return client.post("/recipe/chat",json=dict(visual=True, preview_frame=frame,
                               request_id=request, message=phrase)).raise_for_status().json()
        assert post("Cet objet s’appelle nariso.", str(uuid4()))["visual_learned"]
        request = str(uuid4())
        assert post("Cet objet sert à mesurer.", request)["personal_learning"]
        assert post("Cet objet sert à mesurer.", request)["personal_learning"]
    with database(ws) as db:
        assert db.execute("SELECT COUNT(*) FROM recipe_turns").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM object_properties").fetchone()[0] == 1
