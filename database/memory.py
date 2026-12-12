from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional, Tuple

from core.logger import get_logger
from database import db

logger = get_logger("database.memory")

MemoryRecord = Tuple[int, str, str]

MAX_MEMORY_LENGTH = 500


def add_memory(content: str, db_path: Optional[Path] = None) -> int:
    """Save an explicit user-controlled persistent memory and return its ID."""
    cleaned = " ".join(content.strip().split()) if isinstance(content, str) else ""
    if not cleaned:
        raise ValueError("Memory content cannot be empty.")
    if len(cleaned) > MAX_MEMORY_LENGTH:
        raise ValueError(
            f"Memory is too long ({len(cleaned)} characters; max is {MAX_MEMORY_LENGTH})."
        )

    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                "INSERT INTO memories (content) VALUES (?)",
                (cleaned,),
            )
            memory_id = int(cursor.lastrowid)
        logger.info("Saved persistent memory (id=%s)", memory_id)
        return memory_id
    except sqlite3.Error as exc:
        logger.error("Failed to save persistent memory: %s", exc)
        raise db.DatabaseError(f"Failed to save memory: {exc}") from exc


def get_memories(
    limit: int = 50,
    db_path: Optional[Path] = None,
) -> List[MemoryRecord]:
    """Return saved persistent memories ordered by ascending ID."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                """
                SELECT id, content, created_at
                FROM memories
                ORDER BY id ASC
                LIMIT ?
                """,
                (limit,),
            )
            return cursor.fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve memories: %s", exc)
        raise db.DatabaseError(f"Failed to retrieve memories: {exc}") from exc


def delete_memory(
    memory_id: int,
    db_path: Optional[Path] = None,
) -> bool:
    """Delete a specific persistent memory by ID; return True if removed."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE id = ?",
                (memory_id,),
            )
            deleted = cursor.rowcount > 0
        if deleted:
            logger.info("Deleted persistent memory (id=%s)", memory_id)
        return deleted
    except sqlite3.Error as exc:
        logger.error("Failed to delete persistent memory: %s", exc)
        raise db.DatabaseError(f"Failed to delete memory: {exc}") from exc


def clear_memories(db_path: Optional[Path] = None) -> int:
    """Delete all persistent memories and return the count removed."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute("DELETE FROM memories")
            removed = int(cursor.rowcount)
        logger.info("Cleared %d persistent memory item(s)", removed)
        return removed
    except sqlite3.Error as exc:
        logger.error("Failed to clear persistent memories: %s", exc)
        raise db.DatabaseError(f"Failed to clear memories: {exc}") from exc
