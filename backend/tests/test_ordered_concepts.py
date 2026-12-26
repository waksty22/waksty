import sqlite3

import pytest

from learning import ordered_concepts as memory
from learning.conversation_intents import parse


def test_observations_do_not_accelerate_normal(tmp_path, monkeypatch):
    from fastapi import HTTPException
    import server

    monkeypatch.setattr(server, "DB_PATH", tmp_path / "normal.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    lesson = server.SequenceLesson(
        text="Les repères : fibule, écu, azor",
        evidence="Première leçon supervisée en salle",
    )

    def submit():
        return server.api_teach_sequence(lesson, auth="creator")["result"]

    with pytest.raises(HTTPException) as exc:
        submit()
    assert exc.value.status_code == 403
    lesson.supervisor_approved = True
    assert submit() == "heard" and submit() == "unchanged"
    assert not server.api_sequence("repère", auth="creator")["members"]
    lesson.evidence = "Autre présentation supervisée à la maison"
    assert submit() == "usable"
    assert server.api_sequence("repère", auth="creator")["members"] == [
        "fibule",
        "écu",
        "azor",
    ]
    lesson.evidence = "Contradiction explicitement supervisée"
    lesson.text = "Les repères : écu, azor"
    with pytest.raises(HTTPException) as exc:
        submit()
    assert exc.value.status_code == 409


@pytest.mark.parametrize("fast", [True, False])
def test_shared_recall_after_restart(tmp_path, fast):
    path = tmp_path / "learn.db"
    intent = parse("Les outils : tri-lame, double étau et pince")
    with sqlite3.connect(path) as db:
        memory.init(db)

        def learn(code):
            return memory.learn(
                db,
                "a",
                intent.subject,
                intent.values,
                code,
                approved=True,
                accelerated=fast,
            )

        assert learn("a") == ("usable" if fast else "heard")
        assert learn("a") == "unchanged"
        assert learn("b") == ("unchanged" if fast else "usable")
    db.close()
    with sqlite3.connect(path) as db:
        assert memory.recall(db, "a", "outil").neighbor("double étau", -1) == "tri-lame"
        assert memory.recall(db, "b", "outil") is None
        assert (
            memory.learn(
                db, "a", "outils", ["a", "b"], "c", approved=True, previous=("x", "y")
            )
            == "conflict"
        )


def test_supervised_correction_needs_new_evidence(tmp_path, monkeypatch):
    from fastapi import HTTPException
    import server

    monkeypatch.setattr(server, "DB_PATH", tmp_path / "correct.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")

    def submit(text, source, previous=None):
        lesson = server.SequenceLesson(
            text=text,
            evidence="Observation supervisée numéro " + source,
            previous=previous,
            supervisor_approved=True,
        )
        return server.api_teach_sequence(lesson, auth="creator")["result"]

    first = "Les haltes : rane, sève, vif."
    correction = "Corrige les haltes : lory, rane, sève."
    assert submit(first, "A") == "heard"
    assert submit(first, "B") == "usable"
    with pytest.raises(HTTPException) as exc:
        submit(correction, "C", ["vif", "rane"])
    assert exc.value.status_code == 409
    assert submit(correction, "D", ["rane", "sève", "vif"]) == "heard"
    assert not server.api_sequence("halte", auth="creator")["members"]
    assert submit("Les haltes : lory, rane, sève.", "E") == "usable"
    assert server.api_sequence("halte", auth="creator")["members"] == [
        "lory",
        "rane",
        "sève",
    ]
