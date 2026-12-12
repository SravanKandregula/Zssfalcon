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
from core.commands.ai_commands import ask_ai, show_ai_status
from core.commands.memory_commands import forget_memory, list_memories, remember_note
from core.logger import setup_logging
from database import db
from database.db import initialize_database
from database.memory import add_memory, clear_memories, get_memories


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestPersistentMemory(unittest.TestCase):
    """Tests for user-controlled persistent memory and AI prompt injection."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.temp_dir.name)
        self.db_path = tmp_path / "memory_test.db"
        self.log_path = tmp_path / "memory_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_memory_crud_and_validation(self) -> None:
        with self.assertRaises(ValueError):
            add_memory("   ", db_path=self.db_path)
        with self.assertRaises(ValueError):
            add_memory("a" * 501, db_path=self.db_path)

        m1 = add_memory("User prefers concise Python examples.", db_path=self.db_path)
        m2 = add_memory("Operating system is macOS.", db_path=self.db_path)
        memories = get_memories(db_path=self.db_path)
        self.assertEqual([m[0] for m in memories], [m1, m2])
        self.assertEqual(memories[0][1], "User prefers concise Python examples.")

        self.assertEqual(clear_memories(db_path=self.db_path), 2)
        self.assertEqual(get_memories(db_path=self.db_path), [])

    def test_memory_cli_commands_remember_list_and_forget(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            remember_note("Likes terminal tools")
            remember_note("Prefers free OpenRouter models")
            list_memories()
            forget_memory("1")
            forget_memory("999")
            forget_memory("invalid")

        output = buf.getvalue()
        self.assertIn("Saved memory #1.", output)
        self.assertIn("Saved memory #2.", output)
        self.assertIn("Likes terminal tools", output)
        self.assertIn("Memory #1 deleted.", output)
        self.assertIn("Memory #999 not found.", output)
        self.assertIn("Invalid memory ID.", output)

        with patch("builtins.input", return_value="no"):
            with redirect_stdout(buf):
                forget_memory("all")
        self.assertEqual(len(get_memories(db_path=self.db_path)), 1)

        with patch("builtins.input", return_value="yes"):
            with redirect_stdout(buf):
                forget_memory("all")
        self.assertEqual(len(get_memories(db_path=self.db_path)), 0)

    def test_saved_memories_are_included_only_when_memory_enabled(self) -> None:
        add_memory("User's favorite language is Python.", db_path=self.db_path)
        payload = {
            "model": "openrouter/free",
            "choices": [{"message": {"content": "Python reply"}}],
        }

        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-mem-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch.object(settings, "MEMORY_ENABLED", True):
                    with patch(
                        "core.ai.openrouter.urllib.request.urlopen",
                        return_value=_mock_http_response(payload),
                    ) as mock_enabled:
                        with redirect_stdout(buf):
                            show_ai_status()
                            ask_ai("Hello")

                with patch.object(settings, "MEMORY_ENABLED", False):
                    with patch(
                        "core.ai.openrouter.urllib.request.urlopen",
                        return_value=_mock_http_response(payload),
                    ) as mock_disabled:
                        with redirect_stdout(buf):
                            show_ai_status()
                            ask_ai("Hello again")

        self.assertIn("Enabled (1 saved)", buf.getvalue())
        self.assertIn("Disabled", buf.getvalue())

        enabled_body = json.loads(mock_enabled.call_args[0][0].data.decode("utf-8"))
        self.assertIn(
            "User's favorite language is Python.",
            enabled_body["messages"][0]["content"],
        )

        disabled_body = json.loads(mock_disabled.call_args[0][0].data.decode("utf-8"))
        self.assertNotIn(
            "User's favorite language is Python.",
            disabled_body["messages"][0]["content"],
        )


if __name__ == "__main__":
    unittest.main()
