from __future__ import annotations

from core.logger import get_logger
from core.ui import (
    BOLD,
    DIM,
    GRAY,
    GREEN,
    WHITE,
    print_error,
    print_section,
    print_success,
    print_warning,
    style,
)
from database.db import DatabaseError, add_user, get_users

logger = get_logger("commands.user")


def register_user() -> None:
    """Prompt for a user name, validate it, and persist it to SQLite."""
    try:
        name = input("Enter user name: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nUser registration cancelled.")
        logger.info("User registration cancelled by input interrupt")
        return

    if not name:
        print_warning("Name cannot be empty.")
        logger.warning("Rejected empty user name during registration")
        return

    try:
        add_user(name)
        print_success(f"User '{name}' registered successfully!")
    except ValueError as exc:
        print_warning(str(exc))
        logger.warning("Validation error during registration: %s", exc)
    except DatabaseError as exc:
        print_error(f"Error: Could not register user ({exc}).")
        logger.error("Database error during registration: %s", exc)


def display_users() -> None:
    """Fetch and print all registered users from SQLite."""
    try:
        users = get_users()
    except DatabaseError as exc:
        print_error(f"Error: Could not retrieve users ({exc}).")
        logger.error("Database error while listing users: %s", exc)
        return

    if not users:
        print_warning("No users registered yet.")
        return

    print_section("Registered Users")
    for user_id, name, created_at in users:
        id_col = style(f"ID: {user_id}", BOLD, GREEN)
        name_col = style(f"Name: {name}", BOLD, WHITE)
        created_col = style(f"Created: {created_at}", DIM, GRAY)
        print(f"{id_col} | {name_col} | {created_col}")
    print()
