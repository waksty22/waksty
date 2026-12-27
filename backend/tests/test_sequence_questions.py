"""A relation chain is evidence only if every link exists in the same list."""

import sqlite3

import pytest

from learning import dialogue_plan, ordered_concepts


@pytest.mark.parametrize("fast", [False, True])
def test_navigation_on_consolidated_evidence(tmp_path, fast):
    path = tmp_path / "lesson.sqlite"
    query = "Pourrais-tu me dire qui vient deux places avant celui qui suit nivar ?"
    with sqlite3.connect(path) as db:
        ordered_concepts.init(db)

        def learn(title, key):
            return ordered_concepts.learn(
                db,
                "owner",
                title,
                ("dara", "nivar", "zolo", "uma"),
                key,
                approved=True,
                accelerated=fast,
            )

        for label in ("les étapes", "les périodes"):
            if not fast:
                assert learn(label, label + "1") == "heard"
                if label == "les étapes":
                    assert (
                        dialogue_plan.infer(db, "owner", query)["status"] == "unknown"
                    )
            assert learn(label, label + "2") == "usable"
            if label == "les étapes":
                assert dialogue_plan.infer(db, "owner", query)["positions"] == [1, 2, 0]
    db.close()
    with sqlite3.connect(path) as db:
        assert dialogue_plan.infer(db, "owner", query)["status"] == "ambiguous"
        assert dialogue_plan.infer(db, "other", query)["status"] == "unknown"
        assert (
            dialogue_plan.infer(
                db, "owner", "Quelle étape suit celle qui précède zolo ?"
            )["member"]
            == "zolo"
        )
        assert (
            dialogue_plan.infer(
                db, "owner", "Quelle étape suit celle qui précède dara ?"
            )["status"]
            == "boundary"
        )
        assert (
            dialogue_plan.infer(db, "owner", "Quel est le rang 4 des étapes ?")[
                "member"
            ]
            == "uma"
        )
        assert (
            dialogue_plan.infer(
                db, "owner", "Quelle étape suit la période avant uma ?"
            )["status"]
            != "inferred"
        )
        assert dialogue_plan.infer(db, "owner", "Je crois que nivar suit zolo.") is None


def test_multiword_topic_keeps_order_across_nested_ordinals():
    with sqlite3.connect(":memory:") as db:
        ordered_concepts.init(db)
        for owner in ("normal", "fast"):
            for key in ("first", "second") if owner == "normal" else ("first",):
                ordered_concepts.learn(
                    db,
                    owner,
                    "les orbes de sable",
                    ("jilo", "tidar", "erzo"),
                    key,
                    approved=True,
                    accelerated=owner == "fast",
                )
            assert (
                dialogue_plan.infer(
                    db, owner, "Quel orbe de sable vient après le premier ?"
                )["member"]
                == "tidar"
            )
            assert (
                dialogue_plan.infer(
                    db, owner, "Quel orbe de sable vient avant celui qui précède erzo ?"
                )["member"]
                == "jilo"
            )
