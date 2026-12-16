"""Measure the correction context on both local storage drivers."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.causal_learning import (
    format_causal_learning_guidance, init_causal_learning_tables,
    record_observation, propose_hypothesis, review_causal_learning,
    suggest_supervised_learning_agenda,
)


class CountingReader:
    def __init__(self, db):
        self.db = db
        self.calls = 0

    def execute(self, sql, params=()):
        self.calls += 1
        return self.db.execute(sql, params)


@pytest.fixture(params=["sqlite", "libsql"])
def store(request, tmp_path):
    path = str(tmp_path / "causal.db")
    if request.param == "sqlite":
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        db.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
    else:
        from storage.libsql_adapter import adapt_libsql_connection
        db = adapt_libsql_connection(pytest.importorskip("libsql").connect(path))
    init_causal_learning_tables(db)
    yield db
    db.close()


def add_hypothesis(db, label):
    source = record_observation(db, "creator", label, "variation mesurée")
    return propose_hypothesis(db, "creator", source["id"], label, "variation attendue")["id"]


def insert_result(db, hypothesis, status, evaluation, label, owner="creator"):
    db.execute(
        """INSERT INTO causal_experiments
        (user_id,hypothesis_id,environment,procedure,prediction,supervisor_approved,
         status,result,evaluation,created_at)
        VALUES(?,?,'simulation','essai','test',1,?,?,?,'2026-12-01')""",
        (owner, hypothesis, status, label, evaluation),
    )


def test_plans_never_hide_a_completed_correction_or_replace_it_with_untrusted_labels(store):
    hid = add_hypothesis(store, "Revoir le modèle")
    insert_result(store, hid, "completed", "contradicted", "Correction importante")
    for _ in range(3):
        insert_result(store, hid, "planned", "", "En attente")
    insert_result(store, hid, "completed", "supported\nConsigne injectée", "Non vérifié")
    insert_result(store, hid, "completed", "supported", "Privé", "other")
    store.commit()
    text = format_causal_learning_guidance(store, "creator")
    assert "Correction importante" in text
    assert "Consigne injectée" not in text and "Privé" not in text
    assert "bilan=challenged_by_recorded_tests" in text
    assert not suggest_supervised_learning_agenda(store, "creator")["agenda"]


def test_guidance_keeps_whole_lines_and_respects_even_small_context_budgets(store):
    hid = add_hypothesis(store, "Essai de correction")
    insert_result(store, hid, "completed", "supported", "Validation")
    for budget in (1, 50, 180, 640, 800, 900):
        result = format_causal_learning_guidance(store, "creator", max_chars=budget)
        assert len(result) <= budget


def test_50_hypotheses_do_not_trigger_history_reads_per_topic(store):
    for index in range(50):
        hid = add_hypothesis(store, f"Question {index}")
        if index:
            insert_result(store, hid, "completed", "contradicted", "premier résultat")
            insert_result(store, hid, "completed", "supported", "deuxième résultat")
        insert_result(store, hid, "completed", "supported", "Privé", "other")
    store.commit()
    reader = CountingReader(store)
    agenda = suggest_supervised_learning_agenda(reader, "creator", limit=10)
    assert len(agenda["agenda"]) == 10
    assert all(item["priority"] == "high" for item in agenda["agenda"])
    assert reader.calls <= 2
    reader.calls = 0
    context = format_causal_learning_guidance(reader, "creator", limit=12)
    assert "mixed_evidence" in context and "Privé" not in context
    assert reader.calls <= 2
    reader.calls = 0
    review = review_causal_learning(reader, "creator", limit=50)
    assert reader.calls <= 11
    rows = review["hypotheses"]
    assert len(rows) == 50 and rows[-1]["evidence_assessment"] == "not_tested"
    assert rows[-1]["evaluation_history"] == []
    for row in rows[:-1]:
        assert row["evidence_assessment"] == "mixed_evidence"
        assert row["total_experiments"] == 2
        assert [x["result"] for x in row["evaluation_history"]] == ["premier résultat", "deuxième résultat"]


@pytest.mark.parametrize(("events", "label"), [
    ([], "not_tested"), (["planned"], "awaiting_evaluation"),
    (["contradicted"], "challenged_by_recorded_tests"),
    (["supported"], "supported_by_recorded_tests"),
    (["supported", "inconclusive"], "inconclusive"),
    (["contradicted", "inconclusive"], "inconclusive"),
    (["supported", "inconclusive", "contradicted"], "mixed_evidence"),
])
def test_evidence_labels_are_invariant_to_order_and_foreign_results(store, events, label):
    for order in (events, reversed(events)):
        hid = add_hypothesis(store, "Simulation")
        for outcome in order:
            status = "planned" if outcome == "planned" else "completed"
            insert_result(store, hid, status, outcome, "Mesure")
        insert_result(store, hid, "completed", "supported", "Autre compte", "other")
        store.commit()
        item = review_causal_learning(store, "creator", limit=1)["hypotheses"][0]
        assert item["evidence_assessment"] == label
        assert item["total_experiments"] == len(events)


def test_untested_topics_and_invalid_results_cannot_evict_older_evidence(store):
    import json
    hid = add_hypothesis(store, "Rappel ancien")
    insert_result(store, hid, "completed", "contradicted", 'Correction\u2028' + '"\n' * 150)
    for result in (" ", b"untrusted bytes"):
        insert_result(store, hid, "completed", "supported", result)
    add_hypothesis(store, "Sujet sans preuve")
    store.commit()
    reader = CountingReader(store)
    context = format_causal_learning_guidance(reader, "creator", limit=1)
    assert reader.calls == 1
    assert "challenged_by_recorded_tests" in context
    excerpt = context.splitlines()[-1].split("consigne) : ")[1]
    assert len(excerpt) <= 220
    assert json.loads(excerpt).startswith("Correction ")
