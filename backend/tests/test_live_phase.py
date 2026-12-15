"""No network or Gemini calls. Exercise the same transaction wrapper as Live."""
import asyncio
import json
import sqlite3

from cognition.shared_brain import get_shared_brain_snapshot
from storage.connection_factory import StorageSettings
from storage.libsql_adapter import LibSQLConnectionAdapter
from storage.live_phase import live_database_phase, scoped_connection


def test_phase_reuses_idle_handle_but_isolates_nested_work_and_failures(tmp_path):
    opened = []
    settings = StorageSettings(backend="turso")

    def connect(_):
        raw = sqlite3.connect(tmp_path / "test.sqlite")
        opened.append(raw)
        return LibSQLConnectionAdapter(raw)

    def lease():
        return scoped_connection(settings, connect)

    with live_database_phase():
        with lease() as db:
            db.execute("CREATE TABLE sample(value)")
            db.execute("INSERT INTO sample VALUES (1)")
        with lease() as db:
            assert len(opened) == 1
            assert not db.in_transaction
            db.execute("INSERT INTO sample VALUES (2)")
            with lease() as nested:
                assert nested is not db
                assert nested.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 1
            assert db.in_transaction
        assert len(opened) == 2
        try:
            with lease() as failed:
                failed.execute("INSERT INTO sample VALUES (3)")
                raise RuntimeError("connection reset by peer")
        except RuntimeError as exc:
            assert "reset by peer" in str(exc)
        with lease() as fresh:
            assert fresh is not failed
            assert len(opened) == 3
            assert fresh.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 2
    for raw in opened:
        try:
            raw.execute("SELECT 1")
        except sqlite3.ProgrammingError:
            continue
        raise AssertionError("Handle escaped its phase")


def test_phase_handles_do_not_cross_turns_or_change_local_storage():
    opened = []

    def connect(_):
        raw = sqlite3.connect(":memory:")
        opened.append(raw)
        return LibSQLConnectionAdapter(raw)

    for backend, expected in (("turso", 2), ("sqlite", 16)):
        opened.clear()
        for _ in range(2):
            with live_database_phase():
                for _ in range(8):
                    with scoped_connection(StorageSettings(backend=backend), connect) as db:
                        assert db.execute("SELECT 1").fetchone()[0] == 1
        assert len(opened) == expected


def test_ranked_refresh_checks_schema_and_skips_empty_modules_for_current_user():
    with sqlite3.connect(":memory:") as raw:
        raw.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        db = LibSQLConnectionAdapter(raw)
        db.execute("CREATE TABLE skills(user_id, updated_at, skill_name)")
        try:
            get_shared_brain_snapshot(db, "a", query="ballon")
        except sqlite3.OperationalError as exc:
            assert "evidence" in str(exc)
        else:
            raise AssertionError("Missing search column must fail even at zero rows")
        db.execute("ALTER TABLE skills ADD COLUMN evidence")
        db.execute("INSERT INTO skills VALUES ('b','2026-01-01','ballon','other')")
        sql = []
        raw.set_trace_callback(sql.append)
        assert not get_shared_brain_snapshot(db, "a", query="ballon")["skills"]
        assert not any("FROM skills " in s and "GLOB" in s for s in sql)
        db.execute("INSERT INTO skills VALUES ('a','2026-01-01','ballon','own')")
        db.execute("INSERT INTO skills VALUES ('a','2026-02-01','arbre','next')")
        result = get_shared_brain_snapshot(db, "a", query="ballon", limit=1)
        assert result["skills"][0]["evidence"] == "own"
        assert result["statistics"]["totals"]["skills"] == 2
    raw.close()


def test_refresh_wins_race_with_waiting_audio_and_does_not_deadlock():
    from server import _send_live_message

    async def race():
        ready = asyncio.Event()
        ready.set()
        lock = asyncio.Lock()
        sent = []

        class Fake:
            async def send(self, payload):
                sent.append(json.loads(payload))

        socket = Fake()
        async with lock:
            audio = asyncio.create_task(_send_live_message(socket, lock, ready, {"audio": 1}))
            await asyncio.sleep(0)
            ready.clear()
        await asyncio.sleep(0)
        await _send_live_message(socket, lock, ready, {"refresh": 1}, wait_for_brain=False)
        assert not audio.done()
        ready.set()
        await audio
        assert sent == [{"refresh": 1}, {"audio": 1}]

    asyncio.run(asyncio.wait_for(race(), timeout=2))


def test_live_speech_reasons_preserve_exact_existing_rules():
    from server import _live_speech_reason
    from learning.language import text_uses_only_allowed_words

    known = {"salut", "pomme", "arbre"}
    for text, expected in [
        ("", "missing_transcript"),
        ("salut", "allowed"),
        ("l’arbre", "allowed"),
        ("inconnu", "vocabulary"),
        ("salut pomme", "newborn_length"),
        ("salut inconnu", "vocabulary_and_length"),
    ]:
        assert _live_speech_reason(text, known, 0) == expected
        for maturity in (0, 2.99, 3, 10):
            allowed = text_uses_only_allowed_words(text, known) and (
                maturity >= 3 or sum(1 for word in text.split() if any(c.isalnum() for c in word)) <= 1
            )
            assert (_live_speech_reason(text, known, maturity) == "allowed") == allowed
