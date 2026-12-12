from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from core.commands import (
    clear_terminal,
    display_users,
    register_user,
    show_about,
    show_hello,
    show_help,
)
from core.logger import setup_logging
from database import db
from database.db import DatabaseError, initialize_database


class TestCommands(unittest.TestCase):
    """Tests for system and user CLI command functions."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "test_commands.db"
        self.log_path = self.tmp_path / "test_commands.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_show_about_and_hello_and_help(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            show_about()
            show_hello()
            show_help()

        output = buf.getvalue()
        self.assertIn("Application :", output)
        self.assertIn("Version     :", output)
        self.assertIn("Author      :", output)
        self.assertIn("Hello from", output)
        self.assertIn("add-user", output)
        self.assertIn("list-users", output)

    def test_register_and_display_users(self) -> None:
        buf = io.StringIO()
        with patch("builtins.input", side_effect=["Sravan", "Developer"]):
            with redirect_stdout(buf):
                register_user()
                register_user()
                display_users()

        output = buf.getvalue()
        self.assertIn("User 'Sravan' registered successfully!", output)
        self.assertIn("User 'Developer' registered successfully!", output)
        self.assertIn("ID: 1 | Name: Sravan | Created:", output)
        self.assertIn("ID: 2 | Name: Developer | Created:", output)

    def test_register_user_rejects_empty_name(self) -> None:
        buf = io.StringIO()
        with patch("builtins.input", return_value="   "):
            with redirect_stdout(buf):
                register_user()
                display_users()

        output = buf.getvalue()
        self.assertIn("Name cannot be empty.", output)
        self.assertIn("No users registered yet.", output)

    def test_register_user_handles_eof_gracefully(self) -> None:
        buf = io.StringIO()
        with patch("builtins.input", side_effect=EOFError):
            with redirect_stdout(buf):
                register_user()

        self.assertIn("User registration cancelled.", buf.getvalue())

    def test_database_errors_are_handled_gracefully(self) -> None:
        buf = io.StringIO()
        with patch("core.commands.user_commands.add_user", side_effect=DatabaseError("disk error")):
            with patch("builtins.input", return_value="Alice"):
                with redirect_stdout(buf):
                    register_user()

        with patch("core.commands.user_commands.get_users", side_effect=DatabaseError("disk error")):
            with redirect_stdout(buf):
                display_users()

        output = buf.getvalue()
        self.assertIn("Error: Could not register user", output)
        self.assertIn("Error: Could not retrieve users", output)

    def test_clear_terminal_uses_subprocess_without_shell(self) -> None:
        with patch("core.commands.system_commands.subprocess.run") as mock_run:
            clear_terminal()
        mock_run.assert_called_once()
        args, kwargs = mock_run.call_args
        self.assertIsInstance(args[0], list)
        self.assertFalse(kwargs.get("shell", False))


if __name__ == "__main__":
    unittest.main()
