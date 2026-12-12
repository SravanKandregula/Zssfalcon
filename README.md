# Zssfalcon

**Your Intelligence. Your Terminal.**

Zssfalcon is a free, private, lightweight personal AI assistant and modular Command-Line Interface (CLI) built in Python with environment-based configuration, SQLite persistence, user-controlled memory, centralized file logging, structured error handling, and a strict free-model OpenRouter AI client.

## Purpose

Zssfalcon separates CLI routing, AI client integration, configuration, logging, and SQLite persistence into clean modules while keeping runtime dependencies minimal (`python-dotenv` only; AI requests use Python's standard library).

## Folder Structure

```text
zssfalcon/
├── main.py                       # Application entry point and interactive CLI loop
├── pyproject.toml                # PEP 621 package metadata & zssfalcon script entry point
├── setup.cfg                     # Setuptools metadata (compatibility with older pip)
├── setup.py                      # Minimal setuptools shim
├── requirements.txt              # Pinned runtime dependencies
├── .env.example                  # Sample environment configuration
├── .gitignore                    # Git exclusion rules (.env, .venv, logs, build artifacts)
├── config/
│   ├── __init__.py
│   └── settings.py               # Portable home/env resolution, OpenRouter, & memory settings
├── core/
│   ├── __init__.py
│   ├── dispatcher.py             # Type-safe argument-aware command registry & router
│   ├── logger.py                 # File logging setup (logs/zssfalcon.log)
│   ├── ai/
│   │   ├── __init__.py
│   │   └── openrouter.py         # Zero-dependency OpenRouter free-only AI client
│   └── commands/
│       ├── __init__.py
│       ├── ai_commands.py        # ask, chat, history, resume, delete-history, ai-status
│       ├── file_commands.py      # ask-file (explicit local text file Q&A)
│       ├── memory_commands.py    # remember, memories, forget
│       ├── system_commands.py    # about, hello, help, clear
│       └── user_commands.py      # add-user, list-users
├── database/
│   ├── __init__.py
│   ├── db.py                     # SQLite connection management, schema, & user CRUD
│   ├── history.py                # Local SQLite conversation & message persistence
│   ├── memory.py                 # Local SQLite user-controlled persistent memory
│   └── zssfalcon.db              # Local SQLite database (auto-initialized)
├── logs/
│   └── zssfalcon.log             # Application log file (created at runtime)
└── tests/
    ├── __init__.py
    ├── test_ai.py
    ├── test_commands.py
    ├── test_database.py
    ├── test_dispatcher.py
    ├── test_file_commands.py
    ├── test_history.py
    ├── test_integration.py
    ├── test_memory.py
    └── test_settings.py
```

## Setup & Installation

### 1. Create and activate a virtual environment

```bash
cd ~/zssfalcon
python3 -m venv .venv
source .venv/bin/activate
```

*(If creating the virtual environment offline while reusing system packages, use `python3 -m venv --system-site-packages .venv`.)*

### 2. Install Zssfalcon locally

```bash
python -m pip install --no-build-isolation --no-deps -e .
```

Or install runtime dependencies directly:

```bash
python -m pip install -r requirements.txt
```

Once installed, you can launch Zssfalcon directly with:

```bash
zssfalcon
```

Or run from source without installing:

```bash
.venv/bin/python main.py
```

### 3. Configure environment variables

Copy `.env.example` to `.env` if `.env` does not already exist:

```bash
cp .env.example .env
chmod 600 .env
```

Supported environment variables:

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `Zssfalcon` | Application name displayed in `about` and `hello` |
| `APP_VERSION` | `1.0.0` | Application version displayed in `about` |
| `APP_AUTHOR` | `Developer` | Author displayed in `about` |
| `OPENROUTER_API_KEY` | *(empty)* | Free OpenRouter API key (stored locally, never logged) |
| `OPENROUTER_MODEL` | `openrouter/free` | Must be `openrouter/free` or end with `:free` |
| `OPENROUTER_TIMEOUT` | `30` | HTTP request timeout in seconds |
| `OPENROUTER_MAX_INPUT_CHARS` | `16000` | Local prompt/context character limit before raising a limit-exceeded error |
| `MEMORY_ENABLED` | `true` | Enable/disable including user-saved memories in AI prompts |
| `ZSSFALCON_HOME` | *(repo root or `~/.zssfalcon`)* | Override base directory for `.env`, `database/`, and `logs/` |
| `LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `LOG_DIR` | `<home>/logs` | Directory where `zssfalcon.log` is written |
| `DB_PATH` | `<home>/database/zssfalcon.db` | Path to the SQLite database file |

Never commit `.env` to version control.

## Available Commands

| Command | Description |
|---|---|
| `about` | Show application name, version, and author |
| `hello` | Display a greeting |
| `help` | List all available commands |
| `ask <prompt>` | Ask the free AI assistant a single question (saved locally) |
| `ask-file <path>` | Explicitly read a local UTF-8 text file and ask the AI about it |
| `chat` | Start a persistent multi-turn AI chat session (`/clear`, `/help`, `exit`/`back`) |
| `history [id]` | List saved local conversations or inspect a conversation transcript |
| `resume <id>` | Reload a saved conversation and continue it in AI chat mode |
| `delete-history <id\|all>` | Delete one saved conversation or clear all history (with confirmation) |
| `remember <note>` | Explicitly save a persistent memory note locally |
| `memories` | List all saved persistent memories |
| `forget <id\|all>` | Delete one saved memory or clear all memories (with confirmation) |
| `ai-status` | Show configured model, free-policy check, memory state, and masked key status |
| `add-user` | Prompt for a user name and save it to SQLite |
| `list-users` | Display all registered users ordered by ID |
| `clear` | Clear the terminal screen |
| `exit` | Shut down Zssfalcon gracefully |

## Strict Free-Usage, Privacy & Limit Policy

- **Free-only guardrail:** `OpenRouterClient` validates `OPENROUTER_MODEL` locally before sending any HTTP request. Only `openrouter/free` or model IDs ending in `:free` are permitted; any other model is blocked locally with `PaidModelBlockedError`.
- **Safe failure & limit handling:** Missing API keys, oversized tasks (`OPENROUTER_MAX_INPUT_CHARS`, HTTP `413` / context-length errors), request timeouts, output truncation (`finish_reason == "length"`), and exhausted free credits/rate limits (`HTTP 402` / `429` / credit errors) fail safely with clear `Limit exceeded:` messages.
- **Privacy & user-controlled memory:** `OPENROUTER_API_KEY` and user prompts are never written to `logs/zssfalcon.log` or echoed in terminal output. Persistent memories are stored locally in SQLite only when explicitly added via `remember`, and can be inspected, disabled (`MEMORY_ENABLED=false`), or deleted anytime via `memories` / `forget`. Local files are only read when you explicitly invoke `ask-file <path>`, and sensitive files (`.env`, `.pem`, `.key`, `.db`, SSH keys) are blocked automatically.

## Database Architecture

- **Engine:** Python built-in `sqlite3` (`database/db.py`, `database/history.py`, `database/memory.py`).
- **Tables:**
  - `users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
  - `conversations(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
  - `messages(id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, model TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)` (cascades on conversation delete)
  - `memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)`
- **Queries:** All SQL queries use parameterized placeholders (`?`) with `PRAGMA foreign_keys = ON`.
- **Validation & Duplicate Policy:** Empty or whitespace-only user names and memories are rejected. Duplicate user names are permitted unless a future requirement adds a uniqueness constraint.

## Automated Testing

All tests use temporary directories (`tempfile.TemporaryDirectory`) for SQLite databases and log files, and mock OpenRouter HTTP calls so no real network calls or database mutations occur.

Run the full suite with `unittest`:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Or with `pytest` (if installed in your environment):

```bash
pytest -v
```

## Status

All planned phases (Phases 1–11, Milestones 12.1–12.4, Phase 13 integration/acceptance testing, and Phase 14 release preparation) are implemented and verified.
