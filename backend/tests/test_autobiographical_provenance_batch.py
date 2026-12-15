"""Regression tests for source-grounded autobiographical recall batching."""
import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "memory" / "autobiographical.py"
spec = importlib.util.spec_from_file_location("chappie_autobiographical_test", MODULE_PATH)
autobio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(autobio)


class ProvenanceBatchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            "CREATE TABLE conversations (id INTEGER PRIMARY KEY, user_id TEXT, role TEXT, content TEXT, created_at TEXT)"
        )

    def tearDown(self):
        self.db.close()

    def test_large_batch_keeps_all_valid_sources(self):
        items = []
        for index in range(1, 1002):
            self.db.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
                (index, "creator", "user", f"experience {index}", "2026-12-15"),
            )
            items.append({
                "id": index, "source_conversation_id": index,
                "actor": "user", "content": f"experience {index}",
                "happened_at": "2026-12-15",
            })
        valid = autobio._matching_autobiographical_source_event_ids(
            self.db, "creator", items
        )
        self.assertEqual(valid, set(range(1, 1002)))

    def test_invalid_sources_and_other_users_are_rejected(self):
        self.db.execute(
            "INSERT INTO conversations VALUES (1, 'someone-else', 'user', 'secret', '2026-12-15')"
        )
        self.db.execute(
            "INSERT INTO conversations VALUES (2, 'creator', 'user', 'actual', '2026-12-15')"
        )
        items = [
            {"id": 10, "source_conversation_id": 1, "actor": "user",
             "content": "secret", "happened_at": "2026-12-15"},
            {"id": 11, "source_conversation_id": 2, "actor": "user",
             "content": "tampered", "happened_at": "2026-12-15"},
            {"id": 12, "source_conversation_id": "invalid", "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
            {"id": 17, "source_conversation_id": 2**63},
            {"id": 13, "source_conversation_id": 2, "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
            {"id": 14, "source_conversation_id": True, "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
            {"id": 15, "source_conversation_id": 2.0, "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
            {"id": 16, "source_conversation_id": "2", "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
            {"id": True, "source_conversation_id": 2, "actor": "user",
             "content": "actual", "happened_at": "2026-12-15"},
        ]
        self.assertEqual(
            autobio._matching_autobiographical_source_event_ids(
                self.db, "creator", items
            ),
            {13},
        )

    def test_duplicate_source_ids_keep_only_matching_event(self):
        self.db.execute(
            "INSERT INTO conversations VALUES (7, 'creator', 'user', 'original', '2026-12-15')"
        )
        items = [
            {"id": 20, "source_conversation_id": 7, "actor": "user",
             "content": "original", "happened_at": "2026-12-15"},
            {"id": 21, "source_conversation_id": 7, "actor": "assistant",
             "content": "original", "happened_at": "2026-12-15"},
            {"id": 22, "source_conversation_id": 7, "actor": "user",
             "content": "changed", "happened_at": "2026-12-15"},
            {"id": 23, "source_conversation_id": 7, "actor": "user",
             "content": "original", "happened_at": "2026-12-14"},
        ]
        self.assertEqual(
            autobio._matching_autobiographical_source_event_ids(
                self.db, "creator", items
            ),
            {20},
        )

    def test_missing_source_table_rejects_malformed_identifiers(self):
        self.db.execute("DROP TABLE conversations")
        items = [
            {"id": 30, "source_conversation_id": 8},
            {"id": True, "source_conversation_id": 8},
            {"id": 31, "source_conversation_id": "8"},
            {"id": 32, "source_conversation_id": -1},
        ]
        self.assertEqual(
            autobio._matching_autobiographical_source_event_ids(
                self.db, "creator", items
            ),
            {30},
        )

    def test_end_to_end_backfill_and_oldest_recall(self):
        autobio.init_autobiographical_tables(self.db)
        for index in range(1, 1202):
            user_id = "other" if index % 17 == 0 else "creator"
            content = "ancient violet lighthouse" if index == 1 else f"ordinary diary {index}"
            self.db.execute(
                "INSERT INTO conversations VALUES (?, ?, 'user', ?, ?)",
                (index, user_id, content, "2026-12-15T10:00:00+00:00"),
            )
        self.db.commit()
        first = autobio.sync_autobiographical_events(self.db, "creator", limit=2000)
        self.assertEqual(first["inserted"], 1131)
        second = autobio.sync_autobiographical_events(self.db, "creator", limit=2000)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(first["total_events"], second["total_events"])
        self.assertEqual(
            [item["content"] for item in autobio.search_autobiographical_events(
                self.db, "creator", "ancient violet lighthouse", limit=3
            )],
            ["ancient violet lighthouse"],
        )
        self.assertEqual(
            autobio.search_autobiographical_events(
                self.db, "other", "ancient violet lighthouse", limit=3
            ),
            [],
        )

    def test_persisted_recall_survives_database_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.sqlite3"
            db = sqlite3.connect(path)
            db.row_factory = sqlite3.Row
            try:
                db.execute(
                    "CREATE TABLE conversations (id INTEGER PRIMARY KEY, user_id TEXT, "
                    "role TEXT, content TEXT, created_at TEXT)"
                )
                autobio.init_autobiographical_tables(db)
                db.execute(
                    "INSERT INTO conversations VALUES (1, 'creator', 'user', "
                    "'remember the blue telescope', '2026-12-15T10:00:00+00:00')"
                )
                db.commit()
                self.assertEqual(
                    autobio.sync_autobiographical_events(db, "creator")["inserted"], 1
                )
            finally:
                db.close()
            reopened = sqlite3.connect(path)
            reopened.row_factory = sqlite3.Row
            try:
                results = autobio.search_autobiographical_events(
                    reopened, "creator", "blue telescope", limit=3
                )
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0]["content"], "remember the blue telescope")
                self.assertEqual(
                    autobio.search_autobiographical_events(
                        reopened, "other", "blue telescope", limit=3
                    ),
                    [],
                )
            finally:
                reopened.close()


def test_forged_dialogue_link_does_not_hide_authentic_reply():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY, user_id, role, content, created_at)")
    autobio.init_autobiographical_tables(db)
    db.executemany(
        "INSERT INTO conversations VALUES (?, ?, ?, ?, '2026-12-15')",
        [(1, "creator", "user", "violet lighthouse"),
         (2, "other", "user", "private"),
         (3, "creator", "assistant", "authentic reply"),
         (4, "creator", "user", "different topic"),
         (5, "creator", "assistant", "unrelated answer")],
    )
    autobio.sync_autobiographical_events(db, "creator")
    db.executemany(
        "INSERT INTO autobiographical_links VALUES (NULL, 'creator', 1, ?, 'same_dialogue_turn', '2026-12-15')",
        [(3,), (4,)],
    )
    hits = autobio.search_autobiographical_events(db, "creator", "lighthouse")
    assert [item["source_conversation_id"] for item in hits] == [1, 3]
    assert autobio.autobiographical_statistics(db, "creator")["dialogue_links"] == 2
    db.close()
