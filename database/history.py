from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import List, Optional, Tuple

from core.ai.openrouter import ChatRole
from core.logger import get_logger
from database import db

logger = get_logger("database.history")

ConversationSummary = Tuple[int, str, str, int]
MessageRecord = Tuple[int, ChatRole, str, Optional[str], str]

MAX_TITLE_LENGTH = 60


def _build_title(raw_title: str) -> str:
    single_line = " ".join(raw_title.strip().split())
    if not single_line:
        return "Untitled conversation"
    if len(single_line) <= MAX_TITLE_LENGTH:
        return single_line
    return single_line[: MAX_TITLE_LENGTH - 3].rstrip() + "..."


def create_conversation(
    title: str,
    db_path: Optional[Path] = None,
    provider: str = "openrouter",
) -> int:
    """Create a local conversation record and return its new ID."""
    cleaned_title = _build_title(title)
    cleaned_provider = provider.strip().lower() or "openrouter"
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                "INSERT INTO conversations (title, provider) VALUES (?, ?)",
                (cleaned_title, cleaned_provider),
            )
            conversation_id = int(cursor.lastrowid)
        logger.info("Created conversation (id=%s)", conversation_id)
        return conversation_id
    except sqlite3.Error as exc:
        logger.error("Failed to create conversation: %s", exc)
        raise db.DatabaseError(f"Failed to create conversation: {exc}") from exc


def add_message(
    conversation_id: int,
    role: ChatRole,
    content: str,
    model: Optional[str] = None,
    db_path: Optional[Path] = None,
    token_estimate: Optional[int] = None,
) -> int:
    """Persist a single user or assistant message in a local conversation."""
    cleaned_content = content.strip()
    if not cleaned_content:
        raise ValueError("Message content cannot be empty.")

    tokens = (
        max(1, (len(cleaned_content) + 3) // 4)
        if token_estimate is None
        else max(0, int(token_estimate))
    )
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                """
                INSERT INTO messages (conversation_id, role, content, model, token_estimate)
                VALUES (?, ?, ?, ?, ?)
                """,
                (conversation_id, role, cleaned_content, model, tokens),
            )
            message_id = int(cursor.lastrowid)
        logger.debug("Saved %s message (conversation_id=%s)", role, conversation_id)
        return message_id
    except sqlite3.Error as exc:
        logger.error("Failed to save message: %s", exc)
        raise db.DatabaseError(f"Failed to save message: {exc}") from exc


def get_conversations(
    limit: int = 20,
    db_path: Optional[Path] = None,
) -> List[ConversationSummary]:
    """Return recent conversations with message counts, newest first."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                """
                SELECT
                    c.id,
                    c.title,
                    c.created_at,
                    COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id, c.title, c.created_at
                ORDER BY c.id DESC
                LIMIT ?
                """,
                (limit,),
            )
            return cursor.fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve conversations: %s", exc)
        raise db.DatabaseError(f"Failed to retrieve conversations: {exc}") from exc


def conversation_exists(
    conversation_id: int,
    db_path: Optional[Path] = None,
) -> bool:
    """Return True if a conversation with the given ID exists."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            row = connection.execute(
                "SELECT 1 FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
        return row is not None
    except sqlite3.Error as exc:
        logger.error("Failed to check conversation existence: %s", exc)
        raise db.DatabaseError(f"Failed to look up conversation: {exc}") from exc


def get_conversation_messages(
    conversation_id: int,
    db_path: Optional[Path] = None,
) -> List[MessageRecord]:
    """Return all messages for a conversation ordered chronologically."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                """
                SELECT id, role, content, model, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (conversation_id,),
            )
            return cursor.fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve conversation messages: %s", exc)
        raise db.DatabaseError(f"Failed to retrieve conversation messages: {exc}") from exc


def delete_conversation(
    conversation_id: int,
    db_path: Optional[Path] = None,
) -> bool:
    """Delete a conversation and its messages; return True if a row was removed."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,),
            )
            deleted = cursor.rowcount > 0
        if deleted:
            logger.info("Deleted conversation (id=%s)", conversation_id)
        return deleted
    except sqlite3.Error as exc:
        logger.error("Failed to delete conversation: %s", exc)
        raise db.DatabaseError(f"Failed to delete conversation: {exc}") from exc


def clear_all_conversations(db_path: Optional[Path] = None) -> int:
    """Delete all saved conversations and return the number of conversations removed."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            cursor = connection.execute("DELETE FROM conversations")
            deleted_count = int(cursor.rowcount)
        logger.info("Cleared %d local conversation(s)", deleted_count)
        return deleted_count
    except sqlite3.Error as exc:
        logger.error("Failed to clear conversations: %s", exc)
        raise db.DatabaseError(f"Failed to clear conversations: {exc}") from exc
