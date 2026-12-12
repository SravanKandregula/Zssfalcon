from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import main as app_main
from core.dispatcher import CommandDispatcher, build_default_dispatcher
from core.logger import get_logger, setup_logging
from database import db
from database.db import DatabaseError, initialize_database


class TestDispatcherAndLogger(unittest.TestCase):
    """Tests for command dispatching, error isolation, and logging."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "test_dispatcher.db"
        self.log_path = self.tmp_path / "zssfalcon_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_empty_and_unknown_commands_continue_loop(self) -> None:
        dispatcher = build_default_dispatcher()
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertTrue(dispatcher.dispatch("   "))
            self.assertTrue(dispatcher.dispatch("nonexistent"))

        self.assertIn("Unknown command. Type 'help'.", buf.getvalue())

    def test_argument_aware_dispatch_and_no_arg_protection(self) -> None:
        dispatcher = build_default_dispatcher()
        received: list[str] = []
        dispatcher.register_with_args(
            "echo",
            lambda arg: received.append(arg),
            "Echo argument",
        )
        buf = io.StringIO()
        with patch("core.dispatcher.ask_ai") as mock_ask:
            patched_dispatcher = build_default_dispatcher()
            with redirect_stdout(buf):
                self.assertTrue(patched_dispatcher.dispatch("ask What is ZSSFALCON?"))
                self.assertTrue(patched_dispatcher.dispatch("about unexpected-arg"))
                self.assertTrue(dispatcher.dispatch("echo typed args"))

        mock_ask.assert_called_once_with("What is ZSSFALCON?")
        self.assertEqual(received, ["typed args"])
        self.assertIn("Unknown command. Type 'help'.", buf.getvalue())
        self.assertIsNotNone(dispatcher.get_command("ai-status"))

    def test_natural_language_fallback_and_typo_suggestion(self) -> None:
        buf = io.StringIO()
        with patch("core.dispatcher.ask_ai") as mock_ask:
            dispatcher = build_default_dispatcher()
            with redirect_stdout(buf):
                self.assertTrue(dispatcher.dispatch("How do Python lists work?"))
                self.assertTrue(dispatcher.dispatch("? summarize"))
                self.assertTrue(dispatcher.dispatch("hlp"))

        self.assertEqual(
            [call.args[0] for call in mock_ask.call_args_list],
            ["How do Python lists work?", "summarize"],
        )
        self.assertIn("Did you mean 'help'?", buf.getvalue())

    def test_case_insensitive_command_dispatch_and_exit(self) -> None:
        dispatcher = build_default_dispatcher()
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertTrue(dispatcher.dispatch("  HELLO  "))
            self.assertFalse(dispatcher.dispatch("EXIT"))

        output = buf.getvalue()
        self.assertIn("Hello from", output)
        self.assertIn("Shutting down Zssfalcon. Goodbye!", output)

    def test_unhandled_exception_in_command_does_not_crash_dispatcher(self) -> None:
        dispatcher = CommandDispatcher()

        def broken_command() -> None:
            raise RuntimeError("boom")

        dispatcher.register("broken", broken_command, "Broken test command")

        buf = io.StringIO()
        with redirect_stdout(buf):
            keep_running = dispatcher.dispatch("broken")

        self.assertTrue(keep_running)
        self.assertIn("An unexpected error occurred while running 'broken'.", buf.getvalue())

    def test_logger_writes_events_without_duplicate_handlers(self) -> None:
        setup_logging(log_file=self.log_path, level="DEBUG")
        setup_logging(log_file=self.log_path, level="DEBUG")
        logger = get_logger("test")
        logger.info("Test info log entry")
        logger.warning("Test warning log entry")

        root_logger = get_logger()
        self.assertEqual(len(root_logger.handlers), 1)

        content = self.log_path.read_text(encoding="utf-8")
        self.assertEqual(content.count("Test info log entry"), 1)
        self.assertIn("Test warning log entry", content)

    def test_main_handles_eof_and_startup_db_error(self) -> None:
        buf = io.StringIO()
        with patch("builtins.input", side_effect=["about", EOFError]):
            with redirect_stdout(buf):
                exit_code = app_main.main()
        self.assertEqual(exit_code, 0)
        self.assertIn("Input stream closed. Shutting down Zssfalcon. Goodbye!", buf.getvalue())

        err_buf = io.StringIO()
        with patch.object(app_main, "initialize_database", side_effect=DatabaseError("locked")):
            with redirect_stdout(err_buf):
                exit_code = app_main.main()
        self.assertEqual(exit_code, 1)
        self.assertIn("Startup failed: locked", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
