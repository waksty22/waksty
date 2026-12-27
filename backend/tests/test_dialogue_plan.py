"""Parity of owner-scoped inferences at both developmental thresholds."""

import sqlite3

import pytest

from learning import (
    causal_learning as causes,
    dialogue_plan as plan,
    ordered_concepts as memory,
)


@pytest.mark.parametrize("fast", [True, False])
def test_shared_order_and_reasoning(tmp_path, fast):
    path = tmp_path / "concepts.sqlite"
    with sqlite3.connect(path) as db:
        memory.init(db)
        causes.init_causal_learning_tables(db)

        def teach(key):
            return memory.learn(
                db,
                "me",
                "étapes",
                ("larun", "tola", "evon"),
                key,
                approved=True,
                accelerated=fast,
            )

        assert teach("lesson") == ("usable" if fast else "heard")
        if not fast:
            assert not plan.order_answer(db, "me", "larun", "evon", "avant")
            assert teach("second") == "usable"
        for a, b in (("x", "y"), ("y", "z")):
            causes.record_observation(
                db, "me", a, b, source_type="taught", evidence="leçon explicite"
            )
    db.close()
    with sqlite3.connect(path) as db:
        assert plan.order_answer(db, "me", "larun", "evon", "avant")[1:] == (0, 2, True)
        assert not plan.order_answer(db, "other", "larun", "evon", "avant")
        assert plan.trace_cause(db, "me", "x") == (("x", "y", "z"), False)
        assert plan.trace_cause(db, "other", "x") == (("x",), False)
        causes.record_observation(
            db, "me", "z", "x", source_type="taught", evidence="retour"
        )
        assert plan.trace_cause(db, "me", "x")[1]
        causes.record_observation(
            db, "me", "x", "w", source_type="taught", evidence="alternative"
        )
        assert plan.trace_cause(db, "me", "x") == (("x",), True)


def test_normal_api_no_inference_from_unconsolidated_order(tmp_path, monkeypatch):
    import server

    monkeypatch.setattr(server, "DB_PATH", tmp_path / "normal.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    lesson = server.SequenceLesson(
        text="Les gares : lenar, sidar, yva",
        supervisor_approved=True,
        evidence="une leçon en début de parcours",
    )
    q = server.InferenceQuestion(text="Est-ce que lenar vient après yva ?")
    assert server.api_teach_sequence(lesson, auth="creator")["result"] == "heard"
    assert server.api_infer(q, auth="creator")["status"] == "unknown"
    lesson.evidence = "une deuxième observation indépendante"
    assert server.api_teach_sequence(lesson, auth="creator")["result"] == "usable"
    result = server.api_infer(q, auth="creator")
    assert result["status"] == "inferred" and result["agrees"] is False


@pytest.mark.parametrize("fast", [True, False])
def test_dynamic_premises_and_owner(tmp_path, fast):
    from learning import grounded_conditions as conditions

    file = tmp_path / "local.db"
    with sqlite3.connect(file) as db:
        memory.init(db)
        causes.init_causal_learning_tables(db)
        first = (
            "Quand la pompe tourne, si evor appartient aux rubans, le cadran pivote."
        )
        later = "Quand le cadran pivote si evor vient avant noze, la boîte tremble."
        for line in (first, later):
            assert not conditions.lesson(db, "me", line, approved=False)
            assert conditions.lesson(db, "me", line, approved=True)[1]
            assert not conditions.lesson(db, "me", line, approved=True)[1]
        assert not conditions.lesson(
            db, "me", first.replace("pivote", "tombe"), approved=True
        )[1]
        q = "Que se passe-t-il ensuite quand la pompe tourne ?"
        assert plan.infer(db, "me", q)["status"] == "unknown"

        def learn(key):
            return memory.learn(
                db,
                "me",
                "rubans",
                ("evor", "noze"),
                key,
                approved=True,
                accelerated=fast,
            )

        learn("first")
        if not fast:
            assert plan.infer(db, "me", q)["status"] == "unknown"
            learn("second")
    db.close()
    with sqlite3.connect(file) as db:
        answer = plan.infer(db, "me", q)
        assert answer["path"] == [
            "la pompe tourne",
            "le cadran pivote",
            "la boîte tremble",
        ]
        assert (
            len(answer["premises"]) == 2
            and plan.infer(db, "else", q)["status"] == "unknown"
        )
        causes.record_observation(
            db,
            "me",
            "la pompe tourne",
            "le levier glisse",
            source_type="taught",
            evidence="règle contradictoire",
        )
        assert plan.infer(db, "me", q)["status"] == "ambiguous"
        assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 3


@pytest.mark.parametrize(
    "spoken,canonical",
    [
        (
            "Euh, bah alors est-ce que tu saurais me dire, comment est-ce que tu t'appelles, stp ?",
            "comment tu t'appelles?",
        ),
        ("Dis donc, tu veux bien me rappeler mon prenom ?", "quel est mon prénom?"),
        (
            "Quel est son nom, pardon, quel est donc ton surnom ?",
            "quel est ton surnom?",
        ),
        ("Saurais-tu me redire les flumettes ?", "rappelle-moi les flumettes?"),
        (
            "Je voudrais savoir quelle est la signification de tralos.",
            "que signifie tralos?",
        ),
    ],
)
def test_spontaneous_questions(spoken, canonical):
    plan_ = plan.plan(spoken)
    assert len(plan_) == 1 and plan_[0].surface == canonical


@pytest.mark.parametrize(
    "spoken",
    [
        "Euh, tu t’appelles Ruban.",
        "Je voudrais savoir si tu t’appelles Romil ?",
        "Maro désigne une lanterne, enfin un outil.",
        "Tu sais, pardon, elle s'appelle Elda ?",
    ],
)
def test_no_fact_repair(spoken):
    assert plan.question_form(spoken) == spoken
