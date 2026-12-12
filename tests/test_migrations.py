from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from database.db import (
    SCHEMA_VERSION,
    get_schema_version,
    get_users,
    initialize_database,
)
from database.history import get_conversation_messages, get_conversations
from database.memory import get_memory_entries


class TestDatabaseMigrations(unittest.TestCase):
    """Tests for non-destructive PRAGMA user_version migrations."""

    def test_v1_database_migrates_safely_to_v2_preserving_all_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "legacy.db"
            conn = sqlite3.connect(db_path)
            with conn:
                conn.executescript(
                    """
                    CREATE TABLE users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE conversations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        conversation_id INTEGER NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        model TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE memories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        content TEXT NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE preferences (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    INSERT INTO users (name) VALUES ('Sravan');
                    INSERT INTO conversations (title) VALUES ('Legacy chat');
                    INSERT INTO messages (conversation_id, role, content, model)
                        VALUES (1, 'user', 'Hello legacy', NULL);
                    INSERT INTO memories (content) VALUES ('Legacy note');
                    PRAGMA user_version = 1;
                    """
                )
            conn.close()

            initialize_database(db_path)
            self.assertEqual(get_schema_version(db_path), SCHEMA_VERSION)
            self.assertTrue(db_path.with_suffix(".db.bak").exists())

            users = get_users(db_path)
            self.assertEqual([u[1] for u in users], ["Sravan"])

            convs = get_conversations(db_path=db_path)
            self.assertEqual(convs[0][1], "Legacy chat")
            msgs = get_conversation_messages(1, db_path=db_path)
            self.assertEqual(msgs[0][2], "Hello legacy")

            entries = get_memory_entries(db_path=db_path)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].content, "Legacy note")
            self.assertEqual(entries[0].scope, "global")

            # Re-running migration is idempotent
            initialize_database(db_path)
            self.assertEqual(get_schema_version(db_path), SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
