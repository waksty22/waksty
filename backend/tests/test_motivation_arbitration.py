import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.development import init_development_tables, record_preference
from learning.personal_goals import compare_learning_priorities


@pytest.fixture(params=["sqlite", "libsql"])
def goals(request, tmp_path):
    path = tmp_path / "goals.sqlite"
    if request.param == "libsql":
        from storage.libsql_adapter import adapt_libsql_connection
        db = adapt_libsql_connection(pytest.importorskip("libsql").connect(str(path)))
    else:
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE goals(id INTEGER PRIMARY KEY,user_id TEXT,title TEXT,status TEXT);
        CREATE TABLE goal_steps(id INTEGER PRIMARY KEY,goal_id INTEGER,status TEXT,evidence TEXT);
        INSERT INTO goals VALUES(1,'creator','Lecture','active'),(2,'creator','Chant','active'),
             (3,'other','Privé','active'),(4,'creator','Terminé','completed');
        INSERT INTO goal_steps VALUES(1,1,'pending',''),(2,1,'pending',''),(3,2,'pending',''),
             (4,3,'pending',''),(5,4,'completed','fait');
    """)
    init_development_tables(db)
    yield db, path
    db.close()


def test_choice_is_explained_isolated_stable_and_never_acts(goals, monkeypatch):
    import server
    db, path = goals
    owner = "creator"
    def compare():
        return compare_learning_priorities(db, owner, [2, 1])

    record_preference(db, "other", "learning_goal", "Lecture", "préférence privée")
    record_preference(db, owner, "couleur", "Chant", "domaine sans rapport")
    assert compare()["recommended_goal_id"] is None
    db.execute("UPDATE goal_steps SET status='completed',evidence='preuve' WHERE id=1")
    started = compare()
    assert started["recommended_goal_id"] == 1
    assert started["goals"][0]["completed_step_ids"] == [1]
    assert started["reason"] == "resume_evidenced_work"
    pref = record_preference(db, owner, "learning_goal", "Chant", "Choix documenté")
    db.commit()
    selected = compare()
    assert selected["recommended_goal_id"] == 2
    assert selected["reason"] == "documented_preference"
    assert selected["goals"][1]["preference_ids"] == [pref["id"]]
    assert selected["requires_supervisor_approval"] and selected["read_only"]
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", owner)
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    assert server.api_compare_priorities(server.PriorityComparison(goal_ids=[1, 2]), auth=owner) == selected
    record_preference(db, owner, "learning_goal", "Lecture", "Autre choix documenté")
    conflict = compare()
    assert conflict["recommended_goal_id"] is None
    assert conflict["reason"] == "conflicting_preferences"
    assert db.execute("SELECT COUNT(*) FROM goal_steps WHERE status='pending'").fetchone()[0] == 3


@pytest.mark.parametrize("ids", [[1, 1], [1, True], [1, 3], [1, 4], [1, 999], [2]])
def test_comparison_rejects_foreign_inactive_or_invalid_goals(goals, ids):
    with pytest.raises(ValueError):
        compare_learning_priorities(goals[0], "creator", ids)


def test_empty_proof_and_truncated_candidates_never_create_priorities(goals):
    db, _ = goals
    db.execute("UPDATE goal_steps SET status='completed' WHERE id=1")
    with pytest.raises(ValueError):
        compare_learning_priorities(db, "creator", [1, 2])
    db.execute("""WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<501)
                  INSERT INTO goal_steps(goal_id,status,evidence) SELECT 2,'pending','' FROM seq""")
    with pytest.raises(ValueError, match="Trop de preuves"):
        compare_learning_priorities(db, "creator", [1, 2])
