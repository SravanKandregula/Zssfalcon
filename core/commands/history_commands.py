from __future__ import annotations

from typing import Optional

from core.logger import get_logger
from core.ui import (
    BRIGHT_CYAN,
    BOLD,
    DIM,
    GRAY,
    GREEN,
    WHITE,
    YELLOW,
    print_error,
    print_section,
    print_success,
    print_warning,
    style,
)
from database.db import DatabaseError
from database.history import (
    clear_all_conversations,
    conversation_exists,
    delete_conversation,
    get_conversation_messages,
    get_conversations,
)

logger = get_logger("commands.history")


def parse_positive_int(raw_value: str) -> Optional[int]:
    """Parse a positive integer string, returning None if invalid or <= 0."""
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def show_history(raw_id: str = "") -> None:
    """List saved local conversations or inspect a specific conversation by ID."""
    target = raw_id.strip()
    if not target:
        try:
            conversations = get_conversations()
        except DatabaseError as exc:
            print_error(f"Error: Could not load conversation history ({exc}).")
            return

        if not conversations:
            print_warning("No saved conversations yet.")
            return

        print_section(
            "Saved Conversations:",
            "Use 'history <id>' to read or 'resume <id>' to continue.",
        )
        for conv_id, title, created_at, msg_count in conversations:
            id_col = style(f"ID: {conv_id}", BOLD, GREEN)
            meta = style(f"Messages: {msg_count} | Created: {created_at}", DIM, GRAY)
            print(f"{id_col} | {meta} | {style(title, WHITE)}")
        print()
        return

    conv_id = parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: history [conversation_id]")
        return

    try:
        if not conversation_exists(conv_id):
            print_warning(f"Conversation #{conv_id} not found.")
            return
        rows = get_conversation_messages(conv_id)
    except DatabaseError as exc:
        print_error(f"Error: Could not load conversation #{conv_id} ({exc}).")
        return

    if not rows:
        print_warning(f"Conversation #{conv_id} has no messages.")
        return

    print_section(f"Conversation #{conv_id}")
    for _msg_id, role, content, model, created_at in rows:
        speaker_label = "YOU" if role == "user" else f"ZSSFALCON ({model or 'free'})"
        speaker_color = YELLOW if role == "user" else BRIGHT_CYAN
        print(
            f"{style(f'[{created_at}]', DIM, GRAY)} "
            f"{style(speaker_label + ':', BOLD, speaker_color)}\n{content}\n"
        )


def delete_history(raw_target: str = "") -> None:
    """Delete a specific local conversation by ID or all conversations with confirmation."""
    target = raw_target.strip()
    if not target:
        try:
            target = input("Enter conversation ID to delete (or 'all'): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
    if not target:
        print("Usage: delete-history <conversation_id|all>")
        return

    if target.lower() == "all":
        try:
            confirm = input("Delete ALL saved conversations? (yes/no): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
        if confirm != "yes":
            print("Deletion cancelled.")
            return
        try:
            removed = clear_all_conversations()
            print_success(f"Deleted {removed} conversation(s).")
        except DatabaseError as exc:
            print_error(f"Error: Could not clear conversation history ({exc}).")
        return

    conv_id = parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: delete-history <conversation_id|all>")
        return

    try:
        if delete_conversation(conv_id):
            print_success(f"Conversation #{conv_id} deleted.")
        else:
            print_warning(f"Conversation #{conv_id} not found.")
    except DatabaseError as exc:
        print_error(f"Error: Could not delete conversation #{conv_id} ({exc}).")
