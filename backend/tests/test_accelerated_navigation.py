from .test_accelerated_december import say, ws, decide_live


def test_order_route_across_turns_and_modalities(ws):
    assert say(ws, "Les caps : sil, zuno, vala, lor.")["personal_learning"]
    questions = [
        ("Quel cap vient avant celui qui suit zuno ?", "« zuno »"),
        ("Qu'est-ce qui vient juste après celui qui précède sil ?", "limite"),
        ("Quel est l'élément à la 3e place de la liste des caps ?", "« vala »"),
        ("Et deux places avant ?", "« sil »"),
        ("Peux-tu me dire qui vient juste avant celui qui précède lor ?", "« zuno »"),
        ("Et deux places après ?", "« lor »"),
    ]
    for i, (prompt, expected) in enumerate(questions):
        result = (
            decide_live(ws, f"ask-{i}", prompt, False, None, False)
            if i % 2
            else say(ws, prompt)
        )
        assert not result["personal_learning"]
        assert expected in result["reply"]
    say(ws, "Je m'appelle Élise.")
    assert "« zuno »" not in say(ws, "Et deux places avant ?")["reply"]


def test_rank_after_teaching_compound_subject(ws):
    assert say(ws, "Les caps de brume : funa, lito, zaé, salo.")["personal_learning"]
    assert "« zaé »" in say(ws, "Et en position 3 ?")["reply"]
    assert (
        "« funa »"
        in say(ws, "Quel cap de brume vient avant celui qui précède zaé ?")["reply"]
    )
    assert "« lito »" in say(ws, "Quel cap de brume vient après le premier ?")["reply"]
