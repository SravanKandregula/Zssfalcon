from __future__ import annotations

import getpass
from typing import List, Optional, Tuple

from config import settings
from core.ai.orchestrator import AIOrchestrator
from core.ai.types import AIError, AIResponse, ChatMessage, is_free_model
from core.commands.history_commands import (
    delete_history,
    parse_positive_int,
    show_history,
)
from core.commands.memory_commands import forget_memory, list_memories, remember_note
from core.commands.tool_commands import list_tools, run_tool_command
from core.logger import get_logger
from core.services.conversation_service import ConversationService
from core.services.memory_service import MemoryService
from core.ui import (
    BRIGHT_CYAN,
    BOLD,
    CYAN,
    DIM,
    GRAY,
    GREEN,
    Spinner,
    StreamWriter,
    VIOLET,
    WHITE,
    YELLOW,
    format_ai_response,
    is_interactive_tty,
    print_error,
    print_section,
    print_success,
    print_warning,
    style,
)
from database.db import DatabaseError
from database.preferences import get_preferences, reset_preferences, set_preference

logger = get_logger("commands.ai")

MAX_SESSION_MESSAGES = 20
_CHAT_EXIT_COMMANDS = {"exit", "quit", "/exit", "back"}


def _build_system_prompt(query: str = "") -> str:
    """Build a personalized system prompt using local preferences and relevant memories."""
    return AIOrchestrator().build_system_prompt(query=query)


def _send_and_display(
    orchestrator: AIOrchestrator,
    messages: List[ChatMessage],
    query: str = "",
) -> Optional[AIResponse]:
    """Execute completion (streamed in interactive TTYs) and append assistant turn."""
    use_stream = settings.OPENROUTER_STREAM and is_interactive_tty()
    spinner = Spinner(f"Thinking ({orchestrator.provider.active_model})...")
    writer = StreamWriter(orchestrator.provider.active_model)
    spinner_active = True

    def _on_chunk(delta: str, model: str) -> None:
        nonlocal spinner_active
        if spinner_active:
            spinner.__exit__(None, None, None)
            spinner_active = False
        writer.write_chunk(delta, model)

    spinner.__enter__()
    try:
        response = orchestrator.generate_reply(
            messages,
            query=query,
            stream=use_stream,
            on_chunk=_on_chunk if use_stream else None,
        )
    except KeyboardInterrupt:
        if spinner_active:
            spinner.__exit__(None, None, None)
        print("\n[Response interrupted.]\n")
        return None
    except AIError as exc:
        if spinner_active:
            spinner.__exit__(None, None, None)
        print()
        print_error(f"AI Error: {exc}")
        print()
        return None

    if spinner_active:
        spinner.__exit__(None, None, None)

    if use_stream:
        writer.finish()
    else:
        header = style(f"ZSSFALCON ({response.model}):", BOLD, VIOLET)
        formatted_body = format_ai_response(response.content)
        print(f"\n{header}\n{formatted_body}\n")

    if response.truncated:
        print_warning(
            "[Limit exceeded notice: Output was truncated at the free model's "
            "response limit. Ask ZSSFALCON to continue or break the task into smaller parts.]\n"
        )
    messages.append({"role": "assistant", "content": response.content})
    return response


def _persist_turn(
    conversation_id: Optional[int],
    user_text: str,
    response: AIResponse,
) -> Optional[int]:
    """Persist a completed user/assistant turn in SQLite, creating a conversation if needed."""
    try:
        return ConversationService().persist_turn(conversation_id, user_text, response)
    except DatabaseError as exc:
        print_warning(f"[History warning: Could not save conversation locally ({exc}).]")
        logger.error("Failed to persist conversation turn: %s", exc)
        return conversation_id


def ask_ai(prompt: str = "") -> None:
    """Send a single natural-language question to the active AI provider."""
    cleaned_prompt = prompt.strip()
    if not cleaned_prompt:
        try:
            cleaned_prompt = input("Ask Zssfalcon: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nPrompt cancelled.")
            logger.info("AI prompt cancelled by input interrupt")
            return

    if not cleaned_prompt:
        print_warning("Prompt cannot be empty.")
        return

    orchestrator = AIOrchestrator()
    messages: List[ChatMessage] = [{"role": "user", "content": cleaned_prompt}]
    response = _send_and_display(orchestrator, messages, query=cleaned_prompt)
    if response is not None:
        _persist_turn(None, cleaned_prompt, response)


def _print_chat_help() -> None:
    print(
        f"\n{style('Personal AI Chat Shortcuts:', BOLD, VIOLET)}\n"
        f"  {style('/remember <note>', BOLD, BRIGHT_CYAN)}  - Save a personal memory\n"
        f"  {style('/memories', BOLD, BRIGHT_CYAN)}         - List saved memories\n"
        f"  {style('/forget <id|all>', BOLD, BRIGHT_CYAN)}  - Delete a saved memory\n"
        f"  {style('/file <path>', BOLD, BRIGHT_CYAN)}      - Ask about a local text file\n"
        f"  {style('/tools', BOLD, BRIGHT_CYAN)}            - List safe local tools\n"
        f"  {style('/tool <name> [arg]', BOLD, BRIGHT_CYAN)} - Run a local tool\n"
        f"  {style('/history [id]', BOLD, BRIGHT_CYAN)}     - List or inspect saved chats\n"
        f"  {style('/resume <id>', BOLD, BRIGHT_CYAN)}      - Switch into a saved conversation\n"
        f"  {style('/personalize', BOLD, BRIGHT_CYAN)}      - Customize name, style, and focus\n"
        f"  {style('/status', BOLD, BRIGHT_CYAN)}           - Show AI model & personalization status\n"
        f"  {style('/clear', BOLD, BRIGHT_CYAN)} / {style('/new', BOLD, BRIGHT_CYAN)}    - Start a fresh chat thread\n"
        f"  {style('exit', BOLD, BRIGHT_CYAN)} / {style('back', BOLD, BRIGHT_CYAN)}       - Leave chat mode\n"
    )


def _load_resume_context(conv_id: int) -> Optional[List[ChatMessage]]:
    """Load saved messages for a conversation ID, returning None if missing/failed."""
    service = ConversationService()
    try:
        loaded = service.load_context(
            conv_id,
            max_tokens=settings.MAX_CONTEXT_TOKENS,
            max_messages=MAX_SESSION_MESSAGES,
        )
    except DatabaseError as exc:
        print_error(f"Error: Could not load conversation #{conv_id} ({exc}).")
        return None

    if loaded is None:
        print_warning(f"Conversation #{conv_id} not found.")
        return None
    return loaded


def _handle_chat_slash_command(
    raw_text: str,
    history: List[ChatMessage],
    active_conversation_id: Optional[int],
) -> Tuple[bool, List[ChatMessage], Optional[int]]:
    """Handle in-chat slash commands; return (handled, history, active_conv_id)."""
    if not raw_text.startswith("/"):
        return (False, history, active_conversation_id)

    parts = raw_text.split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/clear", "/new"):
        history.clear()
        print("Chat context cleared (next message starts a new saved conversation).\n")
        return (True, history, None)
    if cmd == "/help":
        _print_chat_help()
        return (True, history, active_conversation_id)
    if cmd == "/remember":
        remember_note(arg)
        return (True, history, active_conversation_id)
    if cmd == "/memories":
        list_memories()
        return (True, history, active_conversation_id)
    if cmd == "/forget":
        forget_memory(arg)
        return (True, history, active_conversation_id)
    if cmd == "/history":
        show_history(arg)
        return (True, history, active_conversation_id)
    if cmd == "/personalize":
        personalize_assistant(arg)
        return (True, history, active_conversation_id)
    if cmd == "/status":
        show_ai_status()
        return (True, history, active_conversation_id)
    if cmd == "/tools":
        list_tools()
        return (True, history, active_conversation_id)
    if cmd == "/tool":
        run_tool_command(arg)
        return (True, history, active_conversation_id)
    if cmd == "/file":
        from core.commands.file_commands import ask_about_file

        ask_about_file(arg)
        return (True, history, active_conversation_id)
    if cmd == "/resume":
        conv_id = parse_positive_int(arg)
        if conv_id is None:
            print_warning("Usage: /resume <conversation_id>")
            return (True, history, active_conversation_id)
        loaded = _load_resume_context(conv_id)
        if loaded is None:
            return (True, history, active_conversation_id)
        print_success(f"Switched to Conversation #{conv_id} ({len(loaded)} message(s) loaded).")
        return (True, loaded, conv_id)

    print_warning(f"Unknown chat command '{cmd}'. Type '/help' for chat shortcuts.")
    return (True, history, active_conversation_id)


def _run_chat_loop(
    orchestrator: AIOrchestrator,
    initial_prompt: str = "",
    conversation_id: Optional[int] = None,
    initial_history: Optional[List[ChatMessage]] = None,
) -> str:
    """Execute the interactive multi-turn AI chat loop; return exit reason."""
    history: List[ChatMessage] = list(initial_history or [])
    active_conversation_id = conversation_id

    pending = initial_prompt.strip()
    while True:
        if pending:
            user_text = pending
            pending = ""
        else:
            try:
                user_text = input("you > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nLeaving AI chat.")
                logger.info("Exited AI chat via input interrupt")
                return "exit"

        if not user_text:
            continue

        lowered = user_text.lower()
        if lowered in _CHAT_EXIT_COMMANDS:
            print("Leaving AI chat.")
            return "back" if lowered == "back" else "exit"

        handled, history, active_conversation_id = _handle_chat_slash_command(
            user_text,
            history,
            active_conversation_id,
        )
        if handled:
            continue

        history.append({"role": "user", "content": user_text})
        if len(history) > MAX_SESSION_MESSAGES:
            history = history[-MAX_SESSION_MESSAGES:]

        response = _send_and_display(orchestrator, history, query=user_text)
        if response is None:
            history.pop()
            continue

        active_conversation_id = _persist_turn(
            active_conversation_id,
            user_text,
            response,
        )


def _validate_ready_orchestrator() -> Optional[AIOrchestrator]:
    """Build and validate AIOrchestrator for interactive chat."""
    orchestrator = AIOrchestrator()
    if orchestrator.provider.provider_name == "openrouter":
        model = orchestrator.provider.active_model
        if not is_free_model(model):
            print_error(
                f"\nAI Error: Model '{model}' is blocked by ZSSFALCON's free-only policy. "
                "Set OPENROUTER_MODEL=openrouter/free or a ':free' model.\n"
            )
            return None
        if not settings.OPENROUTER_API_KEY:
            print_error(
                "\nAI Error: OPENROUTER_API_KEY is not configured. "
                "Run 'setup' or add OPENROUTER_API_KEY to your .env file to start chat.\n"
            )
            return None
    return orchestrator


def _print_chat_welcome(
    orchestrator: AIOrchestrator,
    resumed_id: Optional[int] = None,
    msg_count: int = 0,
) -> None:
    """Print a personalized header when entering AI chat mode."""
    try:
        prefs = get_preferences()
    except DatabaseError:
        prefs = {}

    name = prefs.get("preferred_name", "").strip()
    resp_style = prefs.get("response_style", "concise and friendly")
    greeting = f"Welcome back, {name}!" if name else "Personal AI Chat"

    try:
        mem_count = len(MemoryService().list_all()) if settings.MEMORY_ENABLED else 0
    except DatabaseError:
        mem_count = 0

    model = orchestrator.provider.active_model
    if resumed_id is not None:
        title_line = f"Resuming Conversation #{resumed_id} ({msg_count} message(s) in context, free model: {model})."
    else:
        title_line = f"{greeting} Entering AI Chat (free model: {model})."

    hint_text = (
        "Type '/help' for shortcuts (/remember, /file, /tools, /personalize), "
        "'/clear' for new topic, 'exit' to leave."
    )
    print(
        f"\n{style(title_line, BOLD, VIOLET)}\n"
        f"{style(f'Style: {resp_style}  •  Memories: {mem_count} saved', DIM, WHITE)}\n"
        f"{style(hint_text, DIM, CYAN)}\n"
    )


def chat_session_with_reason(initial_prompt: str = "") -> str:
    """Start continuous AI chat (supporting 'chat continue') and return exit reason."""
    orchestrator = _validate_ready_orchestrator()
    if orchestrator is None:
        return "back"

    cleaned = initial_prompt.strip()
    if cleaned.lower() in {"continue", "--continue", "last", "latest"}:
        try:
            latest_id = ConversationService().latest_conversation_id()
        except DatabaseError:
            latest_id = None
        if latest_id is not None:
            loaded = _load_resume_context(latest_id)
            if loaded is not None:
                _print_chat_welcome(orchestrator, resumed_id=latest_id, msg_count=len(loaded))
                return _run_chat_loop(
                    orchestrator,
                    conversation_id=latest_id,
                    initial_history=loaded,
                )
        cleaned = ""

    _print_chat_welcome(orchestrator)
    return _run_chat_loop(orchestrator, initial_prompt=cleaned)


def chat_session(initial_prompt: str = "") -> None:
    """Start a new persistent multi-turn AI chat session (or 'chat continue')."""
    chat_session_with_reason(initial_prompt)


def resume_chat(raw_id: str = "") -> None:
    """Load an existing local conversation and continue it in AI chat mode."""
    target = raw_id.strip()
    if not target:
        try:
            target = input("Enter conversation ID to resume: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nResume cancelled.")
            return
    if not target:
        print("Usage: resume <conversation_id>")
        return

    conv_id = parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: resume <conversation_id>")
        return

    loaded_history = _load_resume_context(conv_id)
    if loaded_history is None:
        return

    orchestrator = _validate_ready_orchestrator()
    if orchestrator is None:
        return

    _print_chat_welcome(orchestrator, resumed_id=conv_id, msg_count=len(loaded_history))
    _run_chat_loop(
        orchestrator,
        conversation_id=conv_id,
        initial_history=loaded_history,
    )


def personalize_assistant(raw_arg: str = "") -> None:
    """Customize local AI personalization (name, response style, and focus)."""
    if raw_arg.strip().lower() == "reset":
        try:
            reset_preferences()
            print_success("Personalization preferences reset to defaults.")
        except DatabaseError as exc:
            print_error(f"Error: Could not reset preferences ({exc}).")
        return

    try:
        prefs = get_preferences()
    except DatabaseError as exc:
        print_error(f"Error: Could not load preferences ({exc}).")
        return

    current_name = prefs["preferred_name"]
    current_style = prefs["response_style"]
    current_focus = prefs["focus_area"]

    print_section(
        "Personalize ZSSFALCON",
        "Stored locally in SQLite. Press Enter to keep any current value (or run 'personalize reset').",
    )
    print(
        f"Name           : {current_name or '(not set)'}\n"
        f"Response Style : {current_style}\n"
        f"Primary Focus  : {current_focus}\n"
    )
    try:
        new_name = input(f"Preferred name [{current_name or 'none'}]: ").strip()
        new_style = input(
            f"Response style (e.g., concise, teacher, developer) [{current_style}]: "
        ).strip()
        new_focus = input(f"Primary focus [{current_focus}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nPersonalization cancelled.")
        return

    try:
        if new_name:
            set_preference("preferred_name", new_name)
        if new_style:
            set_preference("response_style", new_style)
        if new_focus:
            set_preference("focus_area", new_focus)
        updated = get_preferences()
    except (ValueError, DatabaseError) as exc:
        print_error(f"Error: Could not save personalization ({exc}).")
        return

    print()
    print_success("Personalization updated locally.")
    print(
        f"Name           : {updated['preferred_name'] or '(not set)'}\n"
        f"Response Style : {updated['response_style']}\n"
        f"Primary Focus  : {updated['focus_area']}\n"
        f"Tip: Run 'zssfalcon --chat' or 'chat continue' for continuous personal chat.\n"
    )


def setup_assistant() -> None:
    """Interactively configure the free OpenRouter API key and model in .env."""
    print_section(
        "ZSSFALCON Setup",
        "Get a free API key at https://openrouter.ai/ (no paid models will ever be used).",
    )
    print(
        f"Config file : {settings.ENV_FILE}\n"
        f"Database    : {settings.DB_PATH}\n"
    )
    try:
        entered_key = getpass.getpass(
            "Enter OpenRouter API key (hidden; press Enter to keep existing): "
        ).strip()
        entered_model = input(
            f"Enter free model [{settings.OPENROUTER_MODEL}]: "
        ).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nSetup cancelled.")
        logger.info("Interactive setup cancelled by input interrupt")
        return

    final_key = entered_key or settings.OPENROUTER_API_KEY
    final_model = entered_model or settings.OPENROUTER_MODEL

    if not is_free_model(final_model):
        print_error(
            f"Setup blocked: '{final_model}' is not a free model. "
            "Use 'openrouter/free' or a model ending with ':free'."
        )
        return

    if not final_key:
        print_warning("Setup incomplete: No API key provided.")
        return

    try:
        saved_path = settings.save_ai_settings(final_key, final_model)
    except OSError as exc:
        print_error(f"Error: Could not write configuration file ({exc}).")
        logger.error("Failed to save configuration in setup: %s", exc)
        return

    logger.info("Updated assistant configuration at %s", saved_path.name)
    print()
    print_success(f"Configuration saved to {saved_path} (permissions 0600).")
    print(f"Active free model: {style(settings.OPENROUTER_MODEL, BOLD, GREEN)}")
    print("You can now run 'ask <question>' or 'chat'.\n")


def show_ai_status() -> None:
    """Display active AI provider, model, free-policy status, and key configuration state."""
    provider_name = settings.AI_PROVIDER
    model = (
        settings.OLLAMA_MODEL
        if provider_name == "ollama"
        else settings.OPENROUTER_MODEL
    )
    if provider_name == "ollama":
        policy_status = style("Local inference (Ollama)", GREEN)
        key_status = style("Not required (local)", GREEN)
        provider_label = "Ollama (Local)"
    else:
        policy_status = (
            style("Allowed (free-only policy verified)", GREEN)
            if is_free_model(model)
            else style("Blocked (non-free model; switch to openrouter/free or ':free')", YELLOW)
        )
        key_status = (
            style("Configured", GREEN)
            if settings.OPENROUTER_API_KEY
            else style("Not set (run 'setup')", YELLOW)
        )
        provider_label = "OpenRouter"

    if settings.MEMORY_ENABLED:
        try:
            mem_count = len(MemoryService().list_all())
            memory_status = style(f"Enabled ({mem_count} saved)", GREEN)
        except DatabaseError:
            memory_status = style("Enabled (unavailable)", YELLOW)
    else:
        memory_status = style("Disabled", DIM, GRAY)
    try:
        prefs = get_preferences()
        user_label = prefs.get("preferred_name") or "(not set)"
        style_label = prefs.get("response_style", "concise and friendly")
    except DatabaseError:
        user_label = "(unavailable)"
        style_label = "concise and friendly"

    print_section("AI Assistant Status")
    print(
        f"Provider    : {provider_label}\n"
        f"Model       : {style(model, BOLD, BRIGHT_CYAN)}\n"
        f"Free Policy : {policy_status}\n"
        f"API Key     : {key_status}\n"
        f"Streaming   : {'Enabled' if settings.OPENROUTER_STREAM else 'Disabled'}\n"
        f"User        : {user_label} ({style_label})\n"
        f"Memory      : {memory_status}\n"
        f"Config File : {settings.ENV_FILE}\n"
        f"Max Input   : {settings.OPENROUTER_MAX_INPUT_CHARS} chars (~{settings.MAX_CONTEXT_TOKENS} tokens)\n"
        f"Timeout     : {settings.OPENROUTER_TIMEOUT}s\n"
    )
