"""Run A3 against a real, explicitly approved empty isolated database.

The default application storage is never changed. The --remote mode accepts
only the existing isolated test host, distinct from the production identity;
--local uses a fresh native libSQL file for recipe development.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from memory.autobiographical import sync_autobiographical_events
from memory.conversation_outbox import enqueue_conversation_finalization, init_conversation_finalization_outbox
from storage.connection_factory import ClosingConnection, StorageSettings, open_storage_connection
from storage.hrana_http import database_identity
from storage.libsql_adapter import LibSQLConnectionAdapter

EXPECTED_HOST = "chappie-test-isolated-chapoue.aws-eu-west-1.turso.io"
MARKER = "__chappie_a3_fixture"
REJECT_TRIGGER = "__chappie_a3_reject_completion"
DROP_ORDER = (
    "autobiographical_links", "autobiographical_events", "conversation_finalization_outbox",
    "conversation_summaries", "journal", "conversations", MARKER,
)
OWNERS = ("a3-sync", "a3-other", "creator")
SCHEMA_SQL = """
    SELECT type,name,tbl_name,sql FROM sqlite_master
    WHERE substr(name,1,7)!='sqlite_' AND type IN ('table','index','view','trigger')
    ORDER BY CASE type WHEN 'table' THEN 0 WHEN 'index' THEN 1 ELSE 2 END,name
"""


class SafetyRefusal(RuntimeError):
    """Stop before writes or cleanup when the isolated fixture is not proven."""


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def remote_settings(url: str, token: str, production_url: str) -> StorageSettings:
    if not url.strip() or not token.strip() or not production_url.strip():
        raise SafetyRefusal("Missing isolated test credentials or production identity.")
    parsed = urlsplit(url.strip())
    if (
        parsed.scheme != "libsql" or parsed.netloc != EXPECTED_HOST
        or parsed.path not in ("", "/") or parsed.query or parsed.fragment
    ):
        raise SafetyRefusal("Refusing target outside the exact isolated libSQL endpoint.")
    if database_identity(production_url) == EXPECTED_HOST:
        raise SafetyRefusal("Refusing an isolated identity equal to production.")
    return StorageSettings(
        backend="turso", turso_database_url=url.strip(), turso_auth_token=token.strip()
    )


def objects(db):
    return [tuple(row) for row in db.execute(SCHEMA_SQL).fetchall()]


class MeteredConnection(ClosingConnection):
    def __init__(self, connection, calls):
        super().__init__(connection)
        self.calls = calls

    def execute(self, sql, params=()):
        # Count actual adapter execute calls, not HTTP packets. Never log SQL
        # parameters or credentials.
        self.calls.append(sql.strip().upper())
        return self._connection.execute(sql, params)


class Meter:
    def __init__(self, opener):
        self.opener = opener
        self.opens = 0
        self.calls = []

    def reset(self):
        self.opens = 0
        self.calls.clear()

    def connect(self):
        self.opens += 1
        return MeteredConnection(self.opener(), self.calls)


class Fixture:
    """Atomic empty-target initialization and marker-guarded cleanup."""

    def __init__(self, meter, schema, marker):
        self.meter = meter
        self.schema = schema
        self.marker = marker
        self.armed = False
        self.allowed = {(kind, name) for kind, name, _, _ in schema}
        self.allowed.update({("table", MARKER), ("trigger", REJECT_TRIGGER)})

    def prepare(self):
        with self.meter.connect() as db:
            db.execute("BEGIN")
            if objects(db):
                raise SafetyRefusal("Isolated target is not empty. Refusing all writes.")
            self.armed = True
            db.execute(f"CREATE TABLE {MARKER}(nonce TEXT NOT NULL)")
            db.execute(f"INSERT INTO {MARKER} VALUES (?)", (self.marker,))
            for _, _, _, sql in self.schema:
                db.execute(sql)
            db.commit()

    def cleanup(self):
        if not self.armed:
            return
        with self.meter.connect() as db:
            db.execute("BEGIN")
            current = {(kind, name) for kind, name, _, _ in objects(db)}
            if not current:
                db.commit()
                return
            if ("table", MARKER) not in current or not current <= self.allowed:
                raise SafetyRefusal("Cleanup refused: unexpected schema or missing fixture marker.")
            rows = db.execute(f"SELECT nonce FROM {MARKER}").fetchall()
            if [tuple(row) for row in rows] != [(self.marker,)]:
                raise SafetyRefusal("Cleanup refused: fixture belongs to another run.")
            # Even an authorized fixture must not contain a different owner's
            # data. Never erase rows that could have been added by another job.
            for table in DROP_ORDER[:-1]:
                if ("table", table) in current:
                    unexpected = db.execute(
                        f"SELECT 1 FROM {table} WHERE user_id IS NULL "
                        "OR user_id NOT IN (?,?,?) LIMIT 1", OWNERS
                    ).fetchone()
                    if unexpected is not None:
                        raise SafetyRefusal("Cleanup refused: non-fixture owner present.")
            for table in DROP_ORDER:
                if ("table", table) in current:
                    db.execute(f"DROP TABLE {table}")
            db.commit()
        with self.meter.connect() as db:
            need(not objects(db), "Fixture cleanup did not leave an empty isolated target.")


def add_messages(db, rows):
    """Small multirow batches, below legacy SQL parameter limits."""
    for offset in range(0, len(rows), 20):
        batch = rows[offset:offset + 20]
        values = ",".join(["(?,?,?,?,?)"] * len(batch))
        db.execute(
            "INSERT INTO conversations(id,user_id,role,content,created_at) VALUES " + values,
            tuple(value for row in batch for value in row),
        )


def links(db):
    return [tuple(row) for row in db.execute("""
        SELECT s.source_conversation_id,t.source_conversation_id
        FROM autobiographical_links l
        JOIN autobiographical_events s ON s.id=l.source_event_id
        JOIN autobiographical_events t ON t.id=l.target_event_id
        WHERE l.user_id='a3-sync'
        ORDER BY s.source_conversation_id,t.source_conversation_id
    """).fetchall()]


def check_synchronization(meter):
    date = "2026-12-17T10:00:00Z"
    rows = [
        (1, "a3-sync", "user", "synthetic question 1", date),
        (2, "a3-sync", "assistant", "synthetic answer 1", date),
        (3, "a3-sync", "user", "synthetic question 2", date),
        (4, "a3-other", "user", "synthetic other owner", date),
        (5, "a3-sync", "assistant", "synthetic answer 2", date),
        (6, "a3-sync", "user", "synthetic question 3", date),
        (7, "a3-sync", "assistant", "synthetic answer 3", date),
    ]
    with meter.connect() as db:
        add_messages(db, rows)
        db.commit()
        need(sync_autobiographical_events(db, "a3-sync", include_counts=False) == {"inserted": 6},
             "Autobiographical backfill did not index six owner sources.")
        db.execute("DELETE FROM autobiographical_links WHERE user_id='a3-sync'")
        db.execute("UPDATE autobiographical_events SET content='synthetic altered proof' "
                   "WHERE user_id='a3-sync' AND source_conversation_id=1")
        db.commit()
    with meter.connect() as db:
        sync_autobiographical_events(db, "a3-sync", limit=1, include_counts=False)
        need(links(db) == [(3, 5)], "An invalid early source consumed the repair page.")
        sync_autobiographical_events(db, "a3-sync", limit=1, include_counts=False)
        need(links(db) == [(3, 5), (6, 7)], "Second valid turn did not repair.")
        # An unrelated edge must not prevent recovery of the exact grounded pair.
        db.execute("DELETE FROM autobiographical_links WHERE user_id='a3-sync' "
                   "AND target_event_id=(SELECT id FROM autobiographical_events "
                   "WHERE user_id='a3-sync' AND source_conversation_id=5)")
        db.execute("""
            INSERT INTO autobiographical_links(user_id,source_event_id,target_event_id,relation_type,created_at)
            SELECT 'a3-sync',s.id,t.id,'same_dialogue_turn',?
            FROM autobiographical_events s,autobiographical_events t
            WHERE s.user_id='a3-sync' AND t.user_id='a3-sync'
              AND s.source_conversation_id=6 AND t.source_conversation_id=5
        """, (date,))
        db.commit()
        sync_autobiographical_events(db, "a3-sync", limit=1, include_counts=False)
        need(links(db) == [(3, 5), (6, 5), (6, 7)], "Authentic pair was not recovered.")
        need(db.execute("SELECT COUNT(*) FROM autobiographical_events WHERE user_id='a3-other'")
             .fetchone()[0] == 0, "Synchronization crossed owner boundary.")
    with meter.connect() as db:
        meter.reset()
        started = time.perf_counter()
        need(sync_autobiographical_events(db, "a3-sync", limit=1, include_counts=False) == {"inserted": 0},
             "Replayed synchronization was not idempotent.")
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        need(len(meter.calls) == 2 and all(sql.startswith("SELECT") for sql in meter.calls),
             "Clean synchronization must use exactly two SELECT calls and no writes.")
        need(not db.in_transaction, "Read-only replay left a transaction open.")
    return {"sources_indexed": 6, "repair_pages": 2, "replay_selects": 2,
            "replay_ms_observed": elapsed_ms, "owner_isolated": True}


def check_consolidation(server, meter):
    with meter.connect() as db:
        enqueue_conversation_finalization(db, "a3-other", 4)
        db.commit()
    turn = server.save_conversation_turn("creator", "Synthetic question", "Synthetic reply",
                                         defer_finalization=True)
    need(isinstance(turn, int) and turn > 7, "Durable source turn did not return its cursor.")
    meter.reset()
    started = time.perf_counter()
    need(server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 1},
         "Short consolidation did not acknowledge the actual owner job.")
    short_ms = round((time.perf_counter() - started) * 1000, 2)
    need(meter.opens == 1, "Short finalization opened redundant connections.")
    need(sum(sql.startswith("UPDATE CONVERSATION_FINALIZATION_OUTBOX") for sql in meter.calls) == 1,
         "Short finalization did not issue exactly one acknowledgement.")
    with meter.connect() as db:
        need(db.execute("SELECT status FROM conversation_finalization_outbox "
                        "WHERE user_id='a3-other'").fetchone()[0] == "pending",
             "The other owner's pending work was acknowledged.")
        need(db.execute("SELECT COUNT(*) FROM conversation_summaries").fetchone()[0] == 0,
             "Consolidation ran prematurely below the ten-message threshold.")
    server.save_conversation_turn("creator", "Synthetic retry question", "Synthetic retry reply",
                                  defer_finalization=True)
    with meter.connect() as db:
        db.execute(f"""
            CREATE TRIGGER {REJECT_TRIGGER} BEFORE UPDATE ON conversation_finalization_outbox
            WHEN NEW.status='completed' BEGIN SELECT RAISE(ABORT, 'a3 fixture interruption'); END
        """)
        db.commit()
    meter.reset()
    need(server.finalize_conversation_turn("creator") == {"pending": 1, "completed": 0},
         "Injected storage error was not durably deferred.")
    need(meter.opens == 2, "Failed attempt must use a fresh connection for durable error.")
    with meter.connect() as db:
        failure = db.execute("SELECT attempts,last_error FROM conversation_finalization_outbox "
                             "WHERE user_id='creator' AND status='pending'").fetchone()
        need(failure is not None and failure[0] == 1 and "a3 fixture interruption" in failure[1],
             "Failed acknowledgement was not recorded after reopen.")
        db.execute(f"DROP TRIGGER {REJECT_TRIGGER}")
        db.commit()
    meter.reset()
    need(server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 1},
         "Failed job was not recoverable.")
    need(meter.opens == 1, "Retry opened redundant connections.")

    backlog = [(n, "creator", "user", f"synthetic note {n}", "2026-12-17T11:00:00Z")
               for n in range(100, 185)]
    with meter.connect() as db:
        add_messages(db, backlog)
        enqueue_conversation_finalization(db, "creator", 184)
        db.commit()
    meter.reset()
    need(server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 1},
         "Multi-page consolidation did not acknowledge the backlog.")
    need(meter.opens == 4, "Expected initial check, two consolidation pages, and one acknowledgement.")
    need(sum(sql.startswith("UPDATE CONVERSATION_FINALIZATION_OUTBOX") for sql in meter.calls) == 1,
         "Multi-page consolidation issued redundant acknowledgements.")
    with meter.connect() as db:
        summaries = db.execute("SELECT through_conversation_id,summary FROM conversation_summaries "
                               "WHERE user_id='creator' ORDER BY through_conversation_id").fetchall()
        need(len(summaries) == 2 and summaries[-1][0] == 184,
             "Consolidation did not drain both pages to the durable final cursor.")
        need(summaries[-1][1].splitlines() == [f"Utilisateur : synthetic note {n}" for n in range(155,185)],
             "Latest summary was not ordered, bounded and owner-scoped.")
        need(db.execute("SELECT COUNT(*) FROM journal WHERE user_id='creator' AND kind='summary'")
             .fetchone()[0] == 2, "Summary journal duplicated or lost a page.")
    meter.reset()
    need(server.finalize_conversation_turn("creator") == {"pending": 0, "completed": 0},
         "Empty replay did not stay empty.")
    need(meter.opens == 1 and not any(sql.startswith("UPDATE") for sql in meter.calls),
         "Empty replay performed redundant writes or connections.")
    return {"short_connections": 1, "short_ms_observed": short_ms, "failure_connections": 2,
            "retry_connections": 1, "backlog_messages": len(backlog), "summary_pages": 2,
            "backlog_connections": 4, "backlog_acknowledgements": 1, "owner_isolated": True}


def configure_local_schema(directory):
    # The application's initialization must use a disposable SQLite database,
    # never the remote credentials. Only the six runtime table DDLs are copied.
    os.environ.update(CHAPPIE_STORAGE_BACKEND="sqlite", CHAPPIE_DATA_DIR=str(directory),
                      CHAPPIE_SQLITE_PATH=str(directory / "schema.sqlite3"),
                      CHAPPIE_OWNER_ID="creator", PYTHON_DOTENV_DISABLED="1")
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "CHAPPIE_ALLOW_TURSO_MIGRATION",
                "CHAPPIE_TURSO_CUTOVER_READY", "CHAPPIE_TURSO_FRESH_START",
                "CHAPPIE_TURSO_ADOPT_EXISTING_SCHEMA", "GEMINI_API_KEY", "CHAPPIE_API_TOKEN"):
        os.environ.pop(key, None)
    import server
    server.DB_PATH = directory / "schema.sqlite3"
    server.STORAGE_MIGRATION_PENDING_CUTOVER = False
    server.init_db()
    with sqlite3.connect(server.DB_PATH) as db:
        init_conversation_finalization_outbox(db)
        schema = [row for row in objects(db) if row[2] in DROP_ORDER[:-1] and row[3]]
    need({name for kind, name, _, _ in schema if kind == "table"} == set(DROP_ORDER[:-1]),
         "Could not derive the exact six application table definitions.")
    return server, schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--remote", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    secret_values = [os.environ.pop(key, "") for key in (
        "CHAPPIE_TEST_TURSO_DATABASE_URL", "CHAPPIE_TEST_TURSO_AUTH_TOKEN",
        "CHAPPIE_PRODUCTION_TURSO_DATABASE_URL",
    )]
    stage = "identity"
    try:
        settings = remote_settings(*secret_values) if args.remote else None
        # Runtime logs may include transport failures. Emit only sanitized stage
        # results from this script rather than leaking a remote exception context.
        logging.disable(logging.CRITICAL)
        with tempfile.TemporaryDirectory(prefix="chappie-a3-") as tmp:
            directory = Path(tmp)
            stage = "local_schema"
            server, schema = configure_local_schema(directory)
            if args.remote:
                opener = lambda: open_storage_connection(settings)
            else:
                import libsql
                opener = lambda: LibSQLConnectionAdapter(libsql.connect(str(directory / "isolated.db")))
            meter = Meter(opener)
            fixture = Fixture(meter, schema, secrets.token_hex(16))
            original = server.db_connection
            stage = "fixture_preflight"
            try:
                fixture.prepare()
                print("A3_STAGE fixture_seeded", flush=True)
                server.db_connection = meter.connect
                stage = "synchronization"
                synchronization = check_synchronization(meter)
                print("A3_STAGE synchronization " + json.dumps(synchronization), flush=True)
                stage = "consolidation"
                consolidation = check_consolidation(server, meter)
                print("A3_STAGE consolidation " + json.dumps(consolidation), flush=True)
            finally:
                server.db_connection = original
                fixture.cleanup()
            print("A3_E2E_SUCCESS " + json.dumps({
                "target": "approved_isolated_turso" if args.remote else "local_native_libsql",
                "synchronization": synchronization, "consolidation": consolidation,
                "cleanup_empty": True,
                "execute_counts_not_network_round_trips": True,
            }, sort_keys=True), flush=True)
    except Exception as exc:
        message = str(exc)
        for value in secret_values:
            if value:
                message = message.replace(value, "[REDACTED]")
        print(f"A3_E2E_FAILED stage={stage} type={type(exc).__name__} detail={message[:300]}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
