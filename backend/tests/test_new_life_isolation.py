"""New life tests use only disposable local SQLite, including dormant journals."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cognition.cycle import CYCLE_STAGES, record_completed_cognitive_cycle
from cognition.shared_brain import get_shared_brain_snapshot
from learning.language import record_heard_word
from memory.conversation_outbox import enqueue_conversation_finalization


@pytest.fixture
def local(monkeypatch, tmp_path):
    import server
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("CHAPPIE_COGNITIVE_CYCLE_STORAGE", "1")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(server, "DB_PATH", tmp_path / "life.sqlite")
    monkeypatch.setattr(server, "CHAPPIE_OWNER_ID", "creator")
    monkeypatch.setattr(server, "STORAGE_MIGRATION_PENDING_CUTOVER", False)
    server.init_db()
    with server.db_connection() as db:
        for owner in ("creator", "other"):
            record_heard_word(db, owner, "ancien")
            db.execute("""INSERT INTO personal_vocabulary_history
                (user_id,word,previous_meaning,corrected_meaning,correction_evidence,corrected_at)
                VALUES(?,'ancien','avant','après','preuve','2026-01-01')""", (owner,))
            db.execute("""INSERT INTO object_property_history VALUES
                (NULL,?,'objet','couleur','rouge','bleu','taught',0.5,'avant','preuve','2026-01-01')""",
                       (owner,))
            db.execute("""INSERT INTO voice_profiles VALUES
                (NULL,?,'profil','[]','2026-01-01','2026-01-01')""", (owner,))
            enqueue_conversation_finalization(db, owner, 42)
            record_completed_cognitive_cycle(db, owner, "essai", {
                stage: {"operation": "simulation"} for stage in CYCLE_STAGES
            })
        db.commit()
    monkeypatch.setenv("CHAPPIE_COGNITIVE_CYCLE_STORAGE", "0")
    return server


TRACES = ("personal_vocabulary_history", "object_property_history", "personal_vocabulary",
          "conversation_finalization_outbox", "cognitive_cycle_runs", "cognitive_cycle_events")


def counts(db, owner):
    return [db.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?", (owner,)).fetchone()[0]
            for table in TRACES]


def test_empty_after_restart_no_replay_no_loss_for_another_owner(local):
    assert local.reset_chappie_life("creator")["reset"]
    local.init_db()
    with local.db_connection() as db:
        assert counts(db, "creator") == [0] * len(TRACES)
        assert counts(db, "other") == [1, 1, 1, 1, 1, 7]
        assert db.execute("SELECT COUNT(*) FROM voice_profiles").fetchone()[0] == 2
        assert get_shared_brain_snapshot(db, "creator")["vocabulary"] == []
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        record_heard_word(db, "creator", "nouveau")
        db.commit()
    with local.db_connection() as db:
        learned = get_shared_brain_snapshot(db, "creator")["vocabulary"]
        assert [(word["word"], word["state"]) for word in learned] == [("nouveau", "heard")]


def test_interrupted_reset_rolls_back_every_trace(local):
    with local.db_connection() as db:
        db.execute("""CREATE TRIGGER fail_reset BEFORE INSERT ON journal
            WHEN NEW.kind='reset' BEGIN SELECT RAISE(ABORT, 'interruption'); END""")
        db.commit()
    with pytest.raises(sqlite3.IntegrityError, match="interruption"):
        local.reset_chappie_life("creator")
    with local.db_connection() as db:
        assert counts(db, "creator") == counts(db, "other") == [1, 1, 1, 1, 1, 7]


def test_inconsistent_cycle_ownership_never_cascades_into_another_account(local):
    with local.db_connection() as db:
        db.execute("UPDATE cognitive_cycle_events SET user_id='other' WHERE user_id='creator'")
        db.commit()
    with pytest.raises(RuntimeError):
        local.reset_chappie_life("creator")
    with local.db_connection() as db:
        assert counts(db, "other")[-1] == 14
        assert counts(db, "creator")[:5] == [1] * 5


def test_local_reset_refuses_another_storage_before_connecting(local, monkeypatch):
    monkeypatch.setenv("CHAPPIE_STORAGE_BACKEND", "turso")
    monkeypatch.setattr(local, "open_storage_connection", lambda *_: pytest.fail("unexpected connection"))
    with pytest.raises(RuntimeError, match="SQLite local"):
        local.reset_chappie_life("creator")
