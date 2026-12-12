from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from core.logger import get_logger
from database import db

logger = get_logger("database.memory")

MemoryRecord = Tuple[int, str, str]


@dataclass(frozen=True)
class MemoryEntry:
    """Structured representation of a persistent user memory."""

    memory_id: int
    content: str
    scope: str
    created_at: str
    last_used_at: Optional[str] = None


MAX_MEMORY_LENGTH = 500


def add_memory(
    content: str,
    db_path: Optional[Path] = None,
    scope: str = "global",
) -> int:
    """Save an explicit user-controlled persistent memory and return its ID."""
    cleaned = " ".join(content.strip().split()) if isinstance(content, str) else ""
    if not cleaned:
        raise ValueError("Memory content cannot be empty.")
    if len(cleaned) > MAX_MEMORY_LENGTH:
        raise ValueError(
            f"Memory is too long ({len(cleaned)} characters; max is {MAX_MEMORY_LENGTH})."
        )
    cleaned_scope = " ".join(scope.strip().lower().split()) or "global"

    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                "INSERT INTO memories (content, scope) VALUES (?, ?)",
                (cleaned, cleaned_scope),
            )
            memory_id = int(cursor.lastrowid)
        logger.info("Saved persistent memory (id=%s, scope=%s)", memory_id, cleaned_scope)
        return memory_id
    except sqlite3.Error as exc:
        logger.error("Failed to save persistent memory: %s", exc)
        raise db.DatabaseError(f"Failed to save memory: {exc}") from exc


def get_memories(
    limit: int = 50,
    db_path: Optional[Path] = None,
    scope: Optional[str] = None,
) -> List[MemoryRecord]:
    """Return saved persistent memories ordered by ascending ID."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            if scope is None:
                cursor = connection.execute(
                    """
                    SELECT id, content, created_at
                    FROM memories
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (limit,),
                )
            else:
                cursor = connection.execute(
                    """
                    SELECT id, content, created_at
                    FROM memories
                    WHERE scope = ?
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (scope.strip().lower(), limit),
                )
            return cursor.fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve memories: %s", exc)
        raise db.DatabaseError(f"Failed to retrieve memories: {exc}") from exc


def get_memory_entries(
    limit: int = 200,
    db_path: Optional[Path] = None,
    scope: Optional[str] = None,
) -> List[MemoryEntry]:
    """Return structured memory entries including scope and last_used_at."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            if scope is None:
                rows = connection.execute(
                    """
                    SELECT id, content, scope, created_at, last_used_at
                    FROM memories
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT id, content, scope, created_at, last_used_at
                    FROM memories
                    WHERE scope = ?
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (scope.strip().lower(), limit),
                ).fetchall()
        return [
            MemoryEntry(
                memory_id=int(row[0]),
                content=str(row[1]),
                scope=str(row[2] or "global"),
                created_at=str(row[3]),
                last_used_at=str(row[4]) if row[4] is not None else None,
            )
            for row in rows
        ]
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve memory entries: %s", exc)
        raise db.DatabaseError(f"Failed to retrieve memory entries: {exc}") from exc


def touch_memories(
    memory_ids: Sequence[int],
    db_path: Optional[Path] = None,
) -> None:
    """Update last_used_at timestamp for retrieved memories."""
    ids = [int(mid) for mid in memory_ids]
    if not ids:
        return
    target = db_path if db_path is not None else db.DB_PATH
    placeholders = ",".join("?" for _ in ids)
    try:
        with db.managed_connection(target) as connection:
            connection.execute(
                f"UPDATE memories SET last_used_at = CURRENT_TIMESTAMP WHERE id IN ({placeholders})",
                ids,
            )
    except sqlite3.Error as exc:
        logger.warning("Could not update memory timestamps: %s", exc)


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


def clear_memories(
    db_path: Optional[Path] = None,
    scope: Optional[str] = None,
) -> int:
    """Delete persistent memories (optionally scoped) and return count removed."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            if scope is None:
                cursor = connection.execute("DELETE FROM memories")
            else:
                cursor = connection.execute(
                    "DELETE FROM memories WHERE scope = ?",
                    (scope.strip().lower(),),
                )
            removed = int(cursor.rowcount)
        logger.info("Cleared %d persistent memory item(s)", removed)
        return removed
    except sqlite3.Error as exc:
        logger.error("Failed to clear persistent memories: %s", exc)
        raise db.DatabaseError(f"Failed to clear memories: {exc}") from exc
