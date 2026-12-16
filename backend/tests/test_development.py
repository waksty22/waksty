import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.development import (
    evaluate_decision,
    list_affective_history,
    list_decisions,
    record_affective_snapshot,
    init_development_tables,
    record_decision,
)


@pytest.fixture
def development_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_development_tables(db)
    yield db
    db.close()


def test_evaluated_decision_outcome_cannot_be_silently_overwritten(development_db):
    decision = record_decision(
        development_db,
        "creator",
        "Quelle méthode choisir ?",
        ["A", "B"],
        chosen_option="A",
        reasons="Option A est mieux étayée.",
        evidence=["Comparaison initiale"],
    )
    first = evaluate_decision(
        development_db,
        "creator",
        decision["id"],
        "Le résultat observé confirme partiellement A.",
    )
    assert first["status"] == "evaluated"

    with pytest.raises(ValueError, match="résultat initial ne peut pas être écrasé"):
        evaluate_decision(
            development_db,
            "creator",
            decision["id"],
            "Nouveau résultat contradictoire.",
            revised_choice="B",
        )

    row = development_db.execute(
        "SELECT outcome, chosen_option, status FROM decision_journal WHERE id=?",
        (decision["id"],),
    ).fetchone()
    assert row["outcome"] == "Le résultat observé confirme partiellement A."
    assert row["chosen_option"] == "A"
    assert row["status"] == "evaluated"


def test_decision_can_be_revised_once_before_final_evaluation(development_db):
    decision = record_decision(
        development_db,
        "creator",
        "Quel test effectuer ?",
        ["simulation", "test contrôlé"],
        chosen_option="simulation",
    )
    revised = evaluate_decision(
        development_db,
        "creator",
        decision["id"],
        "La simulation ne permet pas de trancher.",
        revised_choice="test contrôlé",
    )
    assert revised["status"] == "revised"
    assert revised["chosen_option"] == "test contrôlé"

    with pytest.raises(ValueError, match="résultat initial ne peut pas être écrasé"):
        evaluate_decision(
            development_db,
            "creator",
            decision["id"],
            "Nouvelle tentative d'écrasement.",
        )

def test_concurrent_decision_evaluation_cannot_overwrite_first_committed_result(development_db):
    decision = record_decision(
        development_db,
        "creator",
        "Quel protocole retenir ?",
        ["A", "B"],
        chosen_option="A",
    )

    class ConcurrentEvaluation:
        def __init__(self, connection):
            self.connection = connection
            self.injected = False

        def execute(self, sql, params=()):
            if sql.lstrip().startswith("UPDATE decision_journal SET outcome") and not self.injected:
                self.injected = True
                self.connection.execute(
                    """UPDATE decision_journal
                    SET outcome=?, status='evaluated', updated_at=?
                    WHERE id=? AND user_id=?""",
                    ("Résultat enregistré par la première requête.", "2026-11-28T00:00:00+00:00",
                     decision["id"], "creator"),
                )
            return self.connection.execute(sql, params)

    with pytest.raises(ValueError, match="déjà été évaluée par une autre opération"):
        evaluate_decision(
            ConcurrentEvaluation(development_db),
            "creator",
            decision["id"],
            "Résultat concurrent qui ne doit pas remplacer le premier.",
        )

    row = development_db.execute(
        "SELECT outcome, status FROM decision_journal WHERE id=?",
        (decision["id"],),
    ).fetchone()
    assert row["outcome"] == "Résultat enregistré par la première requête."
    assert row["status"] == "evaluated"



@pytest.mark.parametrize("raw_state", ["", "{broken", "[]", "null", '"scalar"'])
def test_affective_history_does_not_disguise_corrupt_state(development_db, raw_state):
    cursor = development_db.execute(
        """INSERT INTO affective_history
           (user_id,source,event_label,state_json,created_at)
           VALUES (?,?,?,?,?)""",
        ("creator", "test", "corrupt", raw_state, "2026-12-02T00:00:00Z"),
    )
    item = next(
        entry for entry in list_affective_history(development_db, "creator")
        if entry["id"] == cursor.lastrowid
    )
    assert item["state"] is None
    assert item["state_valid"] is False
    stored = development_db.execute(
        "SELECT state_json FROM affective_history WHERE id=?",
        (cursor.lastrowid,),
    ).fetchone()["state_json"]
    assert stored == raw_state


@pytest.mark.parametrize(
    ("field", "target", "raw_value"),
    [
        ("options_json", "options", ""),
        ("options_json", "options", "{broken"),
        ("options_json", "options", "[]"),
        ("options_json", "options", "null"),
        ("evidence_json", "evidence", ""),
        ("evidence_json", "evidence", "{broken"),
        ("evidence_json", "evidence", "{}"),
        ("evidence_json", "evidence", "null"),
    ],
)
def test_decision_history_reports_invalid_json_without_fabricating_empty_lists(
    development_db, field, target, raw_value
):
    decision = record_decision(
        development_db, "creator", "Quel choix ?", ["A", "B"],
    )
    development_db.execute(
        f"UPDATE decision_journal SET {field}=? WHERE id=?",
        (raw_value, decision["id"]),
    )
    item = next(
        entry for entry in list_decisions(development_db, "creator")
        if entry["id"] == decision["id"]
    )
    if raw_value in ("[]",) and target == "options":
        assert item[target] == []
        assert item[f"{target}_valid"] is True
    else:
        assert item[target] is None
        assert item[f"{target}_valid"] is False
    stored = development_db.execute(
        f"SELECT {field} FROM decision_journal WHERE id=?",
        (decision["id"],),
    ).fetchone()[field]
    assert stored == raw_value


@pytest.mark.parametrize("invalid", [True, 1.0, "1", 2**63])
def test_decision_id_alias_never_evaluates_another_record(development_db, invalid):
    record_decision(development_db, "creator", "Question", ["A"])
    before = development_db.total_changes
    with pytest.raises(ValueError):
        evaluate_decision(development_db, "creator", invalid, "Résultat")
    assert development_db.total_changes == before


@pytest.mark.parametrize("options", ['"AB"', '{"A": true}', '[null, "A"]', '[]'])
def test_invalid_options_cannot_authorize_a_revision(development_db, options):
    decision = record_decision(development_db, "creator", "Question", ["B"])
    development_db.execute("UPDATE decision_journal SET options_json=?", (options,))
    before = development_db.total_changes
    with pytest.raises(ValueError):
        evaluate_decision(development_db, "creator", decision["id"], "Résultat", "A")
    assert development_db.total_changes == before


def test_decision_requires_text_and_a_real_change_for_revision(development_db):
    decision = record_decision(development_db, "creator", "Question", ["A"], "A")
    with pytest.raises(ValueError):
        evaluate_decision(development_db, "creator", decision["id"], {"outcome": "fake"})
    result = evaluate_decision(development_db, "creator", decision["id"], "Résultat", "  ")
    assert result["status"] == "evaluated"
    assert result["chosen_option"] == "A"


@pytest.mark.parametrize("changes", [
    {"confidence": bad} for bad in (True, "0.7", -1, 1.1, float("inf"), 10 ** 500)
] + [
    {"question": ["fabricated"]}, {"options": [None, "A"]}, {"options": ["a" * 501]},
    {"options": ["A", " A "]}, {"options": [str(i) for i in range(13)]},
    {"chosen_option": {}}, {"reasons": True}, {"evidence": "invalid"},
    {"evidence": [{"score": float("nan")}]}, {"evidence": ["\ud800"]},
])
def test_decision_input_cannot_silently_change_evidence(development_db, changes):
    data = {"question": "Pourquoi ?", "options": ["A", "B"], **changes}
    with pytest.raises(ValueError):
        record_decision(development_db, "creator", **data)
    assert not list_decisions(development_db, "creator")


@pytest.mark.parametrize("raw", [
    '[{"source":"A","source":"B"}]', '[NaN]', '[1e999]', '[' * 1200 + ']' * 1200,
])
def test_uncertain_decision_evidence_survives_without_being_presented_as_proof(development_db, raw):
    from cognition.shared_brain import get_shared_brain_snapshot

    db = development_db
    record_decision(db, "creator", "Comparaison", ["A", "B"])
    db.execute("UPDATE decision_journal SET evidence_json=?", (raw,))
    for row in (list_decisions(db, "creator")[0],
                get_shared_brain_snapshot(db, "creator")["decision_journal"][0]):
        assert row["evidence"] is None and not row["evidence_valid"]
        assert row["options"] == ["A", "B"]
    assert db.execute("SELECT evidence_json FROM decision_journal").fetchone()[0] == raw
