from __future__ import annotations

import sys
from typing import Optional, Sequence

from config import settings
from core.commands.ai_commands import chat_session_with_reason
from core.dispatcher import build_default_dispatcher
from core.logger import get_logger
from core.ui import (
    configure_readline,
    print_error,
    print_warning,
    render_banner,
    save_readline_history,
    style,
    CYAN,
    BOLD,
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


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the Zssfalcon interactive CLI application."""
    args = list(sys.argv[1:] if argv is None else argv)
    logger.info("Starting Zssfalcon CLI")

    if not settings.ENV_LOADED:
        logger.warning(".env file not found; using default configuration values")
    if settings.LOG_LEVEL_INVALID:
        logger.warning("Invalid LOG_LEVEL configured; falling back to INFO")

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
    show_banner()

    start_in_chat = "--chat" in args or (
        settings.DEFAULT_CHAT_MODE and "--cli" not in args
    )
    if start_in_chat:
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
        # Ensure clean newline styling check on startup if needed
        _ = style("", BOLD, CYAN)
    sys.exit(main())
