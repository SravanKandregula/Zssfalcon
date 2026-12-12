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
from core.commands.ai_commands import (
    _build_system_prompt,
    ask_ai,
    chat_session,
    personalize_assistant,
)
from core.logger import setup_logging
from database import db
from database.db import add_user, initialize_database
from database.history import get_conversation_messages, get_conversations
from database.preferences import get_preferences, reset_preferences, set_preference


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestPersonalizationAndContinuousChat(unittest.TestCase):
    """Tests for local personalization, chat slash commands, chat continue, and --chat."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.temp_dir.name)
        self.db_path = tmp_path / "personalize_test.db"
        self.log_path = tmp_path / "personalize_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_preferences_default_to_registered_user_and_can_be_customized(self) -> None:
        add_user("Sravan", db_path=self.db_path)
        prefs = get_preferences(self.db_path)
        self.assertEqual(prefs["preferred_name"], "Sravan")

        buf = io.StringIO()
        with patch("builtins.input", side_effect=["Sravan Dev", "teacher", "Python & AI"]):
            with redirect_stdout(buf):
                personalize_assistant()

        updated = get_preferences(self.db_path)
        self.assertEqual(updated["preferred_name"], "Sravan Dev")
        self.assertEqual(updated["response_style"], "teacher")
        self.assertEqual(updated["focus_area"], "Python & AI")

        prompt = _build_system_prompt()
        self.assertIn("Sravan Dev", prompt)
        self.assertIn("teacher", prompt)
        self.assertIn("Python & AI", prompt)

        with redirect_stdout(buf):
            personalize_assistant("reset")
        self.assertEqual(get_preferences(self.db_path)["response_style"], "concise and friendly")

    def test_in_chat_slash_commands_and_chat_continue(self) -> None:
        set_preference("preferred_name", "Sravan", db_path=self.db_path)
        responses = [
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Answer 1"}}]}),
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Continued answer"}}]}),
        ]

        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-chat-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=[responses[0]]) as mock_1:
                    with patch(
                        "builtins.input",
                        side_effect=["/remember Likes dark theme", "/memories", "/help", "First Q", "exit"],
                    ):
                        with redirect_stdout(buf):
                            chat_session()

                convs = get_conversations(db_path=self.db_path)
                self.assertEqual(len(convs), 1)

                with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=[responses[1]]) as mock_2:
                    with patch("builtins.input", side_effect=["Follow-up Q", "exit"]):
                        with redirect_stdout(buf):
                            chat_session("continue")

        output = buf.getvalue()
        self.assertIn("Welcome back, Sravan!", output)
        self.assertIn("Saved memory #1.", output)
        self.assertIn("Likes dark theme", output)
        self.assertIn("Personal AI Chat Shortcuts:", output)
        self.assertIn("Resuming Conversation #1", output)

        sys_msg_1 = json.loads(mock_1.call_args[0][0].data.decode("utf-8"))["messages"][0]["content"]
        self.assertIn("Sravan", sys_msg_1)
        self.assertIn("Likes dark theme", sys_msg_1)

        msgs_2 = json.loads(mock_2.call_args[0][0].data.decode("utf-8"))["messages"]
        self.assertEqual([m["content"] for m in msgs_2 if m["role"] == "user"], ["First Q", "Follow-up Q"])
        self.assertEqual(len(get_conversation_messages(1, db_path=self.db_path)), 4)

    def test_main_dash_dash_chat_flag_starts_directly_in_chat(self) -> None:
        add_user("Sravan", db_path=self.db_path)
        reply = _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Direct chat reply"}}]})
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-flag-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", return_value=reply):
                    with patch("builtins.input", side_effect=["Hi Zssfalcon", "exit"]):
                        with redirect_stdout(buf):
                            code = app_main.main(["--chat"])

        self.assertEqual(code, 0)
        output = buf.getvalue()
        self.assertIn("Welcome back, Sravan!", output)
        self.assertIn("Direct chat reply", output)

    def test_ask_ai_uses_personalized_system_prompt(self) -> None:
        set_preference("preferred_name", "Sravan", db_path=self.db_path)
        set_preference("response_style", "bullet points only", db_path=self.db_path)
        reply = _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "- Point 1"}}]})
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-ask-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", return_value=reply) as mock_open:
                    with redirect_stdout(buf):
                        ask_ai("Summarize Python")

        sys_prompt = json.loads(mock_open.call_args[0][0].data.decode("utf-8"))["messages"][0]["content"]
        self.assertIn("Sravan", sys_prompt)
        self.assertIn("bullet points only", sys_prompt)
        reset_preferences(db_path=self.db_path)


if __name__ == "__main__":
    unittest.main()
