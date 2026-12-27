"""One authoritative transaction across modalities, even after replay."""

from .test_accelerated_december import ws, say, article, decide_live, client_at
from uuid import uuid4
import base64


def test_prepared_visual_commit_once(ws):
    message = "Je m'appelle Nolane. Ça s'appelle un tarsif. Comment je m'appelle ? C'est quoi ça ?"

    def submit(**kwargs):
        return decide_live(
            ws, "one", message, True, article(), True, immediate=True, **kwargs
        )

    assert not submit(live_preview=True)["visual_learned"]
    assert "Nolane" not in say(ws, "Comment je m'appelle ?")["reply"]
    result = submit()
    assert (
        result["visual_learned"]
        and "Nolane" in result["reply"]
        and "tarsif" in result["reply"]
    )
    assert result == submit()
    assert "tarsif" in say(ws, "Ce que je viens de te montrer ?")["reply"]
    assert (
        "tarsif"
        in decide_live(ws, "again", "C'est quoi ça ?", True, article(), True)["reply"]
    )


def test_unresolved_or_conflicting_multimodal_turn(ws):
    for text in (
        "Ça s’appelle un tolbar. Xynuv.",
        "Ça s’appelle un tolbar. Ça s’appelle un pivar.",
        "Je m'appelle Ona. Ça s’appelle un tolbar. Je confirme.",
    ):
        response = decide_live(
            ws, str(uuid4()), text, True, article(), True, immediate=True
        )
        assert not response["visual_learned"] and not response["personal_learning"], (
            response
        )
    assert (
        "tolbar"
        not in decide_live(ws, "again", "C'est quoi ça ?", True, article(), True)[
            "reply"
        ]
    )
    assert "Ona" not in say(ws, "Comment je m'appelle ?")["reply"]


def test_compound_written(ws):
    with client_at(ws) as client:
        body = dict(
            request_id=str(uuid4()),
            message="Je m’appelle Zavil. C’est quoi ça ? Quel est mon prénom ?",
            visual=True,
            immediate=True,
            preview_frame=base64.b64encode(article()).decode(),
        )
        r = client.post("/recipe/chat", json=body).json()
        assert "Zavil" in r["reply"] and r["vision"]["recognition"] == "unknown", r
        assert r == client.post("/recipe/chat", json=body).json()


def test_correction_invalidates_conclusion(ws):
    assert say(ws, "Les relais : folli, murko.")["personal_learning"]
    assert say(
        ws, "Quand la pale tourne, si folli vient avant murko, la sirène tinte."
    )["personal_learning"]
    q = "Que se passe-t-il quand la pale tourne ?"
    assert "tinte" in say(ws, q)["reply"]
    proof = say(ws, "Comment tu le sais ?")["reply"]
    assert "folli" in proof and "position" in proof
    date = say(ws, "C’était quand ?")["reply"]
    assert "None" not in date and "date de l’événement" in date
    assert say(ws, "Corrige les relais : murko, folli.")["personal_learning"]
    assert "tinte" not in say(ws, q)["reply"]
    assert "tinte" not in decide_live(ws, "q", q, False, None, False)["reply"]


def test_named_resumption_does_not_replace_people(ws):
    say(ws, "Les pilotes : savil, onri.")
    say(ws, "Les guides : marl, onri, silta.")
    assert "savil" in say(ws, "Quel est le premier pilote ?")["reply"]
    assert "marl" in say(ws, "Quel est le premier guide ?")["reply"]
    say(ws, "Comment tu t'appelles ?")
    assert "onri" not in say(ws, "Et l’autre ?")["reply"]
    assert (
        "onri"
        in decide_live(
            ws, "resume", "Revenons aux pilotes, et l'autre ?", False, None, False
        )["reply"]
    )
    assert "marl" in say(ws, "Pour revenir aux guides, le premier ?")["reply"]
    assert "élément" in say(ws, "Revenons aux guides, et l'autre ?")["reply"]
    assert "marl" not in say(ws, "Comment je m'appelle ?")["reply"]


def test_adjacent_description_preview_and_recall(ws):
    message = "Ça s’appelle une norvile. Elle sert de balise bleue."
    for preview in (True, False):
        result = decide_live(
            ws, "name", message, True, article(), True, live_preview=preview
        )
        assert result["visual_learned"] != preview
        assert (
            "balise bleue" in say(ws, "À quoi sert la norvile ?")["reply"]
        ) != preview
    assert (
        "balise bleue"
        in say(ws, "Que t’ai-je appris à propos de la norvile ?")["reply"]
    )
    response = decide_live(
        ws,
        "other",
        "Ceci est une norvile. Elle sert de marteau.",
        True,
        article(),
        True,
    )
    assert not response["visual_learned"]
    assert "balise bleue" in say(ws, "À quoi sert la norvile ?")["reply"]


def test_third_party_is_a_list_entry_not_an_identity(ws):
    assert "De qui" in say(ws, "Qui est-elle ?")["reply"]
    say(ws, "Les relais : nelvo, zoriel.")
    assert "position 2" in say(ws, "Qui est Zoriel ?")["reply"]
    assert "zoriel" in decide_live(ws, "who", "Et elle ?", False, None, False)["reply"]
    say(ws, "Les guides : zoriel, ornane.")
    assert "plusieurs listes" in say(ws, "Qui est Zoriel ?")["reply"]
    assert "De qui" in say(ws, "Qui est-il ?")["reply"]
    assert "zoriel" not in say(ws, "Comment je m'appelle ?")["reply"]
