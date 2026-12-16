"""Integration test using disposable storage, never production."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from learning.sensory import init_sensory_tables, record_observation, list_observations


def test_simulated_modalities_survive_restart(tmp_path):
    path = tmp_path / "simulated.sqlite3"
    with sqlite3.connect(path) as db:
        init_sensory_tables(db)
        for modality in ("audio", "vision"):
            record_observation(
                db, "simulation-only", modality, "Synthetic transport receipt",
                "simulated_peripheral", confidence=0.0,
                metadata={"simulated": True, "semantic_analysis_performed": False},
            )
    db.close()
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        rows = list_observations(db, "simulation-only")
        assert {row["modality"] for row in rows} == {"audio", "vision"}
        assert all(row["metadata"]["simulated"] is True for row in rows)
        assert all(row["confidence"] == 0 for row in rows)
        assert list_observations(db, "creator") == []
    db.close()
