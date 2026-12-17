"""Regression tests for the SQL work on the Live response path."""
import sqlite3
from contextlib import contextmanager

from cognition.shared_brain import TABLES, get_shared_brain_snapshot
from learning.language import (
    init_language_tables, record_confirmed_turn_learning, record_heard_text,
)
from memory.autobiographical import (
    init_autobiographical_tables, list_autobiographical_events, sync_autobiographical_events,
)
from memory.conversation_outbox import (
    enqueue_conversation_finalization, init_conversation_finalization_outbox,
    list_pending_conversation_finalizations,
)
from storage.libsql_adapter import LibSQLConnectionAdapter


@contextmanager
def _database():
    raw = sqlite3.connect(":memory:")
    try:
        raw.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        raw.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 999)
        statements = []
        raw.set_trace_callback(statements.append)
        yield LibSQLConnectionAdapter(raw), statements
    finally:
        raw.close()


def test_recent_episodes_verify_sources_once_per_page_before_and_after_limit():
    with _database() as (db, statements):
        db.execute("CREATE TABLE conversations(id INTEGER PRIMARY KEY, user_id, role, content, created_at)")
        init_autobiographical_tables(db)
        for i in range(1, 16):
            db.execute(
                "INSERT INTO conversations VALUES (?, 'a', 'user', ?, ?)",
                (i, f" archive {i} ", f"2026-01-{i:02}"),
            )
        sync_autobiographical_events(db, "a", include_counts=False)
        db.execute("UPDATE conversations SET user_id='b' WHERE id=15")
        db.execute("UPDATE conversations SET role='assistant' WHERE id=14")
        db.execute("UPDATE conversations SET content='edited' WHERE id=13")
        db.execute("UPDATE conversations SET created_at='2025-01-01' WHERE id=12")
        db.execute("DELETE FROM conversations WHERE id=11")
        statements.clear()
        recent = list_autobiographical_events(db, "a", 8)
        assert [e["source_conversation_id"] for e in recent] == list(range(10, 2, -1))
        assert len(statements) == 3
        older = list_autobiographical_events(db, "a", 8, before_id=recent[-1]["id"])
        assert [e["source_conversation_id"] for e in older] == [2, 1]


def test_empty_modules_skip_redundant_reads_without_caching_across_snapshots():
    with _database() as (db, statements):
        # Include every module in the aggregate at the remote depth limit.
        for table, _ in TABLES.values():
            db.execute(f"""CREATE TABLE {table} (
                user_id, id, word, state, updated_at, created_at, last_observed_at,
                importance, event_type, content, happened_at, tested_at,
                consented, session_id, started_at, recorded_at, last_seen_at
            )""")
        db.execute("INSERT INTO personal_vocabulary(user_id,word) VALUES ('b','other')")
        db.commit()
        statements.clear()
        first = get_shared_brain_snapshot(db, "a")
        assert all(first[key] == [] for key in TABLES)
        # Metadata, consent-filtered counts and the independent source check.
        assert len([s for s in statements if s.lstrip().startswith("SELECT")]) == 3
        db.execute("INSERT INTO spatial_sessions(user_id,session_id,consented) VALUES ('a','s',0)")
        db.execute("INSERT INTO spatial_visits(user_id,session_id) VALUES ('a','s')")
        assert get_shared_brain_snapshot(db, "a")["spatial_visits"] == []
        db.execute("UPDATE spatial_sessions SET consented=1 WHERE user_id='a'")
        assert len(get_shared_brain_snapshot(db, "a")["spatial_visits"]) == 1
        db.execute("UPDATE spatial_sessions SET consented=0 WHERE user_id='a'")
        assert get_shared_brain_snapshot(db, "a")["spatial_visits"] == []
        db.execute("INSERT INTO personal_vocabulary(user_id,word,state) VALUES ('a','salut','heard')")
        second = get_shared_brain_snapshot(db, "a")
        assert [r["word"] for r in second["vocabulary"]] == ["salut"]
        assert second["statistics"]["totals"]["vocabulary"] == 1
        assert db.in_transaction
        db.rollback()
        assert get_shared_brain_snapshot(db, "a")["vocabulary"] == []


def test_heard_words_batched_in_input_order_without_changing_proof_or_level():
    with _database() as (db, statements):
        init_language_tables(db)
        record_heard_text(db, "a", "pomme", evidence="original")
        record_heard_text(db, "b", "pomme")
        db.execute("UPDATE personal_vocabulary SET state='usable' WHERE user_id='a'")
        db.commit()
        statements.clear()
        result = record_confirmed_turn_learning(db, "a", "Zèbre pomme l’arbre pomme")
        assert [r["word"] for r in result["heard"]] == ["zèbre", "pomme", "arbre"]
        assert [r["state"] for r in result["heard"]] == ["heard", "usable", "heard"]
        assert [r["exposure_count"] for r in result["heard"]] == [1, 2, 1]
        assert result["heard"][1]["evidence"] == "original"
        assert len([s for s in statements if "personal_vocabulary" in s]) == 1
        assert db.execute("SELECT exposure_count FROM personal_vocabulary WHERE user_id='b'").fetchone()[0] == 1
        many = record_heard_text(db, "a", " ".join(f"mot{i}" for i in range(110)), max_tokens=100)
        assert [r["word"] for r in many] == [f"mot{i}" for i in range(100)]


def test_exposure_batch_rolls_back_if_one_word_is_rejected():
    with _database() as (db, _):
        init_language_tables(db)
        db.execute("""CREATE TRIGGER reject_word BEFORE INSERT ON personal_vocabulary
                      WHEN NEW.word='stop' BEGIN SELECT RAISE(ABORT, 'rejected'); END""")
        try:
            record_confirmed_turn_learning(db, "a", "bonjour stop merci")
        except sqlite3.IntegrityError as exc:
            assert "rejected" in str(exc)
        else:
            raise AssertionError("Expected failed insert")
        assert not db.in_transaction
        assert db.execute("SELECT COUNT(*) FROM personal_vocabulary").fetchone()[0] == 0


def test_outbox_fast_path_preserves_rollback_and_repairs_missing_index():
    with _database() as (db, statements):
        init_conversation_finalization_outbox(db)
        db.execute("BEGIN")
        statements.clear()
        assert enqueue_conversation_finalization(db, "a", 1)
        assert len(statements) == 2
        db.rollback()
        assert list_pending_conversation_finalizations(db) == []
        db.execute("DROP INDEX idx_conversation_finalization_pending")
        assert enqueue_conversation_finalization(db, "a", 2)
        assert db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='idx_conversation_finalization_pending'"
        ).fetchone()
        assert not enqueue_conversation_finalization(db, "a", 2)
        assert [j["through_conversation_id"] for j in list_pending_conversation_finalizations(db)] == [2]


def test_direct_turn_index_matches_legacy_provenance_and_rollback():
    def run(direct):
        with _database() as (db, statements):
            db.execute("CREATE TABLE conversations(id INTEGER PRIMARY KEY, user_id, role, content, created_at)")
            init_autobiographical_tables(db)
            for i, user, role, content in (
                (1, "a", "user", "  bonjour\u00a0"),
                (2, "b", "user", "privé"),
                (3, "a", "assistant", "é" * 8001),
                (4, "a", "user", "   "),
            ):
                db.execute("INSERT INTO conversations VALUES (?, ?, ?, ?, '2026-01-15')",
                           (i, user, role, content))
            db.commit()
            db.execute("BEGIN")
            statements.clear()
            args = dict(commit=False, conversation_ids=[1, 2, 3, 4], include_counts=False,
                        index_in_sql=direct)
            assert sync_autobiographical_events(db, "a", **args)["inserted"] == 2
            count = len(statements)
            assert sync_autobiographical_events(db, "a", **args)["inserted"] == 0
            events = list_autobiographical_events(db, "a")
            links = [tuple(r) for r in db.execute("SELECT * FROM autobiographical_links").fetchall()]
            assert len(events) == 2 and len(links) == 1
            db.rollback()
            assert db.execute("SELECT COUNT(*) FROM autobiographical_events").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM autobiographical_links").fetchone()[0] == 0
            return events, links, count

    before, after = run(False), run(True)
    assert before[:2] == after[:2]
    # Legacy backfill now batches both valid events into one INSERT.
    assert (before[2], after[2]) == (3, 2)


def test_large_targeted_sync_obeys_remote_parameter_limit_and_global_order():
    with _database() as (db, statements):
        db.execute("CREATE TABLE conversations(id INTEGER PRIMARY KEY, user_id, role, content, created_at)")
        init_autobiographical_tables(db)
        db.execute("INSERT INTO conversations VALUES (1, 'a', 'user', 'question', '2026-01-15')")
        db.execute("INSERT INTO conversations VALUES (2, 'a', 'assistant', 'reply', '2026-01-15')")
        db.execute("INSERT INTO conversations VALUES (3, 'a', 'user', 'later', '2026-01-16')")
        db.commit()
        ids = list(range(2000, 0, -1))
        result = sync_autobiographical_events(db, "a", limit=2, conversation_ids=ids, index_in_sql=True)
        assert result == {"inserted": 2, "total_events": 2, "dialogue_links": 1}
        result = sync_autobiographical_events(db, "a", conversation_ids=ids)
        assert result == {"inserted": 1, "total_events": 3, "dialogue_links": 1}


def test_native_libsql_multi_page_recall_after_restart_and_source_edit(tmp_path):
    import libsql
    from contextlib import closing
    from memory.autobiographical import search_autobiographical_events, find_related_autobiographical_events
    from memory.knowledge_acquisition import retrieve_acquired_knowledge

    class CountingAdapter(LibSQLConnectionAdapter):
        calls = 0
        source_ids_requested = 0

        def execute(self, *args, **kwargs):
            self.calls += 1
            if "FROM conversations" in args[0] and "AND id IN (" in args[0]:
                self.source_ids_requested += len(args[1]) - 1
            return super().execute(*args, **kwargs)

    path = str(tmp_path / "recall.db")
    with closing(CountingAdapter(libsql.connect(path))) as db:
        db.execute("""CREATE TABLE conversations(
            id INTEGER PRIMARY KEY, user_id TEXT, role TEXT, content TEXT, created_at TEXT
        )""")
        db.execute("CREATE INDEX by_user ON conversations(user_id, id)")
        init_autobiographical_tables(db)
        db.execute("""WITH RECURSIVE seq(id) AS (
            SELECT 1 UNION ALL SELECT id+1 FROM seq WHERE id < 6100
        )
        INSERT INTO conversations
        SELECT id, 'creator', 'user',
               CASE WHEN id=1 THEN 'horloge ancienne' ELSE 'journal voyage '||printf('%04d',id) END,
               '2026-01-01' FROM seq""")
        db.commit()
        for start in range(1, 6101, 2000):
            result = sync_autobiographical_events(
                db, "creator", limit=2000, index_in_sql=True,
                conversation_ids=list(range(start, min(start + 2000, 6101))),
            )
            assert result["total_events"] == min(start + 1999, 6100)

    with closing(CountingAdapter(libsql.connect(path))) as db:
        hits = search_autobiographical_events(db, "creator", "horloge ancienne")
        assert [item["source_conversation_id"] for item in hits] == [1]
        # Four event pages, schema check, source batch and linked reply lookup.
        assert db.calls <= 7
        db.calls = 0
        knowledge = retrieve_acquired_knowledge(db, "creator", "horloge ancienne")
        assert [item["source_conversation_id"] for item in knowledge["items"]] == [1]
        # Seven experience pages, schema check and two optional stores.
        assert db.calls <= 10
        assert not search_autobiographical_events(db, "other", "horloge")
        assert not retrieve_acquired_knowledge(db, "other", "horloge")["items"]
        # A frequent term must not require a second download of every source.
        db.calls = db.source_ids_requested = 0
        hits = search_autobiographical_events(db, "creator", "journal")
        assert [hit["source_conversation_id"] for hit in hits] == list(range(6100, 6090, -1))
        assert db.calls <= 7
        assert 10 <= db.source_ids_requested <= 20

        anchor = hits[0]["id"]
        db.calls = db.source_ids_requested = 0
        related = find_related_autobiographical_events(db, "creator", anchor)
        assert [hit["source_conversation_id"] for hit in related] == list(range(6099, 6094, -1))
        assert all(hit["relation_status"] == "candidate_only" for hit in related)
        assert db.calls <= 8
        assert 5 <= db.source_ids_requested <= 10

        # Whole invalid batches must not hide a lower-ranked genuine match.
        db.execute("UPDATE conversations SET content='changed' WHERE id > 5200")
        db.commit()
        hits = search_autobiographical_events(db, "creator", "journal")
        assert [hit["source_conversation_id"] for hit in hits] == list(range(5200, 5190, -1))
        assert find_related_autobiographical_events(db, "creator", anchor) == []
        related = find_related_autobiographical_events(db, "creator", hits[0]["id"])
        assert [hit["source_conversation_id"] for hit in related] == list(range(5199, 5194, -1))
        # A stronger match on the oldest page still displaces a recent result.
        db.execute("UPDATE autobiographical_events SET importance=5 WHERE source_conversation_id=2")
        db.commit()
        hits = search_autobiographical_events(db, "creator", "journal")
        assert [hit["source_conversation_id"] for hit in hits] == [2, *range(5200, 5191, -1)]

        db.execute("UPDATE conversations SET content='edited' WHERE id=1")
        db.commit()
        assert not retrieve_acquired_knowledge(db, "creator", "horloge")["items"]
        assert not search_autobiographical_events(db, "creator", "horloge")


def test_native_upsert_returns_persisted_exposures_and_preserves_supervision(tmp_path):
    import libsql
    from contextlib import closing

    with closing(LibSQLConnectionAdapter(libsql.connect(str(tmp_path / "heard.db")))) as db:
        init_language_tables(db)
        record_heard_text(db, "a", "ancien", evidence="origine")
        db.execute("UPDATE personal_vocabulary SET state='usable',meaning='validé' WHERE user_id='a'")
        db.commit()
        heard = record_confirmed_turn_learning(db, "a", "zèbre ancien zèbre")["heard"]
        assert [x["word"] for x in heard] == ["zèbre", "ancien"]
        assert heard == [dict(row) for row in db.execute(
            "SELECT * FROM personal_vocabulary WHERE user_id='a' ORDER BY word DESC"
        )]
        assert heard[1]["evidence"] == "origine" and heard[1]["meaning"] == "validé"
        assert heard[1]["state"] == "usable" and heard[1]["exposure_count"] == 2
