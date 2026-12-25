"""One private workspace per test. Voice turns use finalized text offline."""

from tests.test_accelerated_shared_perception import (
    converse,
    database,
    decide_live,
    initialize_workspace,
    shoe,
)
from tests.test_accelerated_archive import client_at
from tests.test_sound_events import transient
from learning.sound_events import sound_event
from accelerated_visual_recipe import spoken_object_label


def test_compounds_sides_and_inference(tmp_path):
    ws = tmp_path / "space"
    initialize_workspace(ws)

    def chat(key, message):
        return converse(ws, key, message, immediate=True)

    assert chat("name", "Tu peux m’appeler Noé Ilan.")["personal_learning"]
    assert (
        "Noé Ilan"
        in decide_live(ws, "ask", "Comment je m’appelle ?", False, None, False)["reply"]
    )
    for bad in [
        "Une plante de verre ?",
        "Ceci est un bol de ...",
        "C’est une fiole de verre ou de terre.",
    ]:
        assert not spoken_object_label(bad)
    for label, colour in [
        ("tige de verre", (24, 75, 212)),
        ("vikon", (214, 37, 44)),
        ("bilare", (38, 191, 35)),
    ]:
        assert decide_live(
            ws, label, "Ceci est une " + label + ".", True, shoe(colour), True
        )["visual_learned"]
        if label == "tige de verre":
            assert chat("colour", "Ceci est vert.")["personal_learning"]
    assert (
        "vert" in chat("property", "De quelle couleur est la tige de verre ?")["reply"]
    )
    assert chat("place", "La tige de verre se trouve à gauche du vikon.")[
        "personal_learning"
    ]
    assert chat("side", "Celui de droite sert à ranger les billes.")[
        "personal_learning"
    ]
    assert not chat("ambiguous", "Celui de gauche est jaune.")["personal_learning"]
    assert (
        "billes"
        in decide_live(ws, "usage", "À quoi sert le vikon ?", False, None, False)[
            "reply"
        ]
    )
    assert chat("place2", "Le bilare est à droite du vikon.")["personal_learning"]
    answer = chat("infer", "Est-ce que la tige de verre est à gauche du bilare ?")
    assert (
        not answer["personal_learning"]
        and "déduis" in answer["reply"]
        and "gauche" in answer["reply"]
    )
    assert not chat("cycle", "Le bilare est à gauche de la tige de verre.")[
        "personal_learning"
    ]


def test_outcome_transaction_and_sound_revocation(tmp_path):
    ws = tmp_path / "effect"
    initialize_workspace(ws)

    def chat(key, message):
        return converse(ws, key, message, immediate=True)

    for k, msg in enumerate(
        [
            "Quand je pivote la vis, la trappe descend ?",
            "Quand je pivote la vis, la trappe descend...",
            "Quand je pivote la vis, la trappe descend peut-être.",
        ]
    ):
        assert not chat("hyp" + str(k), msg)["personal_learning"]
    event = "Quand je pivote la vis, la trappe descend."
    decide_live(
        ws, "preview", event, False, None, False, immediate=True, live_preview=True
    )
    with database(ws) as db:
        assert not db.execute("SELECT id FROM causal_observations").fetchall()
    assert decide_live(ws, "commit", event, False, None, False, immediate=True)[
        "personal_learning"
    ]
    assert not chat("repeat", event)["personal_learning"]
    assert not chat("conflict", "Quand je pivote la vis, la trappe remonte.")[
        "personal_learning"
    ]
    assert (
        "descend"
        in chat("recall", "Que se passe-t-il quand je pivote la vis ?")["reply"]
    )
    lesson = "Le bruit somira signale la fin du cycle."
    assert not chat("missing", lesson)["personal_learning"]
    with database(ws) as db:
        oid = sound_event(
            db,
            "creator",
            transient(),
            16000,
            label="somira",
            approved=True,
            evidence="mock",
        )["observation_id"]
    assert chat("associate", lesson)["personal_learning"]
    assert (
        "fin du cycle"
        in decide_live(ws, "ask", "Que signale le bruit somira ?", False, None, False)[
            "reply"
        ]
    )
    with client_at(ws) as client:
        assert client.post(
            "/recipe/sounds/forget", headers={"x-recipe-forget": oid}
        ).json()["removed"]
    assert "fin du cycle" not in chat("forgot", "Que signale le son somira ?")["reply"]
    with database(ws) as db:
        assert not db.execute(
            "SELECT 1 FROM recipe_associations WHERE kind='sound_event'"
        ).fetchall()


def test_truncated_display_name_not_a_lesson(tmp_path):
    ws = tmp_path / "partial"
    initialize_workspace(ws)
    for index, phrase in enumerate(
        ["Je m'appelle Nol...", "Ton surnom est Gal…", "Vulane veut dire un petit..."]
    ):
        assert not decide_live(
            ws, str(index), phrase, False, None, False, immediate=True
        )["personal_learning"]
    with database(ws) as db:
        assert not db.execute("SELECT name FROM recipe_conversational_names").fetchall()


def test_camera_colour_is_not_an_object_name(tmp_path):
    ws = tmp_path / "camera"
    initialize_workspace(ws)
    frame = shoe((187, 34, 22))
    assert decide_live(
        ws, "n", "Ceci est une moriva.", True, frame, True, written_visual=True
    )["visual_learned"]
    result = decide_live(
        ws, "c", "Ceci est rouge.", True, frame, True, written_visual=True
    )
    assert result["personal_learning"] and not result["visual_learned"]
    assert converse(ws, "use", "La moriva sert à mesurer.")["personal_learning"]
    answer = converse(ws, "about", "Parle-moi de la moriva.")["reply"]
    assert "mesurer" in answer and "rouge" in answer
    with database(ws) as db:
        assert not db.execute(
            "SELECT 1 FROM personal_vocabulary WHERE word='rouge'"
        ).fetchall()


def test_side_query_on_current_image_does_not_teach(tmp_path):
    import numpy as np
    from accelerated_visual_recipe import separated_views, teach_visual

    ws = tmp_path / "sides"
    initialize_workspace(ws)
    image = np.full((96, 96, 4), 255, np.uint8)
    image[30:68, 14:37, :3] = (200, 66, 34)
    image[22:61, 57:79, :3] = (33, 36, 200)
    frame = bytes([96, 96]) + image.tobytes()
    (mask, surface), _ = separated_views(frame[2:], 96, 96)
    teach_visual(ws, "galavo", mask, confirmed=True, surface=surface)
    for index, side in enumerate(("gauche", "droite")):
        result = decide_live(
            ws,
            side,
            f"Tu reconnais celui de {side} ?",
            False,
            frame,
            True,
            written_visual=bool(index),
        )
        assert not result["personal_learning"]
        assert ("galavo" in result["reply"]) == (index == 0)


def test_changed_object_invalidates_colour_claim(tmp_path):
    ws = tmp_path / "swapped"
    initialize_workspace(ws)
    frame = shoe((187, 34, 22))
    assert decide_live(ws, "n", "Ceci est une moriva.", True, frame, True)[
        "visual_learned"
    ]
    result = decide_live(ws, "p", "Ceci est bleu.", True, shoe((22, 34, 187)), True)
    assert (
        not result["personal_learning"] and result["vision"]["recognition"] == "unknown"
    )
    assert "bleu" not in converse(ws, "q", "De quelle couleur est la moriva ?")["reply"]


def test_forget_view_is_scoped_confirmed_and_idempotent(tmp_path):
    ws = tmp_path / "erase"
    initialize_workspace(ws)
    frame = shoe((187, 34, 22))
    for label, colour in (("vigole", (187, 34, 22)), ("satirel", (30, 130, 202))):
        assert decide_live(
            ws, label, f"Ceci est une {label}.", True, shoe(colour), True
        )["visual_learned"]
    with client_at(ws) as client:
        views = client.get("/recipe/knowledge?query=vigole").json()["views"]
        assert len(views) == 2 and views[0]["word"] == "vigole"
        headers = {"x-recipe-forget": views[0]["id"]}
        url = "/recipe/camera/forget"
        assert client.post(url, headers=headers).status_code == 422
        url += "?confirmed=true"
        assert (
            client.post(
                url, headers={**headers, "authorization": "Bearer wrong"}
            ).status_code
            == 401
        )
        assert client.post(url, headers=headers).json()["removed"]
        assert not client.post(url, headers=headers).json()["removed"]
    with client_at(ws) as client:
        assert client.get("/recipe/knowledge").json()["objects"] == ["satirel"]
    assert (
        decide_live(ws, "ask", "Que vois-tu ?", True, frame, True)["vision"][
            "recognition"
        ]
        == "unknown"
    )
