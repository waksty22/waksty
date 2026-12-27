"""Reopen an isolated recipe after interleaved manual and spoken lessons."""

from .test_accelerated_december import (
    ws,
    say,
    article,
    decide_live,
    client_at,
    EXPORT,
    restore_fresh,
)
from accelerated_brain import database, knowledge
from accelerated_visual_recipe import teach_visual_views, forget_view


def test_camera_history_survives_other_lessons_restore_and_withdrawal(ws, tmp_path):
    frames = [article(angle=a) for a in (0, 90)]
    prompt = "Te souviens-tu de ce que je t'ai montré aujourd'hui ?"
    count = "Combien de vues de miralo as-tu retenues ?"
    assert "miralo" not in say(ws, prompt)["reply"]
    teach_visual_views(ws, "miralo", [f[2:] for f in frames], 192, 192, confirmed=True)
    assert "miralo" in say(ws, prompt)["reply"]
    assert "miralo" not in say(ws, prompt.replace("aujourd'hui", "hier"))["reply"]
    assert "2 vues" in say(ws, count)["reply"]
    second = decide_live(
        ws,
        "other-item",
        "Ceci est un vélarin.",
        True,
        article(packet=True),
        True,
        immediate=True,
    )
    assert second["visual_learned"]
    for i in range(3):
        say(ws, "Comment tu t'appelles ?")
    with client_at(ws) as client:
        blob = client.post(
            EXPORT,
            headers={"x-recipe-export": "encrypted"},
            content="secret de test synthétique",
        )
        assert blob.status_code == 200
    path = tmp_path / "lesson.ceui"
    path.write_bytes(blob.content)
    restored = tmp_path / "restored"
    restore_fresh(path, "secret de test synthétique", restored)
    assert "miralo" in say(restored, prompt)["reply"]
    for i, f in enumerate(frames):
        assert (
            "miralo"
            in decide_live(restored, f"show-{i}", "C'est quoi ça ?", True, f, True)[
                "reply"
            ]
        )
    views = knowledge(restored, "miralo")["views"]
    for i, view in enumerate(v for v in views if v["word"] == "miralo"):
        with database(restored) as db:
            assert forget_view(db, view["id"])
            db.commit()
        assert ("1 vue" if i == 0 else "pas de vue") in say(restored, count)["reply"]
    assert "miralo" not in say(restored, prompt)["reply"]
    assert "vélarin" in say(restored, prompt)["reply"]
    assert "2 vues" in say(ws, count)["reply"]
