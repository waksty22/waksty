"""Regression tests for source-grounded autobiographical recall batching."""
import importlib.util
import sqlite3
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


if __name__ == "__main__":
    unittest.main()
