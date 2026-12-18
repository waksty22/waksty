"""Acceptance checks for one-exposure learning in a disposable workspace."""
from pathlib import Path
import sys
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from accelerated_brain import context, converse, database, provider_context
from accelerated_recipe_api import create_recipe_app
from accelerated_recipe_environment import build_environment
from accelerated_recipe_workspace import initialize_workspace
from accelerated_teaching_memory import learn_once, recent_taught
from accelerated_visual_recipe import recall_visual, teach_visual, spoken_object_label


def test_one_exposure_unifies_isolated_text_camera_and_live(tmp_path):
    shape = ["11000000"] * 3 + ["11111111"] * 2 + ["11000011"] * 3
    different = ["11111111"] * 2 + ["11000011"] * 6
    workspace, other = tmp_path / "lesson", tmp_path / "other"
    for folder in (workspace, other):
        initialize_workspace(folder)

    config = build_environment(workspace, {})
    config["CHAPPIE_PROFILE"] = "ultra_intelligent_recipe"
    hdr = {"Authorization": "Bearer " + config["CHAPPIE_API_TOKEN"]}
    live_phrase = "Le tavino sert à suspendre mon manteau."
    text_phrase = "Dans ce jeu, le toravi se cache sous un tapis violet."

    def send(client, msg, **options):
        r = client.post("/recipe/chat", headers=hdr,
                        json={"message": msg, "request_id": str(uuid4()), **options})
        r.raise_for_status()
        return r.json()

    assert context(workspace)["taught_facts"] == []
    assert recall_visual(workspace, shape)["candidate"] is None
    with TestClient(create_recipe_app(config, None)) as client:
        assert not send(client, text_phrase)["personal_learning"]
        assert context(workspace)["taught_facts"] == []
        assert send(client, text_phrase, teach_message=True)["personal_learning"]
        assert "tapis violet" in send(client, "Que t’ai-je appris à propos du toravi ?")["reply"]

    assert teach_visual(workspace, "nivoré", shape, confirmed=True)["learned"]
    assert recall_visual(workspace, shape)["candidate"] == "nivoré"
    assert recall_visual(workspace, different)["candidate"] is None
    converse(workspace, str(uuid4()), live_phrase, live_reply="Réponse du fournisseur sans preuve.")
    assert live_phrase not in context(workspace)["taught_facts"]
    reply = converse(workspace, str(uuid4()), live_phrase, live_reply="Je t’ai entendu.",
                     teach_message=True)
    assert reply["personal_learning"]
    facts = provider_context(context(workspace))["taught_facts"]
    assert set(facts) == {text_phrase, live_phrase, "Cet objet montré s’appelle nivoré."}
    assert not any("fournisseur" in item for item in facts)
    assert context(other)["taught_facts"] == []
    assert recall_visual(other, shape)["candidate"] is None
    with TestClient(create_recipe_app(config, None)) as reopened:
        assert "manteau" in send(reopened, "Rappelle-moi ce que je t’ai appris sur le tavino.")["reply"]


def test_provider_cannot_supply_a_new_fact(tmp_path):
    workspace = tmp_path / "lesson"
    initialize_workspace(workspace)
    with database(workspace) as db:
        with pytest.raises(ValueError):
            learn_once(db, user_message="Voici une chaise.", literal_excerpt="C’est une table.",
                       channel="live", teaching_intent=True)
        with pytest.raises(ValueError):
            learn_once(db, user_message="Voici une chaise.", literal_excerpt="Voici une chaise.",
                       channel="camera", teaching_intent=False)
        assert not recent_taught(db)


@pytest.mark.parametrize(("utterance", "expected"), [
    ("Ça, ça s’appelle un tavino. On le pose au sol.", "tavino"),
    ("Ça, c’est une chaise.", "chaise"),
    ("Ça n’est pas une chaise.", None),
    ("Ça, c’est une chaise ?", None),
    ("Ça, c’est une chaise. Ceci est une table.", None),
    ("Je ne sais pas comment ça s’appelle.", None),
])
def test_spoken_label_is_explicit_and_unambiguous(utterance, expected):
    assert spoken_object_label(utterance) == expected
