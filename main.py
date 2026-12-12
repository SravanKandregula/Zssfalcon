from __future__ import annotations

from pathlib import Path
import sys
from typing import Optional, Sequence

from config import settings
from core.commands.ai_commands import ask_ai, chat_session_with_reason, setup_assistant
from core.dispatcher import build_default_dispatcher
from core.logger import get_logger
from core.ui import (
    BOLD,
    CYAN,
    configure_readline,
    print_error,
    print_warning,
    render_banner,
    save_readline_history,
    style,
)
from database.db import DatabaseError, initialize_database

logger = get_logger("main")


def show_banner() -> None:
    """Print the CLI startup banner with the ZSSFALCON logo."""
    print(
        render_banner(
            settings.OPENROUTER_MODEL,
            settings.APP_VERSION,
            api_key_configured=bool(settings.OPENROUTER_API_KEY),
        )
    )


def format_cli_help() -> str:
    """Return top-level terminal command usage text for 'zssfalcon --help'."""
    return (
        f"{settings.APP_NAME} {settings.APP_VERSION} — Your Intelligence. Your Terminal.\n\n"
        "Usage:\n"
        "  zssfalcon                  Launch interactive ZSSFALCON terminal UI\n"
        "  zssfalcon chat [continue]  Start continuous personal AI chat\n"
        "  zssfalcon ask \"question\"   Ask a single AI question and exit\n"
        "  zssfalcon setup            Configure free OpenRouter API key and model\n"
        "  zssfalcon <command>        Run any built-in command directly (e.g. ai-status, menu, tools)\n\n"
        "Options:\n"
        "  -h, --help                 Show this help message and exit\n"
        "  -V, --version              Show version information and exit\n"
        "      --chat                 Start directly in continuous personal AI chat\n"
        "      --cli                  Force standard command prompt even if DEFAULT_CHAT_MODE=true\n"
    )


def _run_one_shot(args: Sequence[str]) -> Optional[int]:
    """Handle direct CLI flags/subcommands; return exit code or None to enter REPL."""
    first = args[0]
    lowered = first.lower()

    if lowered in {"-h", "--help"}:
        print(format_cli_help())
        return 0

    if lowered in {"-v", "--version"}:
        print(f"{settings.APP_NAME} {settings.APP_VERSION}")
        return 0

    if first.startswith("-") and lowered not in {"--chat", "--cli"}:
        print_error(f"Unknown option: {first}")
        print(format_cli_help())
        return 2

    try:
        initialize_database()
    except DatabaseError as exc:
        print_error(f"Startup failed: {exc}")
        logger.error("Application startup aborted due to database error: %s", exc)
        return 1

    if lowered == "setup" and len(args) == 1:
        setup_assistant()
        return 0

    if lowered == "ask":
        prompt_text = " ".join(args[1:]).strip()
        ask_ai(prompt_text)
        return 0

    if lowered in {"chat", "--chat"}:
        show_banner()
        chat_arg = " ".join(args[1:]).strip() if lowered == "chat" else "continue"
        reason = chat_session_with_reason(chat_arg)
        if reason == "exit":
            return 0
        return None

    if lowered == "--cli":
        return None

    dispatcher = build_default_dispatcher()
    dispatcher.dispatch(" ".join(args))
    return 0


def _resolve_cli_args(argv: Optional[Sequence[str]]) -> list[str]:
    """Read CLI arguments when invoked as zssfalcon/main.py, ignoring test runner args."""
    if argv is not None:
        return list(argv)
    invoked_as = Path(sys.argv[0]).name.lower() if sys.argv else ""
    if invoked_as.startswith(("zssfalcon", "main.py")):
        return list(sys.argv[1:])
    return []


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the Zssfalcon interactive CLI application or one-shot subcommand."""
    args = _resolve_cli_args(argv)
    logger.info("Starting Zssfalcon CLI")

    if not settings.ENV_LOADED:
        logger.warning(".env file not found; using default configuration values")
    if settings.LOG_LEVEL_INVALID:
        logger.warning("Invalid LOG_LEVEL configured; falling back to INFO")

    banner_shown = False
    if args:
        if args[0].lower() in {"chat", "--chat"}:
            banner_shown = True
        exit_code = _run_one_shot(args)
        if exit_code is not None:
            logger.info("Zssfalcon CLI shutdown complete")
            return exit_code
    else:
        try:
            initialize_database()
        except DatabaseError as exc:
            print_error(f"Startup failed: {exc}")
            logger.error("Application startup aborted due to database error: %s", exc)
            return 1

    dispatcher = build_default_dispatcher()
    history_file = configure_readline(
        dispatcher.command_names(),
        settings.BASE_DIR / ".zssfalcon_history",
    )
    if not banner_shown:
        show_banner()

    if not args and settings.DEFAULT_CHAT_MODE:
        reason = chat_session_with_reason("continue")
        if reason == "exit":
            save_readline_history(history_file)
            logger.info("Zssfalcon CLI shutdown complete")
            return 0

    try:
        while True:
            try:
                raw_command = input("zssfalcon > ")
            except EOFError:
                print("\nInput stream closed. Shutting down Zssfalcon. Goodbye!")
                logger.info("Received EOF; shutting down")
                break
            except KeyboardInterrupt:
                print_warning("\nInterrupted. Shutting down Zssfalcon. Goodbye!")
                logger.info("Received keyboard interrupt; shutting down")
                break

            if not dispatcher.dispatch(raw_command):
                break
    except Exception as exc:
        print_error("Fatal application error. Check logs/zssfalcon.log for details.")
        logger.exception("Unhandled fatal error in CLI loop: %s", exc)
        return 1
    finally:
        save_readline_history(history_file)
        logger.info("Zssfalcon CLI shutdown complete")

    return 0


if __name__ == "__main__":
    if sys.stdout.isatty():
        _ = style("", BOLD, CYAN)
    sys.exit(main())
