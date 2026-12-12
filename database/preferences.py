from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict, Optional

from core.logger import get_logger
from database import db

logger = get_logger("database.preferences")

ALLOWED_PREFERENCE_KEYS = {"preferred_name", "response_style", "focus_area"}
DEFAULT_PREFERENCES: Dict[str, str] = {
    "preferred_name": "",
    "response_style": "concise and friendly",
    "focus_area": "general assistance, coding, and learning",
}


def set_preference(
    key: str,
    value: str,
    db_path: Optional[Path] = None,
) -> None:
    """Insert or update a local personalization preference."""
    cleaned_key = key.strip().lower()
    if cleaned_key not in ALLOWED_PREFERENCE_KEYS:
        raise ValueError(f"Unsupported preference key: {cleaned_key}")

    cleaned_value = " ".join(value.strip().split())
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            if not cleaned_value:
                connection.execute(
                    "DELETE FROM preferences WHERE key = ?",
                    (cleaned_key,),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO preferences (key, value, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (cleaned_key, cleaned_value),
                )
        logger.info("Updated personalization preference '%s'", cleaned_key)
    except sqlite3.Error as exc:
        logger.error("Failed to save preference '%s': %s", cleaned_key, exc)
        raise db.DatabaseError(f"Failed to save preference: {exc}") from exc


def get_preferences(db_path: Optional[Path] = None) -> Dict[str, str]:
    """Return merged local personalization preferences with defaults."""
    target = db_path if db_path is not None else db.DB_PATH
    merged = dict(DEFAULT_PREFERENCES)
    try:
        with db.managed_connection(target) as connection:
            rows = connection.execute(
                "SELECT key, value FROM preferences"
            ).fetchall()
    except sqlite3.Error as exc:
        logger.error("Failed to load preferences: %s", exc)
        raise db.DatabaseError(f"Failed to load preferences: {exc}") from exc

    for key, value in rows:
        if key in ALLOWED_PREFERENCE_KEYS and isinstance(value, str) and value.strip():
            merged[key] = value.strip()

    if not merged["preferred_name"]:
        try:
            users = db.get_users(target)
            if users:
                merged["preferred_name"] = users[-1][1]
        except db.DatabaseError:
            pass

    return merged


def reset_preferences(db_path: Optional[Path] = None) -> None:
    """Clear all stored personalization preferences back to defaults."""
    target = db_path if db_path is not None else db.DB_PATH
    try:
        with db.managed_connection(target) as connection:
            connection.execute("DELETE FROM preferences")
        logger.info("Reset personalization preferences to defaults")
    except sqlite3.Error as exc:
        logger.error("Failed to reset preferences: %s", exc)
        raise db.DatabaseError(f"Failed to reset preferences: {exc}") from exc
