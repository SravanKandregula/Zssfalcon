from __future__ import annotations

import io
import json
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


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestEndToEndIntegration(unittest.TestCase):
    """End-to-end acceptance tests spanning restarts, persistence, AI, and CLI."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.temp_dir.name)
        self.db_path = tmp_path / "integration.db"
        self.log_path = tmp_path / "integration.log"
        setup_logging(log_file=self.log_path, level="INFO")
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_full_cli_session_persistence_across_restarts(self) -> None:
        ai_reply_1 = _mock_http_response(
            {
                "model": "openrouter/free",
                "choices": [{"message": {"content": "Decorators modify functions cleanly."}}],
            }
        )
        ai_reply_2 = _mock_http_response(
            {
                "model": "openrouter/free",
                "choices": [{"message": {"content": "Sure, here is a follow-up."}}],
            }
        )

        session_1_inputs = [
            "about",
            "add-user",
            "Sravan",
            "remember Learning Python deeply",
            "ask What is a decorator?",
            "exit",
        ]

        out_1 = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-int-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch.object(settings, "MEMORY_ENABLED", True):
                    with patch(
                        "core.ai.openrouter.urllib.request.urlopen",
                        return_value=ai_reply_1,
                    ):
                        with patch("builtins.input", side_effect=session_1_inputs):
                            with redirect_stdout(out_1):
                                exit_1 = app_main.main()

        self.assertEqual(exit_1, 0)
        text_1 = out_1.getvalue()
        self.assertIn("User 'Sravan' registered successfully!", text_1)
        self.assertIn("Saved memory #1.", text_1)
        self.assertIn("Decorators modify functions cleanly.", text_1)

        # Simulate full application restart against the same SQLite database
        session_2_inputs = [
            "list-users",
            "memories",
            "history",
            "resume 1",
            "Give me one more example",
            "exit",
            "forget 1",
            "delete-history 1",
            "exit",
        ]

        out_2 = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-int-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch.object(settings, "MEMORY_ENABLED", True):
                    with patch(
                        "core.ai.openrouter.urllib.request.urlopen",
                        return_value=ai_reply_2,
                    ) as mock_open_2:
                        with patch("builtins.input", side_effect=session_2_inputs):
                            with redirect_stdout(out_2):
                                exit_2 = app_main.main()

        self.assertEqual(exit_2, 0)
        text_2 = out_2.getvalue()
        self.assertIn("ID: 1 | Name: Sravan", text_2)
        self.assertIn("Learning Python deeply", text_2)
        self.assertIn("Resuming Conversation #1", text_2)
        self.assertIn("Sure, here is a follow-up.", text_2)
        self.assertIn("Memory #1 deleted.", text_2)
        self.assertIn("Conversation #1 deleted.", text_2)

        resumed_payload = json.loads(mock_open_2.call_args[0][0].data.decode("utf-8"))
        self.assertIn(
            "Learning Python deeply",
            resumed_payload["messages"][0]["content"],
        )


if __name__ == "__main__":
    unittest.main()
