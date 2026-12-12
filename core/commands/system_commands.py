from __future__ import annotations

import os
import subprocess
from typing import Iterable, Optional, Tuple

from config.settings import APP_AUTHOR, APP_NAME, APP_VERSION
from core.logger import get_logger
from core.ui import BRIGHT_CYAN, BOLD, GREEN, print_grouped_help, print_section, style

logger = get_logger("commands.system")

DEFAULT_HELP_ENTRIES: Tuple[Tuple[str, str], ...] = (
    ("about", "Show application information"),
    ("hello", "Display a greeting"),
    ("help", "Show available commands"),
    ("menu", "Browse and run commands with arrow keys"),
    ("setup", "Configure your free OpenRouter API key and model"),
    ("ask <prompt>", "Ask the free AI assistant a question"),
    ("ask-file <path>", "Ask the free AI about an explicit local text file"),
    ("chat [continue]", "Start personal AI chat (or continue your last chat)"),
    ("personalize [reset]", "Customize assistant name, style, and focus"),
    ("history [id]", "List saved conversations or view one by ID"),
    ("resume <id>", "Continue a saved conversation in AI chat"),
    ("delete-history <id|all>", "Delete one or all saved conversations"),
    ("remember <note>", "Save a persistent memory note locally"),
    ("memories", "List saved persistent memories"),
    ("forget <id|all>", "Delete one or all saved memories"),
    ("tools", "List allowlisted safe local tools"),
    ("run-tool <name> [arg]", "Run a safe local tool"),
    ("ai-status", "Show AI model and free-policy status"),
    ("add-user", "Register a user"),
    ("list-users", "Display registered users"),
    ("clear", "Clear terminal"),
    ("exit", "Exit Zssfalcon"),
)


def show_about() -> None:
    """Display application metadata loaded from environment settings."""
    print_section(f"{APP_NAME} — Application Information")
    print(
        f"Application : {style(APP_NAME, BOLD, BRIGHT_CYAN)}\n"
        f"Version     : {style(APP_VERSION, GREEN)}\n"
        f"Author      : {APP_AUTHOR}\n"
    )


def show_hello() -> None:
    """Display a greeting for the application."""
    print(style(f"Hello from {APP_NAME}!", BOLD, BRIGHT_CYAN))


def show_help(commands: Optional[Iterable[Tuple[str, str]]] = None) -> None:
    """Display available CLI commands and their descriptions."""
    entries = list(commands) if commands is not None else list(DEFAULT_HELP_ENTRIES)
    print_grouped_help(entries)


def clear_terminal() -> None:
    """Clear the terminal screen without invoking a subshell."""
    cmd = ["cmd", "/c", "cls"] if os.name == "nt" else ["clear"]
    try:
        subprocess.run(cmd, check=False)
    except OSError as exc:
        logger.warning("Failed to clear terminal: %s", exc)
    logger.debug("Terminal cleared")
