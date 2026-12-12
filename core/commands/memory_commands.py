from __future__ import annotations

from typing import Optional

from core.logger import get_logger
from core.services.memory_service import MemoryService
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
from database.db import DatabaseError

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
        print_warning("Memory cannot be empty.")
        return

    service = MemoryService()
    try:
        memory_id = service.remember(content)
        print_success(f"Saved memory #{memory_id}.")
    except ValueError as exc:
        print_warning(str(exc))
    except DatabaseError as exc:
        print_error(f"Error: Could not save memory ({exc}).")


def list_memories() -> None:
    """Display all saved user-controlled memories."""
    service = MemoryService()
    try:
        memories = service.list_all()
    except DatabaseError as exc:
        print_error(f"Error: Could not load memories ({exc}).")
        return

    if not memories:
        print_warning("No saved memories yet.")
        return

    print_section(
        "Saved Memories",
        "Use 'forget <id>' or 'forget all' to remove memories anytime.",
    )
    for memory_id, content, created_at in memories:
        id_col = style(f"ID: {memory_id}", BOLD, GREEN)
        meta = style(f"Created: {created_at}", DIM, GRAY)
        print(f"{id_col} | {meta} | {style(content, WHITE)}")
    print()


def forget_memory(raw_target: str = "") -> None:
    """Delete one saved memory by ID or clear all memories with confirmation."""
    target = raw_target.strip()
    if not target:
        try:
            target = input("Enter memory ID to delete (or 'all'): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
    if not target:
        print("Usage: forget <memory_id|all>")
        return

    service = MemoryService()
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
            removed = service.clear()
            print_success(f"Deleted {removed} memory item(s).")
        except DatabaseError as exc:
            print_error(f"Error: Could not clear memories ({exc}).")
        return

    memory_id = _parse_positive_int(target)
    if memory_id is None:
        print_warning("Invalid memory ID. Usage: forget <memory_id|all>")
        return

    try:
        if service.forget(memory_id):
            print_success(f"Memory #{memory_id} deleted.")
        else:
            print_warning(f"Memory #{memory_id} not found.")
    except DatabaseError as exc:
        print_error(f"Error: Could not delete memory #{memory_id} ({exc}).")
