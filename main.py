from __future__ import annotations

import sys

from config.settings import ENV_LOADED, LOG_LEVEL_INVALID
from core.dispatcher import build_default_dispatcher
from core.logger import get_logger
from database.db import DatabaseError, initialize_database

logger = get_logger("main")


def show_banner() -> None:
    """Print the CLI startup banner."""
    print(
        """
=================================
          ZSSFALCON
      Command Line Interface
=================================
Type 'help' to see available commands.
"""
    )


def main() -> int:
    """Run the Zssfalcon interactive CLI application."""
    logger.info("Starting Zssfalcon CLI")

    if not ENV_LOADED:
        logger.warning(".env file not found; using default configuration values")
    if LOG_LEVEL_INVALID:
        logger.warning("Invalid LOG_LEVEL configured; falling back to INFO")

    try:
        initialize_database()
    except DatabaseError as exc:
        print(f"Startup failed: {exc}")
        logger.error("Application startup aborted due to database error: %s", exc)
        return 1

    dispatcher = build_default_dispatcher()
    show_banner()

    try:
        while True:
            try:
                raw_command = input("zssfalcon > ")
            except EOFError:
                print("\nInput stream closed. Shutting down Zssfalcon. Goodbye!")
                logger.info("Received EOF; shutting down")
                break
            except KeyboardInterrupt:
                print("\nInterrupted. Shutting down Zssfalcon. Goodbye!")
                logger.info("Received keyboard interrupt; shutting down")
                break

            if not dispatcher.dispatch(raw_command):
                break
    except Exception as exc:
        print("Fatal application error. Check logs/zssfalcon.log for details.")
        logger.exception("Unhandled fatal error in CLI loop: %s", exc)
        return 1
    finally:
        logger.info("Zssfalcon CLI shutdown complete")

    return 0


if __name__ == "__main__":
    sys.exit(main())
