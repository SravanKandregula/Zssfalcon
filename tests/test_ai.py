from __future__ import annotations

import importlib
import io
import json
import os
import socket
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict
from unittest.mock import MagicMock, patch

from config import settings
from core.ai.openrouter import (
    AIRequestError,
    LimitExceededError,
    MissingAPIKeyError,
    OpenRouterClient,
    PaidModelBlockedError,
    QuotaExceededError,
    TaskLimitExceededError,
    is_free_model,
)
from core.commands.ai_commands import ask_ai, chat_session, setup_assistant, show_ai_status
from core.logger import setup_logging
from database import db
from database.db import initialize_database


def _mock_http_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestOpenRouterClientAndAICommands(unittest.TestCase):
    """Tests for OpenRouter free-only enforcement, privacy, and AI commands."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.temp_dir.name)
        self.db_path = tmp_path / "ai_test.db"
        self.log_path = tmp_path / "ai_test.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_is_free_model_policy(self) -> None:
        self.assertTrue(is_free_model("openrouter/free"))
        self.assertTrue(is_free_model("meta-llama/llama-3.3-70b-instruct:free"))
        self.assertFalse(is_free_model("openai/gpt-4o"))
        self.assertFalse(is_free_model("openrouter/auto"))
        self.assertFalse(is_free_model("free"))
        self.assertFalse(is_free_model(""))

    def test_paid_model_is_blocked_before_network_call(self) -> None:
        client = OpenRouterClient(api_key="sk-or-test-secret", model="openai/gpt-4o")
        with patch("core.ai.openrouter.urllib.request.urlopen") as mock_open:
            with self.assertRaises(PaidModelBlockedError):
                client.chat([{"role": "user", "content": "Hello"}])
        mock_open.assert_not_called()

    def test_missing_api_key_fails_before_network_call(self) -> None:
        client = OpenRouterClient(api_key="", model="openrouter/free")
        with patch("core.ai.openrouter.urllib.request.urlopen") as mock_open:
            with self.assertRaises(MissingAPIKeyError):
                client.chat([{"role": "user", "content": "Hello"}])
        mock_open.assert_not_called()

    def test_successful_free_model_response(self) -> None:
        client = OpenRouterClient(api_key="sk-or-test-secret", model="openrouter/free")
        payload = {
            "model": "meta-llama/llama-3.3-70b-instruct:free",
            "choices": [{"message": {"content": "Python is a high-level language."}}],
        }
        with patch(
            "core.ai.openrouter.urllib.request.urlopen",
            return_value=_mock_http_response(payload),
        ) as mock_open:
            result = client.chat([{"role": "user", "content": "What is Python?"}])

        self.assertEqual(result.content, "Python is a high-level language.")
        self.assertEqual(result.model, "meta-llama/llama-3.3-70b-instruct:free")
        sent_req = mock_open.call_args[0][0]
        self.assertEqual(sent_req.get_header("Authorization"), "Bearer sk-or-test-secret")

    def test_quota_and_auth_errors_never_expose_api_key(self) -> None:
        secret = "sk-or-very-secret-key-12345"
        client = OpenRouterClient(api_key=secret, model="openrouter/free")

        http_429 = urllib.error.HTTPError(
            url=client.base_url,
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=io.BytesIO(b'{"error": {"message": "Rate limit exceeded"}}'),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=http_429):
            with self.assertRaises(QuotaExceededError) as ctx_429:
                client.chat([{"role": "user", "content": "Hi"}])
        self.assertNotIn(secret, str(ctx_429.exception))

        http_401 = urllib.error.HTTPError(
            url=client.base_url,
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b"{}"),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=http_401):
            with self.assertRaises(AIRequestError) as ctx_401:
                client.chat([{"role": "user", "content": "Hi"}])
        self.assertNotIn(secret, str(ctx_401.exception))
        self.assertNotIn(secret, self.log_path.read_text(encoding="utf-8"))

    def test_ask_ai_and_show_ai_status_mask_key(self) -> None:
        secret = "sk-or-masked-secret"
        payload = {
            "model": "openrouter/free",
            "choices": [{"message": {"content": "2 + 2 equals 4."}}],
        }
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", secret):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch(
                    "core.ai.openrouter.urllib.request.urlopen",
                    return_value=_mock_http_response(payload),
                ):
                    with redirect_stdout(buf):
                        show_ai_status()
                        ask_ai("What is 2 + 2?")

        output = buf.getvalue()
        self.assertIn("Configured", output)
        self.assertIn("Allowed (free-only policy verified)", output)
        self.assertIn("2 + 2 equals 4.", output)
        self.assertNotIn(secret, output)

        empty_buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", ""):
            with patch.object(settings, "OPENROUTER_MODEL", "openai/gpt-4o"):
                with redirect_stdout(empty_buf):
                    show_ai_status()
        self.assertIn("Not set (run 'setup')", empty_buf.getvalue())
        self.assertIn("Blocked (non-free model", empty_buf.getvalue())

    def test_chat_session_multi_turn_and_clear(self) -> None:
        secret = "sk-or-chat-secret"
        responses = [
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Reply 1"}}]}),
            _mock_http_response({"model": "openrouter/free", "choices": [{"message": {"content": "Reply 2"}}]}),
        ]
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", secret):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=responses) as mock_open:
                    with patch("builtins.input", side_effect=["First question", "/clear", "Second question", "exit"]):
                        with redirect_stdout(buf):
                            chat_session()

        output = buf.getvalue()
        self.assertIn("Reply 1", output)
        self.assertIn("Chat context cleared", output)
        self.assertIn("Reply 2", output)
        self.assertIn("Leaving AI chat.", output)

        # Second call after /clear should only include system + second user message
        second_req_body = json.loads(mock_open.call_args_list[1][0][0].data.decode("utf-8"))
        user_messages = [m for m in second_req_body["messages"] if m["role"] == "user"]
        self.assertEqual(user_messages, [{"role": "user", "content": "Second question"}])

    def test_oversized_task_blocked_locally_with_limit_exceeded(self) -> None:
        client = OpenRouterClient(
            api_key="sk-or-test-secret",
            model="openrouter/free",
            max_input_chars=50,
        )
        with patch("core.ai.openrouter.urllib.request.urlopen") as mock_open:
            with self.assertRaises(TaskLimitExceededError) as ctx:
                client.chat([{"role": "user", "content": "x" * 51}])
        mock_open.assert_not_called()
        self.assertIsInstance(ctx.exception, LimitExceededError)
        self.assertIn("Limit exceeded:", str(ctx.exception))

    def test_credits_exhausted_and_context_limit_http_errors(self) -> None:
        client = OpenRouterClient(api_key="sk-or-test-secret", model="openrouter/free")

        http_402 = urllib.error.HTTPError(
            url=client.base_url,
            code=402,
            msg="Payment Required",
            hdrs=None,
            fp=io.BytesIO(b'{"error": {"message": "Insufficient credits"}}'),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=http_402):
            with self.assertRaises(QuotaExceededError) as ctx_402:
                client.chat([{"role": "user", "content": "Hello"}])
        self.assertIn("Limit exceeded:", str(ctx_402.exception))

        http_403_credits = urllib.error.HTTPError(
            url=client.base_url,
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(b'{"error": {"message": "Key limit exceeded"}}'),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=http_403_credits):
            with self.assertRaises(QuotaExceededError):
                client.chat([{"role": "user", "content": "Hello"}])

        http_400_context = urllib.error.HTTPError(
            url=client.base_url,
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=io.BytesIO(b'{"error": {"message": "This model maximum context length is exceeded"}}'),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=http_400_context):
            with self.assertRaises(TaskLimitExceededError) as ctx_400:
                client.chat([{"role": "user", "content": "Big task"}])
        self.assertIn("Limit exceeded:", str(ctx_400.exception))

    def test_timeout_and_truncated_response_report_limit_exceeded(self) -> None:
        client = OpenRouterClient(api_key="sk-or-test-secret", model="openrouter/free", timeout=5)
        with patch(
            "core.ai.openrouter.urllib.request.urlopen",
            side_effect=urllib.error.URLError(socket.timeout("timed out")),
        ):
            with self.assertRaises(TaskLimitExceededError) as ctx_timeout:
                client.chat([{"role": "user", "content": "Big task"}])
        self.assertIn("Limit exceeded:", str(ctx_timeout.exception))

        truncated_payload = {
            "model": "openrouter/free",
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {"content": "Partial answer"},
                }
            ],
        }
        buf = io.StringIO()
        with patch.object(settings, "OPENROUTER_API_KEY", "sk-or-test-secret"):
            with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                with patch(
                    "core.ai.openrouter.urllib.request.urlopen",
                    return_value=_mock_http_response(truncated_payload),
                ):
                    with redirect_stdout(buf):
                        ask_ai("Big task")

        output = buf.getvalue()
        self.assertIn("Partial answer", output)
        self.assertIn("Limit exceeded notice:", output)

    def test_setup_assistant_saves_free_config_and_blocks_paid_model(self) -> None:
        temp_env = Path(self.temp_dir.name) / ".env"
        secret = "sk-or-setup-secret-999"

        buf = io.StringIO()
        with patch.dict(os.environ, {}, clear=False):
            try:
                with patch.object(settings, "ENV_FILE", temp_env):
                    with patch.object(settings, "OPENROUTER_API_KEY", ""):
                        with patch.object(settings, "OPENROUTER_MODEL", "openrouter/free"):
                            with patch("core.commands.ai_commands.getpass.getpass", return_value=secret):
                                with patch("builtins.input", return_value="openai/gpt-4o"):
                                    with redirect_stdout(buf):
                                        setup_assistant()
                            self.assertFalse(temp_env.exists())
                            self.assertIn("Setup blocked:", buf.getvalue())

                            with patch("core.commands.ai_commands.getpass.getpass", return_value=secret):
                                with patch("builtins.input", return_value="meta-llama/llama-3.3-70b-instruct:free"):
                                    with redirect_stdout(buf):
                                        setup_assistant()

                            self.assertTrue(temp_env.exists())
                            saved_text = temp_env.read_text(encoding="utf-8")
                            self.assertIn(f"OPENROUTER_API_KEY={secret}", saved_text)
                            self.assertIn("OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct:free", saved_text)
                            self.assertNotIn(secret, buf.getvalue())
                            self.assertNotIn(secret, self.log_path.read_text(encoding="utf-8"))
            finally:
                os.environ.pop("OPENROUTER_API_KEY", None)
                os.environ.pop("OPENROUTER_MODEL", None)
                importlib.reload(settings)


if __name__ == "__main__":
    unittest.main()
