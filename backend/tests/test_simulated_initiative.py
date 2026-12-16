import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.development import (
    init_development_tables, record_affective_snapshot, suggested_initiative,
)
from learning.causal_learning import init_causal_learning_tables, record_observation


def test_disposition_adapts_to_experience_with_no_new_fact_or_action(tmp_path, monkeypatch):
    import server
    path = tmp_path / "disposition.db"
    monkeypatch.setattr(server, "DB_PATH", path)
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    init_development_tables(db)
    init_causal_learning_tables(db)
    source = record_observation(db, "creator", "variation de couleur", "rouge")
    assert suggested_initiative(db, "creator")["question"] is None
    for _ in range(3):
        record_affective_snapshot(db, "creator", {"curiosity": 70, "fear": 20})
        record_affective_snapshot(db, "other", {"curiosity": 10, "fear": 80})
    assert suggested_initiative(db, "other")["question"] is None
    record_affective_snapshot(db, "creator", {"fear": 100})
    db.commit()
    before = db.total_changes
    curious = suggested_initiative(db, "creator")
    assert curious["disposition"]["tendency"] == "curious"
    assert len(curious["disposition"]["evidence_ids"]) == 3
    assert curious["question"]["source_id"] == source["id"]
    assert db.total_changes == before
    for _ in range(3):
        record_affective_snapshot(db, "creator", {"curiosity": 10, "fear": 80})
    assert suggested_initiative(db, "creator")["question"] is None
    for _ in range(9):
        record_affective_snapshot(db, "creator", {"curiosity": 10, "fear": 80})
    db.commit()
    cautious = suggested_initiative(db, "creator")
    assert cautious["disposition"]["tendency"] == "cautious"
    assert cautious["question"]["prompt"] != curious["question"]["prompt"]
    assert cautious["read_only"] and cautious["requires_supervisor_approval"]
    db.close()
    assert server.api_initiative(auth="creator") == cautious
