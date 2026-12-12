from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.logger import setup_logging
from database.db import DatabaseError, add_user, get_users, initialize_database


class TestDatabase(unittest.TestCase):
    """Tests for SQLite database initialization, CRUD, and persistence."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "test_zssfalcon.db"
        self.log_path = self.tmp_path / "test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_initialize_database_creates_users_table_and_is_idempotent(self) -> None:
        initialize_database(self.db_path)
        self.assertTrue(self.db_path.exists())

        add_user("Sravan", db_path=self.db_path)
        # Re-running initialization must preserve existing rows
        initialize_database(self.db_path)

        users = get_users(self.db_path)
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0][1], "Sravan")

    def test_add_multiple_users_and_duplicate_names_allowed(self) -> None:
        initialize_database(self.db_path)

        id1 = add_user("Alice", db_path=self.db_path)
        id2 = add_user("Bob", db_path=self.db_path)
        id3 = add_user("Alice", db_path=self.db_path)

        self.assertEqual((id1, id2, id3), (1, 2, 3))
        users = get_users(self.db_path)
        self.assertEqual([row[1] for row in users], ["Alice", "Bob", "Alice"])

    def test_add_user_rejects_empty_and_whitespace_names(self) -> None:
        initialize_database(self.db_path)

        with self.assertRaises(ValueError):
            add_user("", db_path=self.db_path)

        with self.assertRaises(ValueError):
            add_user("   \t\n  ", db_path=self.db_path)

        self.assertEqual(get_users(self.db_path), [])

    def test_parameterized_query_handles_sql_injection_string_safely(self) -> None:
        initialize_database(self.db_path)
        payload = "Robert'); DROP TABLE users;--"
        add_user(payload, db_path=self.db_path)

        users = get_users(self.db_path)
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0][1], payload)

    def test_persistence_across_independent_connections(self) -> None:
        initialize_database(self.db_path)
        add_user("PersistentUser", db_path=self.db_path)

        conn = sqlite3.connect(self.db_path)
        try:
            rows = conn.execute("SELECT name FROM users").fetchall()
        finally:
            conn.close()

        self.assertEqual(rows, [("PersistentUser",)])

    def test_query_before_initialization_raises_database_error(self) -> None:
        with self.assertRaises(DatabaseError):
            get_users(self.db_path)

    def test_invalid_database_path_raises_database_error(self) -> None:
        blocking_file = self.tmp_path / "not_a_directory"
        blocking_file.write_text("occupied", encoding="utf-8")
        invalid_db = blocking_file / "nested.db"

        with self.assertRaises(DatabaseError):
            initialize_database(invalid_db)


if __name__ == "__main__":
    unittest.main()
