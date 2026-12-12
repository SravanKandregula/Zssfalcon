from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

from config import settings
from core.ai.ollama_provider import OllamaProvider
from core.ai.openrouter import OpenRouterClient, PaidModelBlockedError, QuotaExceededError
from core.ai.orchestrator import AIOrchestrator
from core.commands.ai_commands import _send_and_display
from core.logger import setup_logging
from core.services.conversation_service import ConversationService
from core.services.file_service import FileSecurityError, FileService
from core.services.memory_service import MemoryService
from core.tools import ToolExecutionError, build_default_tool_registry
from core.tools.registry import ToolRegistry
from database import db
from database.db import initialize_database
from database.history import get_conversations


class _FakeSSEResponse:
    def __init__(self, lines: List[bytes]) -> None:
        self._lines = lines

    def __iter__(self) -> Any:
        return iter(self._lines)

    def __enter__(self) -> "_FakeSSEResponse":
        return self

    def __exit__(self, *_args: Any) -> bool:
        return False


def _mock_json_response(payload: Dict[str, Any]) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = encoded
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


class TestStreamingToolsOllamaAndFileSecurity(unittest.TestCase):
    """Tests for SSE streaming, interruptions, retries, FileService, tools, and Ollama."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.temp_dir.name)
        self.db_path = self.tmp_path / "arch.db"
        self.log_path = self.tmp_path / "arch.log"
        setup_logging(log_file=self.log_path, level="DEBUG")
        initialize_database(self.db_path)
        self.db_patch = patch.object(db, "DB_PATH", self.db_path)
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_openrouter_sse_streaming_and_paid_model_block(self) -> None:
        client = OpenRouterClient(api_key="sk-or-stream-test", model="openrouter/free")
        sse_lines = [
            b'data: {"model":"openrouter/free","choices":[{"delta":{"content":"Hello "}}]}\n',
            b'data: {"model":"openrouter/free","choices":[{"delta":{"content":"world!"},"finish_reason":"stop"}]}\n',
            b"data: [DONE]\n",
        ]
        with patch(
            "core.ai.openrouter.urllib.request.urlopen",
            return_value=_FakeSSEResponse(sse_lines),
        ):
            chunks = list(client.stream_chat([{"role": "user", "content": "Hi"}]))

        text = "".join(c.delta for c in chunks)
        self.assertEqual(text, "Hello world!")
        self.assertTrue(chunks[-1].done)

        paid_client = OpenRouterClient(api_key="sk-or-stream-test", model="openai/gpt-4o")
        with self.assertRaises(PaidModelBlockedError):
            list(paid_client.stream_chat([{"role": "user", "content": "Hi"}]))

    def test_streaming_keyboard_interrupt_does_not_persist_partial_turn(self) -> None:
        def _interrupt_stream(*_args: Any, **_kwargs: Any) -> Any:
            yield MagicMock(delta="Partial ", model="openrouter/free", done=False, truncated=False)
            raise KeyboardInterrupt()

        mock_provider = MagicMock()
        mock_provider.provider_name = "openrouter"
        mock_provider.active_model = "openrouter/free"
        mock_provider.stream_chat.side_effect = _interrupt_stream

        orchestrator = AIOrchestrator(
            provider=mock_provider,
            memory_service=MemoryService(self.db_path),
            conversation_service=ConversationService(self.db_path),
        )
        buf = io.StringIO()
        with patch("core.commands.ai_commands.is_interactive_tty", return_value=True):
            with patch.object(settings, "OPENROUTER_STREAM", True):
                with redirect_stdout(buf):
                    resp = _send_and_display(
                        orchestrator,
                        [{"role": "user", "content": "Stream test"}],
                        query="Stream test",
                    )

        self.assertIsNone(resp)
        self.assertIn("[Response interrupted.]", buf.getvalue())
        self.assertEqual(get_conversations(db_path=self.db_path), [])

    def test_openrouter_retries_transient_503_then_succeeds(self) -> None:
        client = OpenRouterClient(
            api_key="sk-or-retry",
            model="openrouter/free",
            max_retries=1,
            retry_delay=0.0,
        )
        err_503 = urllib.error.HTTPError(
            url=client.base_url,
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=io.BytesIO(b"{}"),
        )
        ok_resp = _mock_json_response(
            {"model": "openrouter/free", "choices": [{"message": {"content": "Recovered!"}}]}
        )
        with patch(
            "core.ai.openrouter.urllib.request.urlopen",
            side_effect=[err_503, ok_resp],
        ) as mock_open:
            result = client.chat([{"role": "user", "content": "Ping"}])
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(result.content, "Recovered!")

        err_429 = urllib.error.HTTPError(
            url=client.base_url,
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=io.BytesIO(b"{}"),
        )
        with patch("core.ai.openrouter.urllib.request.urlopen", side_effect=[err_429, err_429]):
            with self.assertRaises(QuotaExceededError):
                client.chat([{"role": "user", "content": "Ping"}])

    def test_file_service_blocks_symlinks_and_sensitive_dirs_and_chunks_text(self) -> None:
        service = FileService(max_chunks=5)
        secret_env = self.tmp_path / ".env"
        secret_env.write_text("OPENROUTER_API_KEY=secret", encoding="utf-8")
        symlink_path = self.tmp_path / "innocent.txt"
        os.symlink(secret_env, symlink_path)

        with self.assertRaises(FileSecurityError):
            service.load_text_file(str(symlink_path))

        ssh_dir = self.tmp_path / ".ssh"
        ssh_dir.mkdir()
        ssh_pub = ssh_dir / "config"
        ssh_pub.write_text("Host github.com", encoding="utf-8")
        with self.assertRaises(FileSecurityError):
            service.load_text_file(str(ssh_pub))

        large_file = self.tmp_path / "big.txt"
        large_file.write_text(("Line of text\n" * 60), encoding="utf-8")
        loaded = service.load_text_file(str(large_file), chunk_chars=250)
        self.assertGreater(len(loaded.chunks), 1)

        mock_provider = MagicMock()
        mock_provider.provider_name = "openrouter"
        mock_provider.active_model = "openrouter/free"
        mock_provider.chat.return_value = MagicMock(
            content="Chunk summary",
            model="openrouter/free",
            truncated=False,
            provider="openrouter",
        )
        orchestrator = AIOrchestrator(
            provider=mock_provider,
            memory_service=MemoryService(self.db_path),
            conversation_service=ConversationService(self.db_path),
        )
        final = orchestrator.analyze_file(loaded, "Summarize", max_chunks=10, stream=False)
        self.assertEqual(final.content, "Chunk summary")
        self.assertEqual(mock_provider.chat.call_count, len(loaded.chunks) + 1)

    def test_tool_registry_permissions_and_builtin_tools(self) -> None:
        registry = build_default_tool_registry()
        self.assertEqual(registry.execute("calc", "2 + 3 * 4"), "14")
        with self.assertRaises(ToolExecutionError):
            registry.execute("calc", "__import__('os').system('ls')")
        with self.assertRaises(ToolExecutionError):
            registry.execute("calc", "1 / 0")
        self.assertRegex(registry.execute("now"), r"\d{4}-\d{2}-\d{2}")

        custom = ToolRegistry()
        custom.register("danger", lambda arg: f"ran {arg}", "Sensitive action", permission="confirm_required")
        with self.assertRaises(ToolExecutionError):
            custom.execute("danger", "test", confirm_fn=lambda _p: False)
        self.assertEqual(
            custom.execute("danger", "test", confirm_fn=lambda _p: True),
            "ran test",
        )

    def test_ollama_provider_chat_streaming_and_offline_error(self) -> None:
        ollama = OllamaProvider(base_url="http://localhost:11434", model="llama3.2")
        ok = _mock_json_response({"model": "llama3.2", "message": {"content": "Local reply"}})
        with patch("core.ai.ollama_provider.urllib.request.urlopen", return_value=ok):
            resp = ollama.chat([{"role": "user", "content": "Hello"}])
        self.assertEqual(resp.content, "Local reply")
        self.assertEqual(resp.provider, "ollama")

        ndjson = [
            b'{"model":"llama3.2","message":{"content":"Hi "},"done":false}\n',
            b'{"model":"llama3.2","message":{"content":"local"},"done":true}\n',
        ]
        with patch(
            "core.ai.ollama_provider.urllib.request.urlopen",
            return_value=_FakeSSEResponse(ndjson),
        ):
            streamed = "".join(c.delta for c in ollama.stream_chat([{"role": "user", "content": "Hi"}]))
        self.assertEqual(streamed, "Hi local")

        with patch(
            "core.ai.ollama_provider.urllib.request.urlopen",
            side_effect=urllib.error.URLError("Connection refused"),
        ):
            with self.assertRaises(Exception) as ctx:
                ollama.chat([{"role": "user", "content": "Hi"}])
        self.assertIn("Ollama is unavailable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
