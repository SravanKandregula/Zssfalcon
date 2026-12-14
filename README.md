# Zssfalcon

<p align="center">
  <img src="assets/zssfalcon-logo.png" alt="ZSSFALCON Logo" width="180" />
</p>

**Your Intelligence. Your Terminal.**

Zssfalcon is a free, private, lightweight personal AI assistant and modular Command-Line Interface (CLI) built in Python with environment-based configuration, SQLite persistence, user-controlled memory, explicit local file Q&A, centralized file logging, and a strict free-model OpenRouter AI client.

## Purpose

Zssfalcon separates CLI routing, AI client integration, configuration, logging, and SQLite persistence into clean modules while keeping runtime dependencies minimal (`python-dotenv` only; AI requests use Python's standard library).

---

## Install on Any Device (1 Command Default)

**Prerequisites:** Python `3.9+` (no `git` required — installs automatically with global `zssfalcon` `PATH` setup).

### Windows — Command Prompt (`cmd.exe`)

```bat
curl -fsSL https://raw.githubusercontent.com/SravanKandregula/Zssfalcon/main/install.bat -o "%TEMP%\zssfalcon-install.bat" && "%TEMP%\zssfalcon-install.bat"
```

After setup finishes, **close and reopen Command Prompt**, then run:

```bat
zssfalcon setup
zssfalcon
```

### Windows — PowerShell

```powershell
irm https://raw.githubusercontent.com/SravanKandregula/Zssfalcon/main/install.ps1 | iex
```

### macOS / Linux (`zsh` / `bash`)

```bash
curl -fsSL https://raw.githubusercontent.com/SravanKandregula/Zssfalcon/main/install.sh | bash
```

Then run `zssfalcon setup` and `zssfalcon` from any terminal window.

---

## Manual Virtual Environment Install (Optional)

### Option A — macOS / Linux (`pip`, no `git` required)

```bash
python3 -m venv ~/.zssfalcon-venv
source ~/.zssfalcon-venv/bin/activate
pip install https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip
```

Launch from anywhere while the environment is active (or link `~/.local/bin/zssfalcon` to `~/.zssfalcon-venv/bin/zssfalcon`):

```bash
zssfalcon
```

### Option B — Windows Command Prompt (`cmd.exe`, no `git` required)

```bat
python -m venv "%USERPROFILE%\.zssfalcon-venv"
"%USERPROFILE%\.zssfalcon-venv\Scripts\activate.bat"
pip install https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip
zssfalcon
```

### Option C — Windows PowerShell (no `git` required)

```powershell
python -m venv "$HOME\.zssfalcon-venv"
& "$HOME\.zssfalcon-venv\Scripts\Activate.ps1"
pip install https://github.com/SravanKandregula/Zssfalcon/archive/refs/heads/main.zip
zssfalcon
```

### Option D — Global Install with `pipx` (requires `git`)

```bash
pipx install git+https://github.com/SravanKandregula/Zssfalcon.git
zssfalcon
```

### Option E — macOS Convenient PATH Setup (From Local Repo `.venv`)

If `~/.local/bin` is on your `PATH`, link the local `.venv` script once so `zssfalcon` works from any terminal directory:

```bash
mkdir -p ~/.local/bin
ln -sf ~/zssfalcon/.venv/bin/zssfalcon ~/.local/bin/zssfalcon
```

If `~/.local/bin` is not in your `PATH`, add this line to `~/.zshrc` and run `source ~/.zshrc`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### Launching Directly from Any Terminal

```bash
zssfalcon                   # Interactive ZSSFALCON terminal UI
zssfalcon chat              # Start continuous personal AI chat
zssfalcon ask "question"    # Ask a single AI question and exit
zssfalcon setup             # Configure free OpenRouter API key and model
zssfalcon --help            # Show CLI usage and options
zssfalcon --version         # Show version information
```

### Upgrade or Uninstall (Preserves User Data & Config)

User `.env`, SQLite database (`zssfalcon.db`), memories, and conversation history live in `~/.zssfalcon/` (or `$ZSSFALCON_HOME`) outside `site-packages`, so upgrades never overwrite your data or configuration:

```bash
# Upgrade with pipx
pipx upgrade zssfalcon

# Or upgrade with pip
pip install --upgrade --force-reinstall git+https://github.com/SravanKandregula/Zssfalcon.git

# Uninstall
pipx uninstall zssfalcon    # or: pip uninstall zssfalcon
```

When installed as a package outside the source repo, Zssfalcon automatically stores your private config, database, and logs in `~/.zssfalcon/` (`.env`, `database/zssfalcon.db`, `logs/zssfalcon.log`), or in `$ZSSFALCON_HOME` if set.

---

## First-Time User Process

1. **Get a free OpenRouter API key** at https://openrouter.ai/.
2. **Start Zssfalcon:**
   ```bash
   zssfalcon
   ```
3. **Run interactive setup inside Zssfalcon** (no manual file editing required):
   ```text
   zssfalcon > setup
   ```
   - Paste your OpenRouter API key (input is hidden).
   - Keep the default free router `openrouter/free` (or enter another `:free` model).
   - Zssfalcon saves it to `.env` with `0600` owner-only permissions.
4. **Verify status:**
   ```text
   zssfalcon > ai-status
   ```
5. **Start using your assistant:**
   - **Continuous Personal Chat Mode:** Run `chat` (or `chat continue` to pick up your last thread, or launch directly with `zssfalcon --chat`). Inside chat, use `/remember`, `/memories`, `/forget`, `/file <path>`, `/history`, `/resume <id>`, `/personalize`, `/status`, `/clear`, `/help`, or `exit`.
   - **Personalize your assistant:** Run `personalize` to set your preferred name, response style (e.g., `concise`, `teacher`, `developer`), and focus area.
   - **Ask directly at `zssfalcon > `:** Type any question naturally (`How do Python decorators work?`), `ask <question>`, or `ask-file <path>`.
   - **Browse commands with arrows:** `menu` (`←`/`→` sections, `↑`/`↓` items, `1-9` quick run, `Enter` run).

---

## Developer Setup (From Source)

```bash
git clone https://github.com/SravanKandregula/Zssfalcon.git
cd Zssfalcon
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Copy `.env.example` to `.env` (or run `setup` inside the CLI):

```bash
cp .env.example .env
chmod 600 .env
```

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `Zssfalcon` | Application name displayed in `about` and `hello` |
| `APP_VERSION` | `1.0.0` | Application version displayed in `about` |
| `APP_AUTHOR` | `Developer` | Author displayed in `about` |
| `AI_PROVIDER` | `openrouter` | `openrouter` (primary free-only) or `ollama` (optional local) |
| `OPENROUTER_API_KEY` | *(empty)* | Free OpenRouter API key (stored locally, never logged) |
| `OPENROUTER_MODEL` | `openrouter/free` | Must be `openrouter/free` or end with `:free` |
| `OPENROUTER_STREAM` | `true` | Stream AI tokens live in interactive terminals |
| `OPENROUTER_TIMEOUT` | `30` | HTTP request timeout in seconds |
| `OPENROUTER_MAX_INPUT_CHARS` | `16000` | Local prompt/context character limit before raising a limit-exceeded error |
| `MAX_CONTEXT_TOKENS` | `4000` | Token budget for conversation context trimming |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Local Ollama endpoint when `AI_PROVIDER=ollama` |
| `OLLAMA_MODEL` | `llama3.2` | Local Ollama model name when `AI_PROVIDER=ollama` |
| `MEMORY_ENABLED` | `true` | Enable/disable relevance-scored memories in AI prompts |
| `DEFAULT_CHAT_MODE` | `false` | Set `true` to open `zssfalcon` directly into continuous personal chat |
| `TOOLS_ENABLED` | `true` | Enable allowlisted safe local tools (`tools`, `run-tool`) |
| `ZSSFALCON_HOME` | *(repo root or `~/.zssfalcon`)* | Override base directory for `.env`, `database/`, and `logs/` |
| `LOG_LEVEL` | `INFO` | Logging verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `LOG_DIR` | `<home>/logs` | Directory where `zssfalcon.log` is written |
| `DB_PATH` | `<home>/database/zssfalcon.db` | Path to the SQLite database file |

Never commit `.env` to version control.

---

## Web Experience & Vercel Deployment (`https://zssfalcon.dpdns.org`)

Zssfalcon supports **both** the local terminal CLI (`zssfalcon`) and a serverless Web interface deployed on Vercel Hobby:

- **Separated entry points:** `main.py` stays 100% dedicated to the terminal CLI (`zssfalcon = "main:main"`). Web traffic is handled by a pure-WSGI serverless backend in [api/index.py](api/index.py) (`[tool.vercel] entrypoint = "api.index:app"` in `pyproject.toml`) alongside static assets in `public/`.
- **Serverless runtime routes:**
  - `GET /` → serves the responsive web assistant UI (`public/index.html`)
  - `GET /api/health` → health & runtime readiness check
  - `GET /api/status` → free-policy status, active model, and boolean `apiKeyConfigured` (never leaks secrets)
  - `POST /api/chat` → stateless chat completion reusing `OpenRouterClient` and `ConversationService` token budgeting
- **Vercel Environment Variables (Production / Preview):**
  - `OPENROUTER_API_KEY` *(Required)* — your OpenRouter key configured in Vercel Project Settings → Environment Variables
  - `OPENROUTER_MODEL=openrouter/free` *(Recommended)* — strictly enforces `:free` models or `openrouter/free`
  - `AI_PROVIDER=openrouter` *(Required for cloud; local Ollama cannot be reached from Vercel)*
- **Run the Web UI & API locally:**
  ```bash
  .venv/bin/python -m api.index
  # Open http://127.0.0.1:8000
  ```
- **Limitation note (Stateless Serverless Persistence):** Vercel Serverless Functions have a read-only filesystem outside ephemeral `/tmp`. Browser chat history stays in-memory per browser session on the web; persistent local SQLite conversations, user-controlled memory, local files, and offline Ollama remain features of the `zssfalcon` CLI (unless an external database such as Turso/LibSQL or Vercel Postgres is added later).

---

## Available Commands

| Command | Description |
|---|---|
| `about` | Show application name, version, and author |
| `hello` | Display a greeting |
| `help` | List all available commands grouped by category |
| `menu` | Browse and run commands interactively with arrow keys (`←`/`→`/`↑`/`↓` + `Enter`) |
| `setup` | Interactively configure your free OpenRouter API key and model |
| `personalize [reset]` | Customize your preferred name, response style, and focus area locally |
| `ask <prompt>` | Ask the free AI assistant a single question (saved locally) |
| `ask-file <path>` | Explicitly read a local UTF-8 text file and ask the AI about it |
| `chat [continue]` | Start continuous personal AI chat (with `/remember`, `/file`, `/personalize`, etc.) |
| `history [id]` | List saved local conversations or inspect a conversation transcript |
| `resume <id>` | Reload a saved conversation and continue it in AI chat mode |
| `delete-history <id\|all>` | Delete one saved conversation or clear all history (with confirmation) |
| `remember <note>` | Explicitly save a persistent memory note locally |
| `memories` | List all saved persistent memories |
| `forget <id\|all>` | Delete one saved memory or clear all memories (with confirmation) |
| `tools` | List allowlisted safe local tools and permissions |
| `run-tool <name> [arg]` | Execute a safe local tool (`now`, `calc`, `ls`, `read-file`) |
| `ai-status` | Show configured provider, model, free-policy, streaming, memory, and config path |
| `add-user` | Prompt for a user name and save it to SQLite |
| `list-users` | Display all registered users ordered by ID |
| `clear` | Clear the terminal screen |
| `exit` | Shut down Zssfalcon gracefully |

## Folder Structure

```text
zssfalcon/
├── main.py                       # CLI entry point and interactive terminal UI
├── install.sh                    # One-command macOS/Linux installer & PATH setup
├── install.bat                   # One-command Windows Command Prompt installer & PATH setup
├── install.ps1                   # One-command Windows PowerShell installer & PATH setup
├── api/
│   ├── __init__.py               # Vercel serverless web package
│   └── index.py                  # WSGI web/API entrypoint (app) for /api/* and UI
├── public/
│   ├── index.html                # Clean, responsive web UI for https://zssfalcon.dpdns.org
│   └── zssfalcon-logo.png        # Web-optimized ZSSFALCON icon & logo
├── assets/
│   └── zssfalcon-logo.png        # High-res ZSSFALCON geometric falcon emblem
├── vercel.json                   # Vercel routing configuration (/api/:path* rewrite)
├── .vercelignore                 # Excludes secrets, .venv, local SQLite DB, tests, & builds
├── pyproject.toml                # PEP 621 CLI metadata & [tool.vercel] web entrypoint
├── setup.cfg                     # Setuptools metadata (compatibility with older pip)
├── setup.py                      # Minimal setuptools shim
├── requirements.txt              # Pinned runtime dependencies
├── .env.example                  # Sample environment configuration
├── .gitignore                    # Git exclusion rules (.env, .venv, logs, *.db, build)
├── config/
│   ├── __init__.py
│   └── settings.py               # Portable home/env resolution, OpenRouter, & memory settings
├── core/
│   ├── __init__.py
│   ├── dispatcher.py             # Single-source command registry & IntentRouter bridge
│   ├── logger.py                 # File logging setup (logs/zssfalcon.log)
│   ├── ui.py                     # Falcon logo, ANSI colors, spinner, StreamWriter, readline, & arrow menu
│   ├── routing/
│   │   ├── __init__.py
│   │   └── intent_router.py      # Command vs natural-language vs typo intent classification
│   ├── ai/
│   │   ├── __init__.py
│   │   ├── types.py              # ChatMessage, AIResponse, StreamChunk, AIError hierarchy
│   │   ├── provider.py           # AIProvider Protocol
│   │   ├── openrouter.py         # OpenRouter free-only client (sync, SSE streaming, retries)
│   │   ├── ollama_provider.py    # Optional local Ollama provider (localhost:11434)
│   │   └── orchestrator.py       # Unified AI orchestration, prompt building, & file synthesis
│   ├── services/
│   │   ├── __init__.py
│   │   ├── conversation_service.py  # Token-aware context windowing & SQLite history
│   │   ├── file_service.py       # Symlink-safe path checks, dir blocks, & text chunking
│   │   └── memory_service.py     # Relevance-scored & scope-isolated memory retrieval
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── registry.py           # Allowlisted ToolRegistry with confirmation gates
│   │   └── builtin_tools.py      # Safe read-only tools (now, calc, ls, read-file)
│   └── commands/
│       ├── __init__.py
│       ├── ai_commands.py        # setup, personalize, ask, chat, ai-status
│       ├── file_commands.py      # ask-file (uses FileService + AIOrchestrator)
│       ├── history_commands.py   # history, resume, delete-history
│       ├── memory_commands.py    # remember, memories, forget
│       ├── system_commands.py    # about, hello, help, menu, clear
│       ├── tool_commands.py      # tools, run-tool
│       └── user_commands.py      # add-user, list-users
├── database/
│   ├── __init__.py
│   ├── db.py                     # SQLite connection management, schema, & user CRUD
│   ├── history.py                # Local SQLite conversation & message persistence
│   ├── memory.py                 # Local SQLite user-controlled persistent memory
│   ├── preferences.py            # Local SQLite personalization (name, style, focus)
│   └── zssfalcon.db              # Local SQLite database (auto-initialized)
├── logs/
│   └── zssfalcon.log             # Application log file (created at runtime)
└── tests/
    ├── __init__.py
    ├── test_ai.py
    ├── test_architecture.py
    ├── test_cli_entrypoint.py
    ├── test_commands.py
    ├── test_database.py
    ├── test_dispatcher.py
    ├── test_file_commands.py
    ├── test_history.py
    ├── test_installers.py
    ├── test_integration.py
    ├── test_memory.py
    ├── test_migrations.py
    ├── test_personalize.py
    ├── test_services.py
    ├── test_settings.py
    ├── test_ui.py
    └── test_web_api.py
```

## Strict Free-Usage, Privacy & Limit Policy

- **Free-only guardrail:** `OpenRouterClient` and `setup` validate `OPENROUTER_MODEL` locally before saving or sending any HTTP request. Only `openrouter/free` or model IDs ending in `:free` are permitted; any other model is blocked locally.
- **Safe failure & limit handling:** Missing API keys, oversized tasks (`OPENROUTER_MAX_INPUT_CHARS`, HTTP `413` / context-length errors), request timeouts, output truncation (`finish_reason == "length"`), and exhausted free credits/rate limits (`HTTP 402` / `429` / credit errors) fail safely with clear `Limit exceeded:` messages.
- **Privacy & user-controlled memory:** `OPENROUTER_API_KEY` and user prompts are never written to `logs/zssfalcon.log` or echoed in terminal output. Persistent memories are stored locally in SQLite only when explicitly added via `remember`, and can be inspected, disabled (`MEMORY_ENABLED=false`), or deleted anytime via `memories` / `forget`. Local files are only read when you explicitly invoke `ask-file <path>`, and sensitive files (`.env`, `.pem`, `.key`, `.db`, SSH keys) are blocked automatically.

## Automated Testing

All tests use temporary directories (`tempfile.TemporaryDirectory`) for SQLite databases and log files, and mock OpenRouter HTTP calls so no real network calls or database mutations occur.

```bash
.venv/bin/python -m unittest discover -s tests -v
```
