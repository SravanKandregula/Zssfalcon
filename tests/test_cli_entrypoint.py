from __future__ import annotations

import importlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import main as app_main
from config import settings
from core.logger import setup_logging
from database import db
from database.db import add_user, get_users, initialize_database
from database.history import get_conversations
from database.memory import add_memory, get_memories


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestCLIEntrypoint(unittest.TestCase):
    """Tests for native 'zssfalcon' subcommands, flags, and upgrade safety."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "cli_entry.db"
        self.log_path = self.tmp_path / "cli_entry.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_help_and_version_and_unknown_flag(self) -> None:
        help_buf = io.StringIO()
        with redirect_stdout(help_buf):
            code_h = app_main.main(["--help"])
        self.assertEqual(code_h, 0)
        help_text = help_buf.getvalue()
        self.assertIn("zssfalcon chat", help_text)
        self.assertIn('zssfalcon ask "question"', help_text)
        self.assertIn("zssfalcon setup", help_text)
        self.assertIn("--version", help_text)

        ver_buf = io.StringIO()
        with redirect_stdout(ver_buf):
            code_v = app_main.main(["--version"])
        self.assertEqual(code_v, 0)
        self.assertIn(f"{settings.APP_NAME} {settings.APP_VERSION}", ver_buf.getvalue())

        bad_buf = io.StringIO()
        with redirect_stdout(bad_buf):
            code_bad = app_main.main(["--unknown-flag"])
        self.assertEqual(code_bad, 2)
        self.assertIn("Unknown option: --unknown-flag", bad_buf.getvalue())

    def test_one_shot_ask_and_chat_subcommands(self) -> None:
        ask_resp = _mock_http_response(
            {"model": "openrouter/free", "choices": [{"message": {"content": "Python is versatile."}}]}
        )
        ask_buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-cli-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", return_value=ask_resp):
                    with redirect_stdout(ask_buf):
                        code_ask = app_main.main(["ask", "What", "is", "Python?"])

        self.assertEqual(code_ask, 0)
        self.assertIn("Python is versatile.", ask_buf.getvalue())
        self.assertEqual(len(get_conversations(db_path=self.db_path)), 1)

        chat_resp = _mock_http_response(
            {"model": "openrouter/free", "choices": [{"message": {"content": "Chat works!"}}]}
        )
        chat_buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-cli-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", return_value=chat_resp):
                    with patch("builtins.input", side_effect=["Hello", "exit"]):
                        with redirect_stdout(chat_buf):
                            code_chat = app_main.main(["chat"])

        self.assertEqual(code_chat, 0)
        self.assertIn("Chat works!", chat_buf.getvalue())

    def test_one_shot_setup_preserves_env_outside_package(self) -> None:
        temp_env = self.tmp_path / ".env"
        buf = io.StringIO()
        with patch.dict(os.environ, {}, clear=False):
            try:
                with patch.object(settings, "ENV_FILE", temp_env):
                    with patch.object(settings, "OPENROUTER_API_KEY", ""):
                        with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                            with patch("core.commands.ai_commands.getpass.getpass", return_value="sk-or-one-shot"):
                                with patch("builtins.input", return_value=""):
                                    with redirect_stdout(buf):
                                        code = app_main.main(["setup"])
                self.assertEqual(code, 0)
                self.assertTrue(temp_env.exists())
                self.assertIn("OPENROUTER_API_KEY=sk-or-one-shot", temp_env.read_text(encoding="utf-8"))
            finally:
                os.environ.pop("OPENROUTER_API_KEY", None)
                os.environ.pop("OPENROUTER_MODEL", None)
                importlib.reload(settings)

    def test_reinitialize_preserves_existing_data_and_config(self) -> None:
        initialize_database(self.db_path)
        add_user("Sravan", db_path=self.db_path)
        add_memory("Keep this memory across upgrades", db_path=self.db_path)

        # Simulate upgrade startup re-running initialize_database
        initialize_database(self.db_path)

        self.assertEqual([u[1] for u in get_users(self.db_path)], ["Sravan"])
        self.assertEqual([m[1] for m in get_memories(db_path=self.db_path)], ["Keep this memory across upgrades"])


if __name__ == "__main__":
    unittest.main()
