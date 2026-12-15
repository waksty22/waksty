from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from memory.knowledge_acquisition import _safe_score, retrieve_acquired_knowledge
from learning.causal_learning import init_causal_learning_tables, record_observation
from learning.perception_fusion import review_perception_fusion


def test_optional_missing_knowledge_tables_are_tolerated():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    result = retrieve_acquired_knowledge(db, "creator")
    assert result["items"] == []
    assert result["read_only"] is True
    db.close()


def test_knowledge_retrieval_does_not_hide_missing_columns():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE memories_v19 (user_id TEXT)")
    with pytest.raises(sqlite3.OperationalError, match="no such column"):
        retrieve_acquired_knowledge(db, "creator")
    db.close()


@pytest.mark.parametrize("confidence", ["0.7", "1", "0", True, None, {}, []])
def test_causal_confidence_rejects_implicit_or_invalid_types(confidence):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    init_causal_learning_tables(db)
    with pytest.raises(ValueError):
        record_observation(
            db, "creator", "un événement", "un résultat",
            confidence=confidence,
        )
    assert db.execute("SELECT COUNT(*) FROM causal_observations").fetchone()[0] == 0
    db.close()


@pytest.mark.parametrize("candidate_id", ["1", 1.0, True, None, {}, []])
def test_perception_review_rejects_coerced_candidate_ids(candidate_id):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    with pytest.raises(ValueError, match="Identifiant de rapprochement"):
        review_perception_fusion(
            db, "creator", candidate_id, "confirm", "preuve explicite"
        )
    db.close()


def test_perception_review_accepts_real_integer_id_only_after_lookup():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("""
        CREATE TABLE perception_fusion_candidates (
            id INTEGER PRIMARY KEY, user_id TEXT, status TEXT, evidence_json TEXT
        )
    """)
    db.execute(
        "INSERT INTO perception_fusion_candidates VALUES (1,'creator','candidate','{}')"
    )
    result = review_perception_fusion(db, "creator", 1, "confirm", "preuve explicite")
    assert result["status"] == "confirmed"
    assert result["world_knowledge_promoted"] is False
    db.close()



def test_invalid_assessment_score_is_not_fabricated_as_zero():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE memories_v19 (
            id INTEGER PRIMARY KEY, user_id TEXT, category TEXT, content TEXT,
            source_type TEXT, confidence REAL, importance INTEGER,
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY, user_id TEXT, actor TEXT, event_type TEXT,
            content TEXT, happened_at TEXT, source_conversation_id INTEGER
        );
        CREATE TABLE competency_tests (
            id INTEGER PRIMARY KEY, user_id TEXT, test_name TEXT, passed,
            score, details TEXT, tested_at TEXT
        );
        INSERT INTO competency_tests
            (id,user_id,test_name,passed,score,details,tested_at)
        VALUES
            (1,'creator','vocabulaire',1,'score inconnu',
             '{"source":"supervised_assessment","supervisor_approved":true}',
             '2026-11-24T00:00:00+00:00');
    """)
    result = retrieve_acquired_knowledge(db, "creator")
    assessment = result["items"][0]
    assert assessment["status"] == "supervised_assessment_not_validated"
    assert assessment["score"] is None
    db.close()



@pytest.mark.parametrize("bad_score", [True, "85", None, float("nan"), float("inf"), -1, 101])
def test_assessment_score_requires_finite_numeric_value_in_range(bad_score):
    assert _safe_score(bad_score) is None


@pytest.mark.parametrize("valid_score", [0, 70, 85.5, 100])
def test_assessment_score_preserves_valid_numeric_value(valid_score):
    assert _safe_score(valid_score) == float(valid_score)


@pytest.mark.parametrize(
    "details",
    [
        '{"source":"supervised_assessment","supervisor_approved":true,"extra":NaN}',
        '{"source":"supervised_assessment","supervisor_approved":true,"extra":Infinity}',
        '{"nested":' * 1200 + '0' + '}' * 1200,
        '{"source":"supervised_assessment","supervisor_approved":true,"padding":"' + ('x' * 40000) + '"}',
    ],
)
def test_assessment_retrieval_rejects_non_strict_or_deep_json_details(details):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE memories_v19 (
            id INTEGER PRIMARY KEY, user_id TEXT, category TEXT, content TEXT,
            source_type TEXT, confidence REAL, importance INTEGER,
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE autobiographical_events (
            id INTEGER PRIMARY KEY, user_id TEXT, actor TEXT, event_type TEXT,
            content TEXT, happened_at TEXT, source_conversation_id INTEGER
        );
        CREATE TABLE competency_tests (
            id INTEGER PRIMARY KEY, user_id TEXT, test_name TEXT, passed,
            score, details TEXT, tested_at TEXT
        );
    """)
    db.execute(
        "INSERT INTO competency_tests "
        "(id,user_id,test_name,passed,score,details,tested_at) "
        "VALUES (1,'creator','vocabulaire',1,95,?,'2026-11-24T00:00:00+00:00')",
        (details,),
    )
    result = retrieve_acquired_knowledge(db, "creator")
    assert len(result["items"]) == 1
    assert result["items"][0]["status"] == "assessment_provenance_unconfirmed"
    assert result["items"][0].get("validated") is not True
    db.close()


@pytest.mark.parametrize(("extra", "proof", "expected"), [
    ('"supervisor_approved":false,', '"Résultat vérifié par le superviseur."', "assessment_provenance_unconfirmed"),
    ('"source":"model_generated",', '"Résultat vérifié par le superviseur."', "assessment_provenance_unconfirmed"),
    ('"nested":{"key":1,"key":2},', '"Résultat vérifié par le superviseur."', "assessment_provenance_unconfirmed"),
    ('"goal_id":1e999,', '"Résultat vérifié par le superviseur."', "assessment_provenance_unconfirmed"),
    ('"extra":"\\ud800",', '"Résultat vérifié par le superviseur."', "assessment_provenance_unconfirmed"),
    ('', '""', "supervised_assessment_not_validated"),
    ('', '"oui"', "supervised_assessment_not_validated"),
    ('', '["approbation"]', "supervised_assessment_not_validated"),
    ('', '"Résultat vérifié par le superviseur."', "supervised_skill_validated"),
])
def test_same_proof_status_after_restart_in_recall_profile_and_shared_context(
    tmp_path, extra, proof, expected,
):
    import json
    from contextlib import closing
    from cognition.shared_brain import get_shared_brain_snapshot, format_shared_brain_context
    from cognition.skill_evidence import build_validated_skill_data

    path = tmp_path / "assessment.db"
    raw = ('{' + extra + '"source":"supervised_assessment","supervisor_approved":true,'
           '"evidence":' + proof + '}')
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TABLE competency_tests (
            id INTEGER PRIMARY KEY, user_id TEXT, test_name TEXT, passed INTEGER,
            score REAL, details TEXT, tested_at TEXT)""")
        db.execute("""INSERT INTO competency_tests VALUES
            (1, 'creator', 'mots:vocabulaire', 1, 95, ?, '2026-01-08')""", (raw,))
        db.commit()
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        before = db.total_changes
        result = retrieve_acquired_knowledge(db, "creator")
        assert result["items"][0]["status"] == expected
        snapshot = get_shared_brain_snapshot(db, "creator")
        assert snapshot["competency_tests"][0]["assessment_status"] == expected
        assert expected in format_shared_brain_context(snapshot)
        json.dumps([snapshot, result], allow_nan=False, ensure_ascii=False).encode("utf-8")
        raw_row = dict(db.execute("SELECT * FROM competency_tests").fetchone())
        for row in (raw_row, snapshot["competency_tests"][0]):
            assert build_validated_skill_data([row])[1] == int(expected == "supervised_skill_validated")
        assert db.total_changes == before
        assert raw_row["details"] == raw
