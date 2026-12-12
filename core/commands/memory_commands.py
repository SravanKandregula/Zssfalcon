from __future__ import annotations

from typing import Optional

from core.logger import get_logger
from database.db import DatabaseError
from database.memory import add_memory, clear_memories, delete_memory, get_memories

logger = get_logger("commands.memory")


def _parse_positive_int(raw_value: str) -> Optional[int]:
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def remember_note(raw_content: str = "") -> None:
    """Explicitly save a user-controlled memory item in local SQLite storage."""
    content = raw_content.strip()
    if not content:
        try:
            content = input("Enter memory to save: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nMemory save cancelled.")
            logger.info("Memory creation cancelled by input interrupt")
            return

    if not content:
        print("Memory cannot be empty.")
        return

    try:
        memory_id = add_memory(content)
        print(f"Saved memory #{memory_id}.")
    except ValueError as exc:
        print(str(exc))
    except DatabaseError as exc:
        print(f"Error: Could not save memory ({exc}).")


def list_memories() -> None:
    """Display all saved user-controlled memories."""
    try:
        memories = get_memories()
    except DatabaseError as exc:
        print(f"Error: Could not load memories ({exc}).")
        return

    if not memories:
        print("No saved memories yet.")
        return

    print("\nSaved Memories:")
    print("-" * 60)
    for memory_id, content, created_at in memories:
        print(f"ID: {memory_id} | Created: {created_at} | {content}")
    print("\nTip: Use 'forget <id>' or 'forget all' to remove memories anytime.")


def forget_memory(raw_target: str = "") -> None:
    """Delete one saved memory by ID or clear all memories with confirmation."""
    target = raw_target.strip()
    if not target:
        print("Usage: forget <memory_id|all>")
        return

    if target.lower() == "all":
        try:
            confirm = input("Delete ALL saved memories? (yes/no): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
        if confirm != "yes":
            print("Deletion cancelled.")
            return
        try:
            removed = clear_memories()
            print(f"Deleted {removed} memory item(s).")
        except DatabaseError as exc:
            print(f"Error: Could not clear memories ({exc}).")
        return

    memory_id = _parse_positive_int(target)
    if memory_id is None:
        print("Invalid memory ID. Usage: forget <memory_id|all>")
        return

    try:
        if delete_memory(memory_id):
            print(f"Memory #{memory_id} deleted.")
        else:
            print(f"Memory #{memory_id} not found.")
    except DatabaseError as exc:
        print(f"Error: Could not delete memory #{memory_id} ({exc}).")
