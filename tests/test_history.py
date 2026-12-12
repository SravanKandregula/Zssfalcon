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
from core.commands.ai_commands import (
    ask_ai,
    chat_session,
    delete_history,
    resume_chat,
    show_history,
)
from core.logger import setup_logging
from database import db
from database.db import add_user, get_users, initialize_database
from database.history import (
    add_message,
    clear_all_conversations,
    create_conversation,
    delete_conversation,
    get_conversation_messages,
    get_conversations,
)


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestConversationHistory(unittest.TestCase):
    """Tests for local SQLite conversation persistence, history, resume, and deletion."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.temp_dir.name)
        self.db_path = tmp_path / "history_test.db"
        self.log_path = tmp_path / "history_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_schema_preserves_existing_users_and_cascades_deletes(self) -> None:
        add_user("Sravan", db_path=self.db_path)
        initialize_database(self.db_path)

        users = get_users(self.db_path)
        self.assertEqual([u[1] for u in users], ["Sravan"])

        conv_id = create_conversation("Explain Python decorators", db_path=self.db_path)
        add_message(conv_id, "user", "Explain Python decorators", db_path=self.db_path)
        add_message(
            conv_id,
            "assistant",
            "Decorators wrap functions.",
            model="openrouter/free",
            db_path=self.db_path,
        )

        summaries = get_conversations(db_path=self.db_path)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0][0], conv_id)
        self.assertEqual(summaries[0][3], 2)

        self.assertTrue(delete_conversation(conv_id, db_path=self.db_path))
        self.assertEqual(get_conversation_messages(conv_id, db_path=self.db_path), [])
        self.assertEqual(get_conversations(db_path=self.db_path), [])

    def test_ask_ai_persists_only_successful_responses(self) -> None:
        payload = {
            "model": "openrouter/free",
            "choices": [{"message": {"content": "Lists are mutable sequences."}}],
        }
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", ""):
            with redirect_stdout(buf):
                ask_ai("Should not save")
        self.assertEqual(get_conversations(db_path=self.db_path), [])

        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-history-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch(
                    "core.ai.openrouter.urllib.request.urlopen",
                    return_value=_mock_http_response(payload),
                ):
                    with redirect_stdout(buf):
                        ask_ai("What are Python lists?")

        convs = get_conversations(db_path=self.db_path)
        self.assertEqual(len(convs), 1)
        self.assertEqual(convs[0][1], "What are Python lists?")
        msgs = get_conversation_messages(convs[0][0], db_path=self.db_path)
        self.assertEqual(len(msgs), 2)
        self.assertEqual(msgs[0][1], "user")
        self.assertEqual(msgs[1][1], "assistant")

    def test_chat_history_inspect_and_resume(self) -> None:
        responses = [
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Hi there!"}}]}),
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Here is step 2."}}]}),
        ]
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-history-test"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=[responses[0]]):
                    with patch("builtins.input", side_effect=["Hello Zssfalcon", "exit"]):
                        with redirect_stdout(buf):
                            chat_session()

                convs = get_conversations(db_path=self.db_path)
                self.assertEqual(len(convs), 1)
                conv_id = convs[0][0]

                with redirect_stdout(buf):
                    show_history()
                    show_history(str(conv_id))

                with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=[responses[1]]) as mock_open:
                    with patch("builtins.input", side_effect=["Give me step 2", "exit"]):
                        with redirect_stdout(buf):
                            resume_chat(str(conv_id))

        output = buf.getvalue()
        self.assertIn("Saved Conversations:", output)
        self.assertIn("Hello Zssfalcon", output)
        self.assertIn("Resuming Conversation #1 (2 message(s) in context", output)
        self.assertIn("Here is step 2.", output)

        resumed_payload = json.loads(mock_open.call_args[0][0].data.decode("utf-8"))
        user_turns = [m["content"] for m in resumed_payload["messages"] if m["role"] == "user"]
        self.assertEqual(user_turns, ["Hello Zssfalcon", "Give me step 2"])

        msgs = get_conversation_messages(conv_id, db_path=self.db_path)
        self.assertEqual(len(msgs), 4)

    def test_delete_history_commands_and_clear_all(self) -> None:
        c1 = create_conversation("First", db_path=self.db_path)
        add_message(c1, "user", "First question", db_path=self.db_path)
        c2 = create_conversation("Second", db_path=self.db_path)
        add_message(c2, "user", "Second question", db_path=self.db_path)

        buf = io.StringIO()
        with redirect_stdout(buf):
            delete_history(str(c1))
            delete_history("999")
            delete_history("invalid")

        output = buf.getvalue()
        self.assertIn(f"Conversation #{c1} deleted.", output)
        self.assertIn("Conversation #999 not found.", output)
        self.assertIn("Invalid conversation ID.", output)

        with patch("builtins.input", return_value="no"):
            with redirect_stdout(buf):
                delete_history("all")
        self.assertEqual(len(get_conversations(db_path=self.db_path)), 1)

        with patch("builtins.input", return_value="yes"):
            with redirect_stdout(buf):
                delete_history("all")
        self.assertEqual(len(get_conversations(db_path=self.db_path)), 0)
        self.assertEqual(clear_all_conversations(db_path=self.db_path), 0)


if __name__ == "__main__":
    unittest.main()
