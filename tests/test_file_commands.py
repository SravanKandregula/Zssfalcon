from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict
from unittest.mock import MagicMock, patch

from config import settings
from core.commands.file_commands import ask_about_file
from core.logger import setup_logging
from database import db
from database.db import initialize_database
from database.history import get_conversations


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestFileCommands(unittest.TestCase):
    """Tests for user-explicit local file assistance (ask-file)."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "file_test.db"
        self.log_path = self.tmp_path / "file_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_blocks_sensitive_files_before_reading_or_uploading(self) -> None:
        env_file = self.tmp_path / ".env"
        env_file.write_text("OPENROUTER_API_KEY=secret\n", encoding="utf-8")
        key_file = self.tmp_path / "private.pem"
        key_file.write_text("SECRET", encoding="utf-8")

        buf = io.StringIO()
        with patch("core.ai.openrouter.urllib.request.urlopen") as mock_open:
            with redirect_stdout(buf):
                ask_about_file(str(env_file))
                ask_about_file(str(key_file))

        mock_open.assert_not_called()
        self.assertEqual(buf.getvalue().count("Blocked for privacy/security:"), 2)

    def test_missing_binary_and_oversized_files_fail_safely(self) -> None:
        binary_file = self.tmp_path / "data.bin"
        binary_file.write_bytes(b"\xff\xfe\x00\x01")
        big_file = self.tmp_path / "large.txt"
        big_file.write_text("a" * 100, encoding="utf-8")

        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_MAX_INPUT_CHARS", 50):
            with redirect_stdout(buf):
                ask_about_file(str(self.tmp_path / "missing.txt"))
                ask_about_file(str(binary_file))
                ask_about_file(str(big_file))

        output = buf.getvalue()
        self.assertIn("File not found:", output)
        self.assertIn("not a UTF-8 text file", output)
        self.assertIn("Limit exceeded:", output)

    def test_ask_about_file_summarizes_and_saves_history(self) -> None:
        note_file = self.tmp_path / "sample.py"
        note_file.write_text("def greet(name):\n    return f'Hi {name}'\n", encoding="utf-8")
        payload = {
            "model": "openrouter/free",
            "choices": [{"message": {"content": "Defines a greet helper function."}}],
        }

        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-file-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch(
                    "core.ai.openrouter.urllib.request.urlopen",
                    return_value=_mock_http_response(payload),
                ) as mock_open:
                    with patch("builtins.input", return_value=""):
                        with redirect_stdout(buf):
                            ask_about_file(str(note_file))

        output = buf.getvalue()
        self.assertIn("Defines a greet helper function.", output)
        sent_body = json.loads(mock_open.call_args[0][0].data.decode("utf-8"))
        self.assertIn("def greet(name):", sent_body["messages"][-1]["content"])

        convs = get_conversations(db_path=self.db_path)
        self.assertEqual(len(convs), 1)
        self.assertIn("[File: sample.py]", convs[0][1])


if __name__ == "__main__":
    unittest.main()
