from __future__ import annotations

from contextlib import contextmanager
import shutil
import sqlite3
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

from config.settings import DB_PATH as DEFAULT_DB_PATH
from core.logger import get_logger

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = DEFAULT_DB_PATH
SCHEMA_VERSION = 2

UserRecord = Tuple[int, str, str]

logger = get_logger("database")


class DatabaseError(Exception):
    """Raised when a SQLite connection or query operation fails."""


def _resolve_db_path(db_path: Optional[Path] = None) -> Path:
    return Path(db_path) if db_path is not None else DB_PATH


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Open and return a SQLite connection with foreign keys enabled."""
    target = _resolve_db_path(db_path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(target)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection
    except (sqlite3.Error, OSError) as exc:
        logger.error("Failed to connect to SQLite database at %s: %s", target, exc)
        raise DatabaseError(f"Unable to connect to database: {exc}") from exc


@contextmanager
def managed_connection(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    """Yield a transactional SQLite connection and always close it afterward."""
    connection = get_connection(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _column_exists(connection: sqlite3.Connection, table: str, column: str) -> bool:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def _get_schema_version(connection: sqlite3.Connection) -> int:
    row = connection.execute("PRAGMA user_version").fetchone()
    return int(row[0]) if row else 0


def _ensure_baseline_tables(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            model TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id)
                REFERENCES conversations(id)
                ON DELETE CASCADE
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS preferences (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )


def _migrate_v1_to_v2(connection: sqlite3.Connection) -> None:
    """Apply non-destructive additive columns for memory scope, tokens, and provider."""
    if not _column_exists(connection, "memories", "scope"):
        connection.execute(
            "ALTER TABLE memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'global'"
        )
    if not _column_exists(connection, "memories", "last_used_at"):
        connection.execute("ALTER TABLE memories ADD COLUMN last_used_at TIMESTAMP")
    if not _column_exists(connection, "messages", "token_estimate"):
        connection.execute(
            "ALTER TABLE messages ADD COLUMN token_estimate INTEGER DEFAULT 0"
        )
    if not _column_exists(connection, "conversations", "provider"):
        connection.execute(
            "ALTER TABLE conversations ADD COLUMN provider TEXT DEFAULT 'openrouter'"
        )


def _backup_before_migration(target: Path) -> None:
    if not target.exists() or target.stat().st_size == 0:
        return
    backup_path = target.with_suffix(".db.bak")
    try:
        shutil.copy2(target, backup_path)
        logger.info("Created pre-migration backup (%s)", backup_path.name)
    except OSError as exc:
        logger.warning("Could not create pre-migration backup: %s", exc)


def get_schema_version(db_path: Optional[Path] = None) -> int:
    """Return the current SQLite PRAGMA user_version."""
    target = _resolve_db_path(db_path)
    try:
        with managed_connection(target) as connection:
            return _get_schema_version(connection)
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to read schema version: {exc}") from exc


def initialize_database(db_path: Optional[Path] = None) -> None:
    """Ensure required SQLite tables and additive migrations are applied safely."""
    target = _resolve_db_path(db_path)
    existed_non_empty = target.exists() and target.stat().st_size > 0
    try:
        with managed_connection(target) as connection:
            current_version = _get_schema_version(connection)
            if existed_non_empty and current_version < SCHEMA_VERSION:
                _backup_before_migration(target)

            _ensure_baseline_tables(connection)
            if current_version < 1:
                connection.execute("PRAGMA user_version = 1")
                current_version = 1
            if current_version < 2:
                _migrate_v1_to_v2(connection)
                connection.execute("PRAGMA user_version = 2")
        logger.info("Database initialized successfully (%s, v%d)", target.name, SCHEMA_VERSION)
    except sqlite3.Error as exc:
        logger.error("Failed to initialize database schema: %s", exc)
        raise DatabaseError(f"Database initialization failed: {exc}") from exc


def add_user(name: str, db_path: Optional[Path] = None) -> int:
    """Insert a non-empty user name into the users table and return its new ID."""
    cleaned_name = name.strip() if isinstance(name, str) else ""
    if not cleaned_name:
        raise ValueError("User name cannot be empty.")

    target = _resolve_db_path(db_path)
    try:
        with managed_connection(target) as connection:
            cursor = connection.execute(
                "INSERT INTO users (name) VALUES (?)",
                (cleaned_name,),
            )
            user_id = cursor.lastrowid
        logger.info("Registered user (id=%s)", user_id)
        return int(user_id)
    except sqlite3.Error as exc:
        logger.error("Failed to register user: %s", exc)
        raise DatabaseError(f"Failed to register user: {exc}") from exc


def get_users(db_path: Optional[Path] = None) -> List[UserRecord]:
    """Return all registered users ordered by ascending ID."""
    target = _resolve_db_path(db_path)
    try:
        with managed_connection(target) as connection:
            cursor = connection.execute(
                "SELECT id, name, created_at FROM users ORDER BY id"
            )
            rows = cursor.fetchall()
        logger.debug("Retrieved %d user record(s)", len(rows))
        return rows
    except sqlite3.Error as exc:
        logger.error("Failed to retrieve users: %s", exc)
        raise DatabaseError(f"Failed to retrieve users: {exc}") from exc
