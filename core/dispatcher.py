from __future__ import annotations

from dataclasses import dataclass
import difflib
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from core.commands.ai_commands import (
    ask_ai,
    chat_session,
    delete_history,
    personalize_assistant,
    resume_chat,
    setup_assistant,
    show_ai_status,
    show_history,
)
from core.commands.file_commands import ask_about_file
from core.commands.memory_commands import forget_memory, list_memories, remember_note
from core.commands.system_commands import (
    clear_terminal,
    show_about,
    show_hello,
    show_help,
)
from core.commands.user_commands import display_users, register_user
from core.logger import get_logger
from core.ui import MenuCategory, print_error, print_warning, run_interactive_menu

logger = get_logger("dispatcher")

NoArgHandler = Callable[[], None]
ArgHandler = Callable[[str], None]


@dataclass(frozen=True)
class Command:
    """Represents a registered CLI command."""

    name: str
    description: str
    invoker: ArgHandler
    exits: bool = False
    takes_args: bool = False
    usage: Optional[str] = None


class CommandDispatcher:
    """Registry and router for CLI commands."""

    def __init__(self, fallback_ai: Optional[ArgHandler] = None) -> None:
        self._commands: Dict[str, Command] = {}
        self._fallback_ai = fallback_ai

    def set_fallback_ai(self, handler: Optional[ArgHandler]) -> None:
        """Set or update the natural-language fallback handler."""
        self._fallback_ai = handler

    def _add_command(
        self,
        name: str,
        invoker: ArgHandler,
        description: str,
        exits: bool,
        takes_args: bool,
        usage: Optional[str],
    ) -> None:
        key = name.strip().lower()
        if not key:
            raise ValueError("Command name cannot be empty.")
        self._commands[key] = Command(
            name=key,
            description=description,
            invoker=invoker,
            exits=exits,
            takes_args=takes_args,
            usage=usage,
        )

    def register(
        self,
        name: str,
        handler: NoArgHandler,
        description: str = "",
        exits: bool = False,
        usage: Optional[str] = None,
    ) -> None:
        """Register a zero-argument command handler under a normalized name."""

        def _invoke(_args: str) -> None:
            handler()

        self._add_command(
            name=name,
            invoker=_invoke,
            description=description,
            exits=exits,
            takes_args=False,
            usage=usage,
        )

    def register_with_args(
        self,
        name: str,
        handler: ArgHandler,
        description: str = "",
        exits: bool = False,
        usage: Optional[str] = None,
    ) -> None:
        """Register a command handler that receives the trailing argument string."""
        self._add_command(
            name=name,
            invoker=handler,
            description=description,
            exits=exits,
            takes_args=True,
            usage=usage,
        )

    def list_commands(self) -> List[Tuple[str, str]]:
        """Return registered commands as (display_name, description) tuples."""
        return [
            (cmd.usage or cmd.name, cmd.description)
            for cmd in self._commands.values()
        ]

    def command_names(self) -> List[str]:
        """Return normalized command names for autocomplete and history."""
        return list(self._commands.keys())

    def get_command(self, name: str) -> Optional[Command]:
        """Look up a registered command by normalized name."""
        return self._commands.get(name.strip().lower())

    def dispatch(self, raw_command: str) -> bool:
        """Execute a command string; return False if the CLI loop should exit."""
        stripped = raw_command.strip()
        if not stripped:
            return True

        exact_key = stripped.lower()
        command = self._commands.get(exact_key)
        args = ""

        if command is None:
            parts = stripped.split(maxsplit=1)
            candidate = parts[0].lower()
            candidate_cmd = self._commands.get(candidate)
            if candidate_cmd is not None:
                if candidate_cmd.takes_args:
                    command = candidate_cmd
                    args = parts[1].strip() if len(parts) > 1 else ""
            elif self._fallback_ai is not None and (
                stripped.startswith("?") or len(parts) > 1 or stripped.endswith("?")
            ):
                prompt = stripped[1:].strip() if stripped.startswith("?") else stripped
                if not prompt:
                    print_warning("Prompt cannot be empty.")
                    return True
                logger.info("Routing natural-language query to AI fallback")
                try:
                    self._fallback_ai(prompt)
                except Exception as exc:
                    print_error("An unexpected error occurred while contacting AI.")
                    logger.exception("Unhandled error in AI fallback: %s", exc)
                return True

        if command is None:
            first_token = stripped.split(maxsplit=1)[0].lower()
            matches = (
                []
                if first_token in self._commands
                else difflib.get_close_matches(
                    first_token, self._commands.keys(), n=1, cutoff=0.6
                )
            )
            if matches:
                print_warning(
                    f"Unknown command. Did you mean '{matches[0]}'? Type 'help'."
                )
            else:
                print_warning("Unknown command. Type 'help'.")
            logger.warning("Unknown command entered: %s", first_token)
            return True

        logger.info("Executing command: %s", command.name)
        try:
            command.invoker(args)
        except Exception as exc:
            print_error(f"An unexpected error occurred while running '{command.name}'.")
            logger.exception("Unhandled error in command '%s': %s", command.name, exc)
            return True

        return not command.exits


def _exit_cli() -> None:
    print("Shutting down Zssfalcon. Goodbye!")


def build_menu_categories(dispatcher: CommandDispatcher) -> Sequence[MenuCategory]:
    """Group registered commands into pages for arrow-key menu navigation."""
    def _entry(key: str) -> Tuple[str, str, str]:
        cmd = dispatcher.get_command(key)
        if cmd is None:
            return (key, key, "")
        return (cmd.name, cmd.usage or cmd.name, cmd.description)

    return (
        ("AI & Files", [_entry("chat"), _entry("ask"), _entry("ask-file"), _entry("ai-status")]),
        (
            "History & Memory",
            [
                _entry("history"),
                _entry("resume"),
                _entry("delete-history"),
                _entry("remember"),
                _entry("memories"),
                _entry("forget"),
            ],
        ),
        ("Users", [_entry("add-user"), _entry("list-users")]),
        ("System", [_entry("setup"), _entry("personalize"), _entry("about"), _entry("hello"), _entry("help"), _entry("clear")]),
    )


def build_default_dispatcher() -> CommandDispatcher:
    """Create a CommandDispatcher populated with the standard Zssfalcon commands."""
    dispatcher = CommandDispatcher(fallback_ai=ask_ai)
    dispatcher.register("about", show_about, "Show application information")
    dispatcher.register("hello", show_hello, "Display a greeting")
    dispatcher.register(
        "help",
        lambda: show_help(dispatcher.list_commands()),
        "Show available commands",
    )
    dispatcher.register(
        "menu",
        lambda: run_interactive_menu(
            build_menu_categories(dispatcher),
            dispatcher.dispatch,
        ),
        "Browse and run commands with arrow keys",
    )
    dispatcher.register(
        "setup",
        setup_assistant,
        "Configure your free OpenRouter API key and model",
    )
    dispatcher.register_with_args(
        "ask",
        ask_ai,
        "Ask the free AI assistant a question",
        usage="ask <prompt>",
    )
    dispatcher.register_with_args(
        "ask-file",
        ask_about_file,
        "Ask the free AI about an explicit local text file",
        usage="ask-file <path>",
    )
    dispatcher.register_with_args(
        "chat",
        chat_session,
        "Start personal AI chat (or continue your last chat)",
        usage="chat [continue]",
    )
    dispatcher.register_with_args(
        "personalize",
        personalize_assistant,
        "Customize assistant name, style, and focus",
        usage="personalize [reset]",
    )
    dispatcher.register_with_args(
        "history",
        show_history,
        "List saved conversations or view one by ID",
        usage="history [id]",
    )
    dispatcher.register_with_args(
        "resume",
        resume_chat,
        "Continue a saved conversation in AI chat",
        usage="resume <id>",
    )
    dispatcher.register_with_args(
        "delete-history",
        delete_history,
        "Delete one or all saved conversations",
        usage="delete-history <id|all>",
    )
    dispatcher.register_with_args(
        "remember",
        remember_note,
        "Save a persistent memory note locally",
        usage="remember <note>",
    )
    dispatcher.register("memories", list_memories, "List saved persistent memories")
    dispatcher.register_with_args(
        "forget",
        forget_memory,
        "Delete one or all saved memories",
        usage="forget <id|all>",
    )
    dispatcher.register("ai-status", show_ai_status, "Show AI model and free-policy status")
    dispatcher.register("add-user", register_user, "Register a user")
    dispatcher.register("list-users", display_users, "Display registered users")
    dispatcher.register("clear", clear_terminal, "Clear terminal")
    dispatcher.register("exit", _exit_cli, "Exit Zssfalcon", exits=True)
    return dispatcher
