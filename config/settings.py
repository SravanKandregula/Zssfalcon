from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _resolve_app_home() -> Path:
    """Resolve ZSSFALCON's home directory for .env, SQLite DB, and logs."""
    explicit_home = os.getenv("ZSSFALCON_HOME", "").strip()
    if explicit_home:
        return Path(explicit_home).expanduser()

    # Source checkout / editable install stores data inside the repository root.
    if (PACKAGE_ROOT / "database").is_dir() or (PACKAGE_ROOT / ".env").exists():
        return PACKAGE_ROOT

    return Path.home() / ".zssfalcon"


BASE_DIR = _resolve_app_home()
_cwd_env = Path.cwd() / ".env"
_home_env = BASE_DIR / ".env"
ENV_FILE = _home_env if _home_env.exists() or not _cwd_env.exists() else _cwd_env

# Load environment variables from .env if present; fall back to defaults otherwise.
ENV_LOADED = load_dotenv(dotenv_path=ENV_FILE)

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}

# Application settings
APP_NAME = os.getenv("APP_NAME", "Zssfalcon").strip() or "Zssfalcon"
APP_VERSION = os.getenv("APP_VERSION", "1.0.0").strip() or "1.0.0"
APP_AUTHOR = os.getenv("APP_AUTHOR", "Developer").strip() or "Developer"

_raw_log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
LOG_LEVEL = _raw_log_level if _raw_log_level in VALID_LOG_LEVELS else "INFO"
LOG_LEVEL_INVALID = _raw_log_level not in VALID_LOG_LEVELS and bool(_raw_log_level)

LOG_DIR = Path(os.getenv("LOG_DIR", str(BASE_DIR / "logs")))
LOG_FILE = LOG_DIR / "zssfalcon.log"
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "database" / "zssfalcon.db")))

# OpenRouter free-tier AI settings
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
DEFAULT_OPENROUTER_MODEL = "openrouter/free"
OPENROUTER_MODEL = (
    os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip()
    or DEFAULT_OPENROUTER_MODEL
)
OPENROUTER_BASE_URL = (
    os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1/chat/completions").strip()
    or "https://openrouter.ai/api/v1/chat/completions"
)

try:
    _parsed_timeout = int(os.getenv("OPENROUTER_TIMEOUT", "30").strip())
    OPENROUTER_TIMEOUT = _parsed_timeout if _parsed_timeout > 0 else 30
except ValueError:
    OPENROUTER_TIMEOUT = 30

try:
    _parsed_max_chars = int(os.getenv("OPENROUTER_MAX_INPUT_CHARS", "16000").strip())
    OPENROUTER_MAX_INPUT_CHARS = _parsed_max_chars if _parsed_max_chars > 0 else 16000
except ValueError:
    OPENROUTER_MAX_INPUT_CHARS = 16000

_raw_memory_enabled = os.getenv("MEMORY_ENABLED", "true").strip().lower()
MEMORY_ENABLED = _raw_memory_enabled not in {"0", "false", "no", "off"}
