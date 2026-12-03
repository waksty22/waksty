import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from learning.causal_learning import (
    init_causal_learning_tables,
    record_observation,
    propose_hypothesis,
    plan_experiment,
    evaluate_experiment,
    list_causal_learning,
    review_causal_learning,
    suggest_supervised_learning_agenda,
)


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_causal_learning_tables(connection)
    yield connection
    connection.close()


def seed_hypothesis(db, user="creator"):
    observation = record_observation(
        db, user, "une balle tombe", "elle touche le sol",
        context="balle lâchée à faible hauteur",
        source_type="observed", confidence=0.8,
    )
    hypothesis = propose_hypothesis(
        db, user, observation["id"],
        "La balle tombe lorsqu'on la lâche",
        "elle atteint le sol", confidence=0.4,
    )
    return observation, hypothesis


def test_observation_keeps_provenance(db):
    observation, _ = seed_hypothesis(db)
    assert observation["source_type"] == "observed"
    assert observation["confidence"] == 0.8


def test_hypothesis_requires_existing_owned_observation(db):
    with pytest.raises(ValueError):
        propose_hypothesis(db, "creator", 999, "hypothèse", "effet")


def test_user_cannot_reference_another_users_observation(db):
    observation, _ = seed_hypothesis(db, "alice")
    with pytest.raises(ValueError):
        propose_hypothesis(db, "bob", observation["id"], "hypothèse", "effet")


def test_experiment_requires_explicit_supervisor_approval(db):
    _, hypothesis = seed_hypothesis(db)
    with pytest.raises(ValueError):
        plan_experiment(
            db, "creator", hypothesis["id"], "simulation",
            "lâcher une balle virtuelle", "elle tombe", False,
        )


def test_experiment_rejects_unsafe_environment(db):
    _, hypothesis = seed_hypothesis(db)
    with pytest.raises(ValueError):
        plan_experiment(
            db, "creator", hypothesis["id"], "real_world",
            "action non contrôlée", "résultat", True,
        )


def test_supervised_simulation_can_be_planned(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "lâcher une balle virtuelle", "elle touche le sol", True,
    )
    assert experiment["status"] == "planned"
    assert db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()["status"] == "testing"
    assert experiment["supervisor_approved"] is True


def test_supported_result_increases_confidence(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "test virtuel", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", experiment["id"], "la balle touche le sol", "supported"
    )
    assert result["confidence"] > result["previous_confidence"]
    assert result["status"] == "supported"


def test_contradicted_result_reduces_confidence(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "test virtuel", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", experiment["id"], "la balle est restée immobile", "contradicted"
    )
    assert result["confidence"] < result["previous_confidence"]
    assert result["status"] == "contradicted"


def test_mixed_supported_and_contradicted_results_remain_uncertain(db):
    _, hypothesis = seed_hypothesis(db)

    supported = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "premier essai virtuel", "la balle tombe", True,
    )
    evaluate_experiment(
        db, "creator", supported["id"], "la balle touche le sol", "supported"
    )

    contradicted = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "second essai virtuel avec conditions différentes", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", contradicted["id"], "la balle reste immobile", "contradicted"
    )

    current = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    review = review_causal_learning(db, "creator")

    assert result["status"] == "uncertain"
    assert current["status"] == "uncertain"
    assert review["hypotheses"][0]["evidence_assessment"] == "mixed_evidence"
    assert review["hypotheses"][0]["evidence_counts"] == {
        "supported": 1, "contradicted": 1, "inconclusive": 0,
    }
    assert review["history_is_preserved"] is True


def test_planning_new_experiment_preserves_mixed_evidence_uncertainty(db):
    _, hypothesis = seed_hypothesis(db)
    for evaluation, result in (
        ("supported", "la balle tombe"),
        ("contradicted", "la balle reste immobile"),
    ):
        experiment = plan_experiment(
            db, "creator", hypothesis["id"], "simulation",
            f"essai {evaluation}", "la balle tombe", True,
        )
        evaluate_experiment(db, "creator", experiment["id"], result, evaluation)

    planned = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "troisième essai virtuel", "la balle tombe", True,
    )
    stored = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    review = review_causal_learning(db, "creator")
    item = review["hypotheses"][0]

    assert planned["status"] == "planned"
    assert stored["status"] == "uncertain"
    assert item["status"] == "uncertain"
    assert item["evidence_assessment"] == "mixed_evidence"
    assert item["planned_experiments_count"] == 1
    assert review["history_is_preserved"] is True


def test_planning_new_experiment_preserves_inconclusive_uncertainty(db):
    _, hypothesis = seed_hypothesis(db)
    first = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "premier essai virtuel", "la balle tombe", True,
    )
    evaluate_experiment(
        db, "creator", first["id"], "résultat ambigu", "inconclusive"
    )

    plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "deuxième essai virtuel", "la balle tombe", True,
    )

    stored = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    item = review_causal_learning(db, "creator")["hypotheses"][0]
    assert stored["status"] == "uncertain"
    assert item["status"] == "uncertain"
    assert item["evidence_assessment"] == "inconclusive"


def test_inconclusive_result_does_not_change_confidence(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "test virtuel", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", experiment["id"], "résultat ambigu", "inconclusive"
    )
    assert result["confidence"] == result["previous_confidence"]
    assert result["status"] == "uncertain"


def test_experiment_cannot_be_evaluated_twice(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "test virtuel", "la balle tombe", True,
    )
    first = evaluate_experiment(
        db, "creator", experiment["id"], "elle tombe", "supported"
    )
    with pytest.raises(ValueError):
        evaluate_experiment(db, "creator", experiment["id"], "elle tombe", "supported")

    hypothesis_row = db.execute(
        "SELECT confidence, evidence_count FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    experiment_row = db.execute(
        "SELECT status, evaluation FROM causal_experiments WHERE id=?",
        (experiment["id"],),
    ).fetchone()
    assert hypothesis_row["confidence"] == first["confidence"]
    assert hypothesis_row["evidence_count"] == 1
    assert experiment_row["status"] == "completed"
    assert experiment_row["evaluation"] == "supported"


def test_dashboard_is_scoped_to_user(db):
    seed_hypothesis(db, "alice")
    assert list_causal_learning(db, "bob") == {
        "observations": [], "hypotheses": [], "experiments": []
    }



@pytest.mark.parametrize("bad", [None, 7, True, {}, []])
def test_observation_rejects_non_text_evidence_without_writing(db, bad):
    with pytest.raises(ValueError):
        record_observation(db, "creator", "événement", "résultat", evidence=bad)
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [True, False])
def test_causal_confidence_rejects_boolean_values(db, bad):
    with pytest.raises(ValueError):
        record_observation(db, "creator", "événement", "résultat", confidence=bad)
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [None, "", "   ", 7, True, {}, []])
def test_causal_observation_rejects_invalid_user_identity(db, bad):
    with pytest.raises(ValueError):
        record_observation(db, bad, "événement", "résultat")
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0


def test_causal_observation_rejects_oversized_user_identity_without_writing(db):
    with pytest.raises(ValueError):
        record_observation(db, "u" * 81, "événement", "résultat")
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, "5", None])
def test_causal_review_rejects_invalid_limit(db, bad):
    from learning.causal_learning import review_causal_learning
    with pytest.raises(ValueError):
        review_causal_learning(db, "creator", limit=bad)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), "nan", "inf"])
def test_causal_confidence_rejects_non_finite_values_without_writing(db, bad):
    with pytest.raises(ValueError, match="invalide|finie"):
        record_observation(
            db, "creator", "événement", "résultat", confidence=bad
        )
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0



def _insert_causal_experiment(db, user, hypothesis_id, status, evaluation, index):
    created = f"2026-01-{(index % 28) + 1:02d}T00:00:00+00:00"
    db.execute(
        """
        INSERT INTO causal_experiments
            (user_id, hypothesis_id, environment, procedure, prediction,
             supervisor_approved, status, result, evaluation, created_at, completed_at)
        VALUES (?, ?, 'simulation', 'test', 'prediction', 1, ?, 'reported', ?, ?, ?)
        """,
        (
            user,
            hypothesis_id,
            status,
            evaluation,
            created,
            created if status == "completed" else None,
        ),
    )


def test_causal_review_aggregates_full_history_beyond_detail_limit(db):
    _, hypothesis = seed_hypothesis(db)
    _insert_causal_experiment(
        db, "creator", hypothesis["id"], "completed", "supported", 0
    )
    for index in range(1, 201):
        _insert_causal_experiment(
            db, "creator", hypothesis["id"], "completed", "contradicted", index
        )

    review = review_causal_learning(db, "creator")
    item = review["hypotheses"][0]
    assert item["total_experiments"] == 201
    assert item["history_truncated"] is True
    assert len(item["evaluation_history"]) == 200
    assert item["evidence_counts"] == {
        "supported": 1,
        "contradicted": 200,
        "inconclusive": 0,
    }
    assert item["evidence_assessment"] == "mixed_evidence"
    assert item["evaluation_history"][0]["evaluation"] == "contradicted"


def test_causal_agenda_sees_old_planned_experiment_outside_detail_window(db):
    _, hypothesis = seed_hypothesis(db)
    _insert_causal_experiment(
        db, "creator", hypothesis["id"], "planned", "", 0
    )
    for index in range(1, 201):
        _insert_causal_experiment(
            db, "creator", hypothesis["id"], "completed", "supported", index
        )

    review = review_causal_learning(db, "creator")
    item = review["hypotheses"][0]
    assert item["planned_experiments_count"] == 1
    assert item["history_truncated"] is True

    agenda = suggest_supervised_learning_agenda(db, "creator")
    assert all(
        entry["source_id"] != hypothesis["id"]
        for entry in agenda["agenda"]
        if entry["kind"] == "review_hypothesis"
    )


def test_mixed_evidence_remains_uncertain_when_supported_result_is_latest(db):
    _, hypothesis = seed_hypothesis(db)

    contradicted = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "premier essai virtuel contradictoire", "la balle tombe", True,
    )
    evaluate_experiment(
        db, "creator", contradicted["id"], "la balle reste immobile", "contradicted"
    )

    supported = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "second essai virtuel favorable", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", supported["id"], "la balle touche le sol", "supported"
    )

    current = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    assert result["status"] == "uncertain"
    assert current["status"] == "uncertain"


def test_mixed_evidence_remains_uncertain_after_inconclusive_followup(db):
    _, hypothesis = seed_hypothesis(db)

    for procedure, observed, evaluation in (
        ("premier essai favorable", "la balle touche le sol", "supported"),
        ("second essai contradictoire", "la balle reste immobile", "contradicted"),
        ("troisième essai ambigu", "résultat non déterminé", "inconclusive"),
    ):
        experiment = plan_experiment(
            db, "creator", hypothesis["id"], "simulation",
            procedure, "la balle tombe", True,
        )
        result = evaluate_experiment(
            db, "creator", experiment["id"], observed, evaluation
        )

    current = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    review = review_causal_learning(db, "creator")
    assert result["status"] == "uncertain"
    assert current["status"] == "uncertain"
    assert review["hypotheses"][0]["evidence_assessment"] == "mixed_evidence"
    assert review["hypotheses"][0]["evidence_counts"] == {
        "supported": 1, "contradicted": 1, "inconclusive": 1,
    }

def test_concurrent_causal_evaluation_uses_latest_locked_confidence(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "essai favorable", "la balle tombe", True,
    )

    class ConcurrentConfidenceUpdate:
        def __init__(self, connection):
            self.connection = connection
            self.injected = False

        def execute(self, sql, params=()):
            if (
                sql.lstrip().startswith("UPDATE causal_experiments SET status='completed'")
                and not self.injected
            ):
                self.injected = True
                self.connection.execute(
                    "UPDATE causal_hypotheses SET confidence=0.6 WHERE id=? AND user_id=?",
                    (hypothesis["id"], "creator"),
                )
            return self.connection.execute(sql, params)

        def commit(self):
            return self.connection.commit()

    result = evaluate_experiment(
        ConcurrentConfidenceUpdate(db),
        "creator",
        experiment["id"],
        "la balle touche le sol",
        "supported",
    )

    # The supported update must be based on 0.6 (the latest committed value),
    # not 0.4 (the stale value read before the concurrent update).
    assert result["previous_confidence"] == 0.6
    assert result["confidence"] == 0.7
    stored = db.execute(
        "SELECT confidence, evidence_count FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    assert stored["confidence"] == 0.7
    assert stored["evidence_count"] == 1




def test_inconclusive_evidence_remains_uncertain_after_supported_followup(db):
    _, hypothesis = seed_hypothesis(db)
    inconclusive = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "premier essai ambigu", "la balle tombe", True,
    )
    evaluate_experiment(
        db, "creator", inconclusive["id"], "résultat indéterminé", "inconclusive"
    )

    supported = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "second essai favorable", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", supported["id"], "la balle touche le sol", "supported"
    )

    stored = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    review = review_causal_learning(db, "creator")
    assert result["status"] == "uncertain"
    assert stored["status"] == "uncertain"
    assert review["hypotheses"][0]["evidence_assessment"] == "supported_by_recorded_tests"
    assert review["hypotheses"][0]["evidence_counts"] == {
        "supported": 1, "contradicted": 0, "inconclusive": 1,
    }


def test_inconclusive_evidence_remains_uncertain_after_contradicted_followup(db):
    _, hypothesis = seed_hypothesis(db)
    inconclusive = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "premier essai ambigu", "la balle tombe", True,
    )
    evaluate_experiment(
        db, "creator", inconclusive["id"], "résultat indéterminé", "inconclusive"
    )

    contradicted = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "second essai contradictoire", "la balle tombe", True,
    )
    result = evaluate_experiment(
        db, "creator", contradicted["id"], "la balle reste immobile", "contradicted"
    )

    stored = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    assert result["status"] == "uncertain"
    assert stored["status"] == "uncertain"



def test_planning_experiment_rolls_back_insert_when_hypothesis_update_fails(db):
    _, hypothesis = seed_hypothesis(db)
    db.execute("""
        CREATE TRIGGER reject_hypothesis_status_update
        BEFORE UPDATE ON causal_hypotheses
        BEGIN
            SELECT RAISE(ABORT, 'hypothesis update rejected');
        END;
    """)
    db.commit()
    db.execute("BEGIN")

    with pytest.raises(sqlite3.IntegrityError):
        plan_experiment(
            db, "creator", hypothesis["id"], "simulation",
            "test virtuel", "résultat attendu", True,
        )

    assert db.execute("SELECT COUNT(*) FROM causal_experiments").fetchone()[0] == 0
    stored = db.execute(
        "SELECT status FROM causal_hypotheses WHERE id=?", (hypothesis["id"],)
    ).fetchone()
    assert stored["status"] == "proposed"
    assert db.in_transaction is True
    db.commit()


def test_evaluating_experiment_rolls_back_completion_when_hypothesis_update_fails(db):
    _, hypothesis = seed_hypothesis(db)
    experiment = plan_experiment(
        db, "creator", hypothesis["id"], "simulation",
        "test virtuel", "la balle tombe", True,
    )
    before = db.execute(
        "SELECT confidence, evidence_count FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    db.execute("""
        CREATE TRIGGER reject_hypothesis_evaluation_update
        BEFORE UPDATE ON causal_hypotheses
        BEGIN
            SELECT RAISE(ABORT, 'hypothesis evaluation update rejected');
        END;
    """)
    db.commit()
    db.execute("BEGIN")

    with pytest.raises(sqlite3.IntegrityError):
        evaluate_experiment(
            db, "creator", experiment["id"], "la balle touche le sol", "supported"
        )

    stored_experiment = db.execute(
        "SELECT status, result, evaluation FROM causal_experiments WHERE id=?",
        (experiment["id"],),
    ).fetchone()
    stored_hypothesis = db.execute(
        "SELECT confidence, evidence_count FROM causal_hypotheses WHERE id=?",
        (hypothesis["id"],),
    ).fetchone()
    assert dict(stored_experiment) == {
        "status": "planned", "result": "", "evaluation": "",
    }
    assert dict(stored_hypothesis) == dict(before)
    assert db.in_transaction is True
    db.commit()
