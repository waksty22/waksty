"""Paired SQLite/libSQL benchmark. Real Turso is opt-in and test-host-only."""
import argparse
import asyncio
from contextlib import contextmanager, closing
from graphlib import TopologicalSorter
import json
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
from memory.conversation_outbox import init_conversation_finalization_outbox
from scripts.benchmark_live_recall import _measure_workload
from scripts.compare_live_benchmarks import compare
from scripts.verify_a3_isolated_turso import objects, remote_settings, SafetyRefusal
from storage.connection_factory import open_storage_connection, StorageSettings
from storage.libsql_adapter import LibSQLConnectionAdapter

MARKER = "__chappie_d5_run"


def _quoted(name):
    return '"' + name.replace('"', '""') + '"'


def schema_of(db):
    ddl = objects(db)
    if not ddl or any(kind not in ("table", "index") or not sql for kind, _, _, sql in ddl):
        raise SafetyRefusal("Unexpected schema")
    parents = {}
    for kind, name, _, _ in ddl:
        if kind != "table":
            continue
        if db.execute(f"SELECT 1 FROM {_quoted(name)} LIMIT 1").fetchone():
            raise SafetyRefusal("Non-empty source")
        columns = {r[1] for r in db.execute(f"PRAGMA table_info({_quoted(name)})")}
        if name != "goal_steps" and "user_id" not in columns:
            raise SafetyRefusal("Unknown owner")
        parents[name] = {r[2] for r in db.execute(f"PRAGMA foreign_key_list({_quoted(name)})")}
    if "goal_steps" in parents:
        parents["goal_steps"].add("goals")
    order = list(reversed(tuple(TopologicalSorter(parents).static_order())))
    if set(order) != set(parents):
        raise SafetyRefusal("Unexpected foreign key")
    return ddl, order


def _check_fixture(db, nonce, allowed):
    current = {(kind, name) for kind, name, _, _ in objects(db)}
    if ("table", MARKER) not in current or current - allowed:
        raise SafetyRefusal("Unexpected schema")
    if [tuple(row) for row in db.execute(f"SELECT nonce FROM {MARKER} LIMIT 2").fetchall()] != [(nonce,)]:
        raise SafetyRefusal("Wrong run")
    return current


def _cleanup(db, nonce, allowed, order):
    # Short transactions stay within the hosted service's transaction window.
    # Recheck ownership under the same write lock as each group of drops.
    while True:
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = _check_fixture(db, nonce, allowed)
            tables = [t for t in order if ("table", t) in current]
            if not tables:
                db.execute(f"DROP TABLE {MARKER}")
                break
            checks = []
            for table in tables:
                if table == "goal_steps":
                    if "goals" not in tables:
                        raise SafetyRefusal("Missing parent")
                    checks.append("SELECT 1 FROM goal_steps s WHERE NOT EXISTS "
                                  "(SELECT 1 FROM goals g WHERE g.id=s.goal_id AND g.user_id='creator')")
                else:
                    checks.append(f"SELECT 1 FROM {_quoted(table)} WHERE user_id IS NOT 'creator'")
            if db.execute(" UNION ALL ".join(checks) + " LIMIT 1").fetchone():
                raise SafetyRefusal("Foreign owner")
            for table in tables[:6]:
                db.execute(f"DROP TABLE {_quoted(table)}")
    if objects(db):
        raise SafetyRefusal("Cleanup incomplete")


@contextmanager
def isolated_schema(opener, schema):
    ddl, order = schema
    allowed = {(kind, name) for kind, name, _, _ in ddl} | {("table", MARKER)}
    nonce = secrets.token_hex(24)
    with closing(opener()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if objects(db):
            raise SafetyRefusal("Refusing non-empty destination")
        db.execute(f"CREATE TABLE {MARKER}(nonce TEXT NOT NULL)")
        db.execute(f"INSERT INTO {MARKER} VALUES (?)", (nonce,))
    try:
        with closing(opener()) as db:
            for start in range(0, len(ddl), 6):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    _check_fixture(db, nonce, allowed)
                    for _, _, _, sql in ddl[start:start+6]:
                        db.execute(sql)
            if _check_fixture(db, nonce, allowed) != allowed:
                raise SafetyRefusal("Incomplete schema")
        yield
    finally:
        with closing(opener()) as db:
            _cleanup(db, nonce, allowed, order)


def run(samples, remote):
    if type(samples) is not int or not 1 <= samples <= 20 or "server" in sys.modules:
        raise SafetyRefusal("Use a new benchmark process with 1 to 20 samples")
    keys = ("CHAPPIE_TEST_TURSO_DATABASE_URL", "CHAPPIE_TEST_TURSO_AUTH_TOKEN",
            "CHAPPIE_PRODUCTION_TURSO_DATABASE_URL")
    private = [os.environ.pop(key, "") for key in keys]
    settings = remote_settings(*private) if remote else StorageSettings(backend="turso")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        source = folder / "synthetic.sqlite"
        os.environ.update(
            CHAPPIE_STORAGE_BACKEND="sqlite", CHAPPIE_SQLITE_PATH=str(source), CHAPPIE_DATA_DIR=tmp,
            CHAPPIE_COGNITIVE_CYCLE_STORAGE="1", CHAPPIE_OWNER_ID="creator",
            TURSO_DATABASE_URL="", TURSO_AUTH_TOKEN="", CHAPPIE_ALLOW_TURSO_MIGRATION="0",
            CHAPPIE_API_TOKEN="", GEMINI_API_KEY="synthetic", PYTHON_DOTENV_DISABLED="1",
        )
        with patch("dotenv.load_dotenv", return_value=False):
            import server
        if server.DB_PATH != source or server.STORAGE_MIGRATION_PENDING_CUTOVER:
            raise SafetyRefusal("Invalid local selection")
        server.init_db()
        with closing(sqlite3.connect(source)) as db:
            init_conversation_finalization_outbox(db)
            schema = schema_of(db)
        local = asyncio.run(_measure_workload(server, samples))
        print("D5 SQLite complete", flush=True)

        def opener():
            if remote:
                return open_storage_connection(settings)
            import libsql
            return LibSQLConnectionAdapter(libsql.connect(str(folder / "second.sqlite")))

        with isolated_schema(opener, schema):
            print("D5 empty fixture ready", flush=True)
            with patch.object(StorageSettings, "from_env", return_value=settings), \
                    patch.object(server, "open_storage_connection", lambda _: opener()):
                other = asyncio.run(_measure_workload(server, samples, timeout=180))
        return {"target": "isolated_turso" if remote else "native_local_libsql",
                "cleanup_empty": True, "provider": "synthetic", "checks": local["checks"],
                "cycles": local["cycles"], "messages": local["messages"], **compare(local, other)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true")
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        # Only the native libSQL driver may connect remotely. The benchmark
        # substitutes both provider functions and blocks Python network clients.
        with patch("socket.socket.connect", side_effect=RuntimeError("Network disabled")):
            result = run(args.samples, args.remote)
        print("D5_RESULT " + json.dumps(result, sort_keys=True))
    except Exception as exc:
        # Never print exception text, URLs, tokens or local filesystem paths.
        import traceback
        frames = [f"{Path(f.filename).name}@{f.lineno}" for f in traceback.extract_tb(exc.__traceback__)]
        print("D5_FAILED " + type(exc).__name__ + " " + " ".join(frames[-6:]))
        raise SystemExit(1)
