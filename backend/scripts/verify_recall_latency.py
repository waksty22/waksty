"""Measure rare and frequent full-history recall on a fresh synthetic store."""
import argparse
from contextlib import closing
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from memory.autobiographical import init_autobiographical_tables, search_autobiographical_events
from scripts.verify_d5_isolated import isolated_schema, schema_of, remote_settings
from storage.connection_factory import open_storage_connection


def make_schema():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("""CREATE TABLE conversations (
            id INTEGER PRIMARY KEY, user_id TEXT, role TEXT, content TEXT, created_at TEXT)""")
        init_autobiographical_tables(db)
        return schema_of(db)


def seed(db):
    # Span more than one 2,000-entry recall page. The only rare match
    # precedes every frequent match, with a genuine paired assistant reply.
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""WITH RECURSIVE seq(i) AS (
            VALUES (1) UNION ALL SELECT i+1 FROM seq WHERE i<2048)
            INSERT INTO conversations
            SELECT i, 'creator', CASE i WHEN 2 THEN 'assistant' ELSE 'user' END,
                   CASE i WHEN 1 THEN 'astrolabe' WHEN 2 THEN 'réponse'
                          ELSE 'atelier ' || i END,
                   CASE WHEN i<=2 THEN '2024-01-01' ELSE '2026-01-01' END FROM seq""")
        db.execute("""INSERT INTO autobiographical_events
            (id, user_id, source_conversation_id, actor, event_type, content,
             happened_at, importance, created_at)
            SELECT id, user_id, id, role,
                   CASE role WHEN 'user' THEN 'user_statement' ELSE 'chappie_response' END,
                   content, created_at, 2, created_at FROM conversations""")
        db.execute("""INSERT INTO autobiographical_links
            (user_id,source_event_id,target_event_id,relation_type,created_at)
            VALUES ('creator',1,2,'same_dialogue_turn','2024-01-01')""")


class Meter:
    def __init__(self, db):
        self.db = db
        self.calls = 0

    def execute(self, sql, params=()):
        self.calls += 1
        return self.db.execute(sql, params)


def measure(db):
    samples = {"astrolabe": [], "atelier": []}
    calls = {}
    for i in range(20):
        for term in (list(samples) if i % 2 == 0 else list(reversed(samples))):
            meter = Meter(db)
            start = time.perf_counter()
            result = search_autobiographical_events(meter, "creator", term)
            elapsed = (time.perf_counter() - start) * 1000
            expected = [1, 2] if term == "astrolabe" else list(range(2048, 2038, -1))
            if ([event["source_conversation_id"] for event in result] != expected
                    or any(event["dialogue_context"] != (event["id"] == 2) for event in result)
                    or any(set(event) & {"original_text", "has_sources", "user_id"} for event in result)):
                raise AssertionError("Unexpected recall result")
            calls[term] = max(calls.get(term, 0), meter.calls)
            samples[term].append(elapsed)
    return {term: {"p50_ms": round(sorted(times)[9], 2), "p95_ms": round(sorted(times)[18], 2),
                   "max_sql": calls[term]} for term, times in samples.items()}


def run(remote):
    if remote:
        settings = remote_settings(*(os.environ.pop(key, "") for key in (
            "CHAPPIE_TEST_TURSO_DATABASE_URL", "CHAPPIE_TEST_TURSO_AUTH_TOKEN",
            "CHAPPIE_PRODUCTION_TURSO_DATABASE_URL")))
    with tempfile.TemporaryDirectory() as tmp:
        def opener():
            if remote:
                return open_storage_connection(settings)
            conn = sqlite3.connect(Path(tmp) / "recall.db")
            conn.row_factory = sqlite3.Row
            return conn

        with isolated_schema(opener, make_schema()):
            with closing(opener()) as db:
                seed(db)
            with closing(opener()) as db:
                result = measure(db)
    return {"target": "isolated_turso" if remote else "sqlite", "cleanup_empty": True,
            "episodes": 2048, "samples_per_term": 20, "results": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    try:
        print("RECALL_RESULT " + json.dumps(run(args.remote)))
    except Exception as exc:
        import traceback
        frames = traceback.extract_tb(exc.__traceback__)
        print("RECALL_FAILED", type(exc).__name__, *(f"{Path(f.filename).name}@{f.lineno}" for f in frames[-5:]))
        raise SystemExit(1)
