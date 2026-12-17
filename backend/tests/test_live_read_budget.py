"""Adapter call budgets and evidence equality, with no voice provider."""
from contextlib import closing
import sqlite3

import libsql
import pytest

from learning.causal_learning import format_supervised_learning_agenda, record_observation as causal
from learning.personal_goals import learning_context_agenda, suggest_personal_learning_goals
from learning.perception_fusion import init_perception_fusion_tables, link_temporally_cooccurring_observation
from learning.sensory import init_sensory_tables, record_observation
from storage.libsql_adapter import LibSQLConnectionAdapter


class Count:
    def __init__(self, db):
        self.db = db
        self.calls = 0

    def execute(self, query, params=()):
        self.calls += 1
        return self.db.execute(query, params)


@pytest.mark.parametrize("native", [False, True])
def test_batched_fusion_replay_preserves_review_order_evidence_and_rollback(tmp_path, native):
    path = str(tmp_path / "perception.sqlite")
    with closing(LibSQLConnectionAdapter(libsql.connect(path)) if native else sqlite3.connect(path)) as db:
        if not native:
            db.row_factory = sqlite3.Row
        init_sensory_tables(db)
        init_perception_fusion_tables(db)
        audio = record_observation(db, "creator", "audio", "bleu", "transcription")["observation_id"]
        meter = Count(db)
        assert not link_temporally_cooccurring_observation(meter, "creator", audio)
        assert meter.calls == 1
        ids = [record_observation(db, "creator", "vision", f"tasse {i}", "camera")["observation_id"]
               for i in range(20)]
        db.execute("UPDATE sensory_observations SET created_at='2026-01-01T10:00:00Z'")
        db.commit()
        meter.calls = 0
        first = link_temporally_cooccurring_observation(meter, "creator", audio)
        assert meter.calls == 2 and all(r["created"] for r in first)
        assert [r["vision_observation_id"] for r in first] == ids[::-1]
        db.rollback()
        assert db.execute("SELECT COUNT(*) FROM perception_fusion_candidates").fetchone()[0] == 0
        rows = link_temporally_cooccurring_observation(db, "creator", audio)
        db.execute("UPDATE perception_fusion_candidates SET status='rejected' WHERE id=?", (rows[1]["id"],))
        db.commit()
        meter.calls = 0
        replay = link_temporally_cooccurring_observation(meter, "creator", audio)
        assert meter.calls == 3 and all(not r["created"] for r in replay)
        assert replay[1]["status"] == "rejected" and not replay[1]["requires_validation"]
        assert [r["id"] for r in rows] == [r["id"] for r in replay]
        with pytest.raises(ValueError):
            link_temporally_cooccurring_observation(db, "other", audio)


def test_prompt_projects_recent_hypotheses_and_reuses_one_agenda_without_cache(tmp_path, monkeypatch):
    import server
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "history.sqlite")
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    server.init_db()
    with server.db_connection() as db:
        for i in range(12):
            item = causal(db, "creator", f"test {i}", "résultat")
            server.propose_hypothesis(db, "creator", item["id"], f"cause {i}", "effet potentiel")
        for i in range(10):
            causal(db, "creator", f"observation {i}", "résultat")
        db.commit()
        meter = Count(db)
        examples, hypotheses = server._recent_learning_examples(meter, "creator")
        assert not examples and meter.calls == 1
        assert [x["statement"] for x in hypotheses] == [f"cause {i}" for i in range(11, 6, -1)]
        assert server._recent_learning_examples(db, "other") == ([], [])
        meter.calls = 0
        combined = learning_context_agenda(meter, "creator")
        combined_calls = meter.calls
        meter.calls = 0
        assert combined == (format_supervised_learning_agenda(meter, "creator"),
                            suggest_personal_learning_goals(meter, "creator"))
        assert meter.calls - combined_calls == 2
        item = causal(db, "creator", "nouveau test", "résultat")
        server.propose_hypothesis(db, "creator", item["id"], "nouvelle preuve", "effet potentiel")
        assert "nouvelle preuve" in learning_context_agenda(db, "creator")[0]
