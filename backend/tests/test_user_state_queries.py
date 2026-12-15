"""Profile initialization on the Gemini Live path, without network access."""

from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server
from storage.libsql_adapter import LibSQLConnectionAdapter


class UserStateQueryTests(unittest.TestCase):
    def test_existing_profile_and_partial_repair(self):
        for use_adapter in (False, True):
            for with_xp in (False, True):
                with self.subTest(adapter=use_adapter, xp=with_xp):
                    self.check_profile(use_adapter, with_xp)

    def check_profile(self, use_adapter, with_xp):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        xp = "xp REAL NOT NULL," if with_xp else ""
        db.executescript(f"""
            CREATE TABLE emotional_state(user_id PRIMARY KEY, joy, fear,
                curiosity, frustration, sadness, energy, updated_at);
            CREATE TABLE relationships(user_id PRIMARY KEY, trust,
                affection, dependence, updated_at);
            CREATE TABLE user_intentions(user_id PRIMARY KEY, current_intent,
                confidence, details, updated_at);
            CREATE TABLE maintenance_state(user_id PRIMARY KEY, last_active_at,
                last_dream_at, updated_at);
            CREATE TABLE skills(user_id, skill_name, level, {xp} evidence,
                updated_at, UNIQUE(user_id, skill_name));
        """)
        conn = LibSQLConnectionAdapter(db) if use_adapter else db
        owner = server.CHAPPIE_OWNER_ID
        with patch.object(server, "db_connection", return_value=conn):
            server.ensure_user_state_initialized(owner)
            db.execute("UPDATE emotional_state SET joy=83")
            db.execute("UPDATE skills SET level=7 WHERE skill_name='mots'")
            db.execute("UPDATE skills SET user_id=? WHERE skill_name='lien'", (owner + "_other",))
            db.execute("UPDATE relationships SET user_id=?", (owner + "_other",))
            db.commit()
            server.ensure_user_state_initialized(owner)
            self.assertEqual(db.execute("SELECT joy FROM emotional_state").fetchone()[0], 83)
            self.assertEqual(db.execute("SELECT count(*) FROM relationships").fetchone()[0], 2)
            skills = dict(db.execute("SELECT skill_name, level FROM skills WHERE user_id=?", (owner,)))
            self.assertEqual(len(skills), 6)
            self.assertEqual(skills["mots"], 7)
            self.assertEqual(skills["lien"], 0)

            statements = []
            db.set_trace_callback(statements.append)
            server.ensure_user_state_initialized(owner)
            db.set_trace_callback(None)
            self.assertEqual(len(statements), 1)
            self.assertTrue(statements[0].lstrip().upper().startswith("SELECT"))
