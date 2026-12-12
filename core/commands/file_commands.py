from __future__ import annotations

from pathlib import Path
from typing import List

from config import settings
from core.ai.openrouter import AIError, ChatMessage, OpenRouterClient
from core.commands.ai_commands import _build_system_prompt, _persist_turn
from core.logger import get_logger
from core.ui import (
    BOLD,
    Spinner,
    VIOLET,
    format_ai_response,
    print_error,
    print_warning,
    style,
)

logger = get_logger("commands.file")

_BLOCKED_FILENAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"}
_BLOCKED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".db", ".sqlite", ".sqlite3"}


def _is_sensitive_file(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower in _BLOCKED_FILENAMES or name_lower.startswith(".env."):
        return True
    return path.suffix.lower() in _BLOCKED_SUFFIXES


def ask_about_file(raw_path: str = "") -> None:
    """Explicitly read a user-selected local text file and ask the free AI about it."""
    target_str = raw_path.strip()
    if not target_str:
        try:
            target_str = input("Enter file path: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nFile assistance cancelled.")
            logger.info("File assistance cancelled by input interrupt")
            return

    if not target_str:
        print("File path cannot be empty.")
        return

    path = Path(target_str).expanduser()
    if not path.exists():
        print(f"File not found: {path}")
        return
    if not path.is_file():
        print(f"Not a regular file: {path}")
        return

    if _is_sensitive_file(path):
        print(
            f"Blocked for privacy/security: '{path.name}' appears to be a secret, "
            "key, or database file and will not be uploaded."
        )
        logger.warning("Blocked sensitive file access in ask-file: %s", path.name)
        return

    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"Unsupported file format: '{path.name}' is not a UTF-8 text file.")
        return
    except OSError as exc:
        print(f"Error reading file '{path.name}': {exc}")
        return

    if not content.strip():
        print(f"File '{path.name}' is empty.")
        return

    max_chars = settings.OPENROUTER_MAX_INPUT_CHARS
    if len(content) > max_chars:
        print(
            f"Limit exceeded: '{path.name}' has {len(content)} characters "
            f"(limit is {max_chars}). Please share a smaller file or excerpt."
        )
        logger.warning(
            "Blocked oversized file in ask-file (%d chars > %d limit)",
            len(content),
            max_chars,
        )
        return

    try:
        question = input(
            f"Question about '{path.name}' (press Enter to summarize): "
        ).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nFile assistance cancelled.")
        return

    task_instruction = question or f"Please summarize and explain the file '{path.name}'."
    prompt = (
        f"File: {path.name}\n"
        f"Question: {task_instruction}\n\n"
        f"--- FILE CONTENT ---\n{content}\n--- END FILE CONTENT ---"
    )

    if len(prompt) > max_chars:
        print(
            f"Limit exceeded: Combined file and question ({len(prompt)} characters) "
            f"exceeds the {max_chars}-character limit. Please shorten your question or file."
        )
        return

    client = OpenRouterClient()
    messages: List[ChatMessage] = [{"role": "user", "content": prompt}]
    try:
        with Spinner(f"Analyzing '{path.name}' ({client.model})..."):
            response = client.chat(messages, system_prompt=_build_system_prompt())
    except AIError as exc:
        print()
        print_error(f"AI Error: {exc}")
        print()
        return

    header = style(f"ZSSFALCON ({response.model}):", BOLD, VIOLET)
    formatted_body = format_ai_response(response.content)
    print(f"\n{header}\n{formatted_body}\n")
    if response.truncated:
        print_warning(
            "[Limit exceeded notice: Output was truncated at the free model's "
            "response limit. Ask ZSSFALCON to continue or break the task into smaller parts.]\n"
        )

    history_label = f"[File: {path.name}] {task_instruction}"
    _persist_turn(None, history_label, response)
