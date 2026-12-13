from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _is_serverless_env() -> bool:
    """Return True when running inside Vercel Serverless or AWS Lambda."""
    return bool(
        os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    )


def _resolve_app_home() -> Path:
    """Resolve ZSSFALCON's home directory for .env, SQLite DB, and logs."""
    explicit_home = os.getenv("ZSSFALCON_HOME", "").strip()
    if explicit_home:
        return Path(explicit_home).expanduser()

    # Serverless deployments mount the source directory read-only; use /tmp for
    # ephemeral logs/state so imports never fail with EROFS.
    if _is_serverless_env():
        return Path("/tmp") / "zssfalcon"

    # Source checkout / editable install stores data inside the repository root.
    if (PACKAGE_ROOT / "database").is_dir() or (PACKAGE_ROOT / ".env").exists():
        return PACKAGE_ROOT

    return Path.home() / ".zssfalcon"


def _parse_positive_int(raw: str, default: int) -> int:
    try:
        parsed = int(raw.strip())
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def _parse_bool(raw: str, default: bool) -> bool:
    cleaned = raw.strip().lower()
    if not cleaned:
        return default
    if cleaned in {"1", "true", "yes", "on"}:
        return True
    if cleaned in {"0", "false", "no", "off"}:
        return False
    return default


BASE_DIR = _resolve_app_home()
_cwd_env = Path.cwd() / ".env"
_home_env = BASE_DIR / ".env"
if _is_serverless_env():
    ENV_FILE = _home_env
else:
    ENV_FILE = _home_env if _home_env.exists() or not _cwd_env.exists() else _cwd_env

# Load environment variables from .env if present; fall back to defaults otherwise.
ENV_LOADED = load_dotenv(dotenv_path=ENV_FILE)

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}
VALID_AI_PROVIDERS = {"openrouter", "ollama"}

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

# AI provider selection ('openrouter' primary; 'ollama' optional local)
_raw_provider = os.getenv("AI_PROVIDER", "openrouter").strip().lower()
AI_PROVIDER = _raw_provider if _raw_provider in VALID_AI_PROVIDERS else "openrouter"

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
OPENROUTER_TIMEOUT = _parse_positive_int(os.getenv("OPENROUTER_TIMEOUT", "30"), 30)
OPENROUTER_MAX_INPUT_CHARS = _parse_positive_int(
    os.getenv("OPENROUTER_MAX_INPUT_CHARS", "16000"),
    16000,
)
OPENROUTER_STREAM = _parse_bool(os.getenv("OPENROUTER_STREAM", "true"), True)

# Optional local Ollama inference settings
OLLAMA_BASE_URL = (
    os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip().rstrip("/")
    or "http://localhost:11434"
)
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
OLLAMA_TIMEOUT = _parse_positive_int(os.getenv("OLLAMA_TIMEOUT", "60"), 60)

# Conversation, memory, and tools settings
MAX_CONTEXT_TOKENS = _parse_positive_int(os.getenv("MAX_CONTEXT_TOKENS", "4000"), 4000)
MEMORY_ENABLED = _parse_bool(os.getenv("MEMORY_ENABLED", "true"), True)
DEFAULT_CHAT_MODE = _parse_bool(os.getenv("DEFAULT_CHAT_MODE", "false"), False)
TOOLS_ENABLED = _parse_bool(os.getenv("TOOLS_ENABLED", "true"), True)


@dataclass(frozen=True)
class AppConfig:
    """Typed snapshot of runtime configuration values."""

    app_name: str
    app_version: str
    app_author: str
    base_dir: Path
    env_file: Path
    db_path: Path
    log_dir: Path
    log_file: Path
    log_level: str
    ai_provider: str
    openrouter_api_key: str
    openrouter_model: str
    openrouter_base_url: str
    openrouter_timeout: int
    openrouter_max_input_chars: int
    openrouter_stream: bool
    ollama_base_url: str
    ollama_model: str
    ollama_timeout: int
    max_context_tokens: int
    memory_enabled: bool
    default_chat_mode: bool
    tools_enabled: bool


def get_config() -> AppConfig:
    """Return a fresh AppConfig snapshot reflecting current module settings."""
    return AppConfig(
        app_name=APP_NAME,
        app_version=APP_VERSION,
        app_author=APP_AUTHOR,
        base_dir=BASE_DIR,
        env_file=ENV_FILE,
        db_path=DB_PATH,
        log_dir=LOG_DIR,
        log_file=LOG_FILE,
        log_level=LOG_LEVEL,
        ai_provider=AI_PROVIDER,
        openrouter_api_key=OPENROUTER_API_KEY,
        openrouter_model=OPENROUTER_MODEL,
        openrouter_base_url=OPENROUTER_BASE_URL,
        openrouter_timeout=OPENROUTER_TIMEOUT,
        openrouter_max_input_chars=OPENROUTER_MAX_INPUT_CHARS,
        openrouter_stream=OPENROUTER_STREAM,
        ollama_base_url=OLLAMA_BASE_URL,
        ollama_model=OLLAMA_MODEL,
        ollama_timeout=OLLAMA_TIMEOUT,
        max_context_tokens=MAX_CONTEXT_TOKENS,
        memory_enabled=MEMORY_ENABLED,
        default_chat_mode=DEFAULT_CHAT_MODE,
        tools_enabled=TOOLS_ENABLED,
    )


def save_ai_settings(
    api_key: str,
    model: str = DEFAULT_OPENROUTER_MODEL,
    env_path: Optional[Path] = None,
) -> Path:
    """Persist OpenRouter settings to .env with 0600 permissions and update runtime state."""
    global OPENROUTER_API_KEY, OPENROUTER_MODEL, ENV_LOADED

    target = Path(env_path) if env_path is not None else ENV_FILE
    target.parent.mkdir(parents=True, exist_ok=True)

    existing_lines = (
        target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    )
    filtered = [
        line
        for line in existing_lines
        if not line.strip().startswith("OPENROUTER_API_KEY=")
        and not line.strip().startswith("OPENROUTER_MODEL=")
    ]
    if not filtered:
        filtered = [
            f"APP_NAME={APP_NAME}",
            f"APP_VERSION={APP_VERSION}",
            f"APP_AUTHOR={APP_AUTHOR}",
        ]

    cleaned_key = api_key.strip()
    cleaned_model = model.strip() or DEFAULT_OPENROUTER_MODEL
    filtered.append(f"OPENROUTER_API_KEY={cleaned_key}")
    filtered.append(f"OPENROUTER_MODEL={cleaned_model}")

    target.write_text("\n".join(filtered) + "\n", encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass

    os.environ["OPENROUTER_API_KEY"] = cleaned_key
    os.environ["OPENROUTER_MODEL"] = cleaned_model
    OPENROUTER_API_KEY = cleaned_key
    OPENROUTER_MODEL = cleaned_model
    ENV_LOADED = True
    return target
