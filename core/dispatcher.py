from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from core.commands.ai_commands import (
    ask_ai,
    chat_session,
    personalize_assistant,
    resume_chat,
    setup_assistant,
    show_ai_status,
)
from core.commands.file_commands import ask_about_file
from core.commands.history_commands import delete_history, show_history
from core.commands.memory_commands import forget_memory, list_memories, remember_note
from core.commands.system_commands import (
    clear_terminal,
    show_about,
    show_hello,
    show_help,
)
from core.commands.tool_commands import list_tools, run_tool_command
from core.commands.user_commands import display_users, register_user
from core.logger import get_logger
from core.routing.intent_router import route_input
from core.ui import MenuCategory, MenuItem, print_error, print_warning, run_interactive_menu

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
    category: str = "System"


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
        category: str,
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
            category=category,
        )

    def register(
        self,
        name: str,
        handler: NoArgHandler,
        description: str = "",
        exits: bool = False,
        usage: Optional[str] = None,
        category: str = "System",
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
            category=category,
        )

    def register_with_args(
        self,
        name: str,
        handler: ArgHandler,
        description: str = "",
        exits: bool = False,
        usage: Optional[str] = None,
        category: str = "System",
    ) -> None:
        """Register a command handler that receives the trailing argument string."""
        self._add_command(
            name=name,
            invoker=handler,
            description=description,
            exits=exits,
            takes_args=True,
            usage=usage,
            category=category,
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

    def grouped_menu_categories(self) -> Sequence[MenuCategory]:
        """Group registered commands by category preserving registration order."""
        grouped: Dict[str, List[MenuItem]] = {}
        for cmd in self._commands.values():
            if cmd.exits or cmd.name == "menu":
                continue
            grouped.setdefault(cmd.category, []).append(
                (cmd.name, cmd.usage or cmd.name, cmd.description)
            )
        return tuple((cat, items) for cat, items in grouped.items())

    def dispatch(self, raw_command: str) -> bool:
        """Execute a command string; return False if the CLI loop should exit."""
        intent = route_input(
            raw_command,
            self._commands,
            has_ai_fallback=self._fallback_ai is not None,
        )

        if intent.kind == "empty":
            return True

        if intent.kind == "natural_language":
            if not intent.prompt:
                print_warning("Prompt cannot be empty.")
                return True
            logger.info("Routing natural-language query to AI fallback")
            if self._fallback_ai is not None:
                try:
                    self._fallback_ai(intent.prompt)
                except Exception as exc:
                    print_error("An unexpected error occurred while contacting AI.")
                    logger.exception("Unhandled error in AI fallback: %s", exc)
            return True

        if intent.kind == "unknown":
            if intent.suggestion:
                print_warning(
                    f"Unknown command. Did you mean '{intent.suggestion}'? Type 'help'."
                )
            else:
                print_warning("Unknown command. Type 'help'.")
            logger.warning("Unknown command entered: %s", intent.command_name)
            return True

        command = self._commands[intent.command_name]
        logger.info("Executing command: %s", command.name)
        try:
            command.invoker(intent.args)
        except Exception as exc:
            print_error(f"An unexpected error occurred while running '{command.name}'.")
            logger.exception("Unhandled error in command '%s': %s", command.name, exc)
            return True

        return not command.exits


def _exit_cli() -> None:
    print("Shutting down Zssfalcon. Goodbye!")


def build_menu_categories(dispatcher: CommandDispatcher) -> Sequence[MenuCategory]:
    """Return grouped menu categories driven directly by registered commands."""
    return dispatcher.grouped_menu_categories()


def build_default_dispatcher() -> CommandDispatcher:
    """Create a CommandDispatcher populated with the standard Zssfalcon commands."""
    dispatcher = CommandDispatcher(fallback_ai=ask_ai)

    # AI & Files
    dispatcher.register_with_args(
        "chat",
        chat_session,
        "Start personal AI chat (or continue your last chat)",
        usage="chat [continue]",
        category="AI & Files",
    )
    dispatcher.register_with_args(
        "ask",
        ask_ai,
        "Ask the free AI assistant a question",
        usage="ask <prompt>",
        category="AI & Files",
    )
    dispatcher.register_with_args(
        "ask-file",
        ask_about_file,
        "Ask the free AI about an explicit local text file",
        usage="ask-file <path>",
        category="AI & Files",
    )
    dispatcher.register(
        "ai-status",
        show_ai_status,
        "Show AI model and free-policy status",
        category="AI & Files",
    )

    # History & Memory
    dispatcher.register_with_args(
        "history",
        show_history,
        "List saved conversations or view one by ID",
        usage="history [id]",
        category="History & Memory",
    )
    dispatcher.register_with_args(
        "resume",
        resume_chat,
        "Continue a saved conversation in AI chat",
        usage="resume <id>",
        category="History & Memory",
    )
    dispatcher.register_with_args(
        "delete-history",
        delete_history,
        "Delete one or all saved conversations",
        usage="delete-history <id|all>",
        category="History & Memory",
    )
    dispatcher.register_with_args(
        "remember",
        remember_note,
        "Save a persistent memory note locally",
        usage="remember <note>",
        category="History & Memory",
    )
    dispatcher.register(
        "memories",
        list_memories,
        "List saved persistent memories",
        category="History & Memory",
    )
    dispatcher.register_with_args(
        "forget",
        forget_memory,
        "Delete one or all saved memories",
        usage="forget <id|all>",
        category="History & Memory",
    )

    # Users & Tools
    dispatcher.register(
        "tools",
        list_tools,
        "List allowlisted safe local tools",
        category="Users & Tools",
    )
    dispatcher.register_with_args(
        "run-tool",
        run_tool_command,
        "Run a safe local tool",
        usage="run-tool <name> [arg]",
        category="Users & Tools",
    )
    dispatcher.register(
        "add-user",
        register_user,
        "Register a user",
        category="Users & Tools",
    )
    dispatcher.register(
        "list-users",
        display_users,
        "Display registered users",
        category="Users & Tools",
    )

    # System & Setup
    dispatcher.register(
        "setup",
        setup_assistant,
        "Configure your free OpenRouter API key and model",
        category="System",
    )
    dispatcher.register_with_args(
        "personalize",
        personalize_assistant,
        "Customize assistant name, style, and focus",
        usage="personalize [reset]",
        category="System",
    )
    dispatcher.register("about", show_about, "Show application information", category="System")
    dispatcher.register("hello", show_hello, "Display a greeting", category="System")
    dispatcher.register(
        "help",
        lambda: show_help(dispatcher.list_commands()),
        "Show available commands",
        category="System",
    )
    dispatcher.register(
        "menu",
        lambda: run_interactive_menu(
            build_menu_categories(dispatcher),
            dispatcher.dispatch,
        ),
        "Browse and run commands with arrow keys",
        category="System",
    )
    dispatcher.register("clear", clear_terminal, "Clear terminal", category="System")
    dispatcher.register("exit", _exit_cli, "Exit Zssfalcon", exits=True, category="System")
    return dispatcher
