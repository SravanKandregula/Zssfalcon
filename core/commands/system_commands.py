from __future__ import annotations

import os
import subprocess
from typing import Iterable, Optional, Tuple

from config.settings import APP_AUTHOR, APP_NAME, APP_VERSION
from core.logger import get_logger

logger = get_logger("commands.system")

DEFAULT_HELP_ENTRIES: Tuple[Tuple[str, str], ...] = (
    ("about", "Show application information"),
    ("hello", "Display a greeting"),
    ("help", "Show available commands"),
    ("setup", "Configure your free OpenRouter API key and model"),
    ("ask <prompt>", "Ask the free AI assistant a question"),
    ("ask-file <path>", "Ask the free AI about an explicit local text file"),
    ("chat", "Start an interactive AI chat session"),
    ("history [id]", "List saved conversations or view one by ID"),
    ("resume <id>", "Continue a saved conversation in AI chat"),
    ("delete-history <id|all>", "Delete one or all saved conversations"),
    ("remember <note>", "Save a persistent memory note locally"),
    ("memories", "List saved persistent memories"),
    ("forget <id|all>", "Delete one or all saved memories"),
    ("ai-status", "Show AI model and free-policy status"),
    ("add-user", "Register a user"),
    ("list-users", "Display registered users"),
    ("clear", "Clear terminal"),
    ("exit", "Exit Zssfalcon"),
)


def show_about() -> None:
    """Display application metadata loaded from environment settings."""
    print(
        f"\nApplication : {APP_NAME}\n"
        f"Version     : {APP_VERSION}\n"
        f"Author      : {APP_AUTHOR}\n"
    )


def show_hello() -> None:
    """Display a greeting for the application."""
    print(f"Hello from {APP_NAME}!")


def show_help(commands: Optional[Iterable[Tuple[str, str]]] = None) -> None:
    """Display available CLI commands and their descriptions."""
    entries = list(commands) if commands is not None else list(DEFAULT_HELP_ENTRIES)
    width = max((len(name) for name, _ in entries), default=10)
    lines = ["", "Available Commands:", ""]
    for name, description in entries:
        lines.append(f"{name.ljust(width)} - {description}")
    lines.append("")
    print("\n".join(lines))


def clear_terminal() -> None:
    """Clear the terminal screen without invoking a subshell."""
    cmd = ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"]
    try:
        subprocess.run(cmd, check=False)
    except OSError as exc:
        logger.warning("Failed to clear terminal: %s", exc)
    logger.debug("Terminal cleared")
